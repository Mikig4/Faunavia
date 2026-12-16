package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import android.os.Process
import android.os.SystemClock
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.exp

internal enum class BirdReview(val label: String?) {
    SINGLE(null), BOTH("due modelli concordi"), SPECIALIST("controllo europeo"),
}

internal data class VisualGuess(
    val scientific: String, val name: String, val score: Float, val taxon: String = "Aves",
    val review: BirdReview = BirdReview.SINGLE,
)
internal data class VisualReading(val at: Long, val hint: AnimalHint, val guesses: List<VisualGuess>)

internal interface VisualClassifier : AutoCloseable {
    fun classify(crop: AnimalCrop): List<VisualGuess>
}

private const val SIDE = 256
private const val CLASSES = 707
private val means = floatArrayOf(.5248f, .5372f, .5086f)
private val deviations = floatArrayOf(.2135f, .2103f, .2622f)

/** Upright RGB, NCHW. Sample only the unenhanced region, never the displayed, blended image. */
internal fun speciesInput(
    crop: AnimalCrop, output: FloatArray, mean: FloatArray = means, deviation: FloatArray = deviations,
) {
    val w = crop.width
    val h = crop.height
    val pixels = crop.argb
    for (row in 0 until SIDE) {
        val v = (row + .5f) / SIDE
        for (col in 0 until SIDE) {
            val u = (col + .5f) / SIDE
            val x = (w * when (crop.degrees) { 90 -> 1 - v; 180 -> 1 - u; 270 -> v; else -> u } - .5f)
                .coerceIn(0f, w - 1f)
            val y = (h * when (crop.degrees) { 90 -> u; 180 -> 1 - v; 270 -> 1 - u; else -> v } - .5f)
                .coerceIn(0f, h - 1f)
            val x0 = x.toInt()
            val y0 = y.toInt()
            val x1 = minOf(x0 + 1, w - 1)
            val y1 = minOf(y0 + 1, h - 1)
            val fx = x - x0
            val fy = y - y0
            val a = pixels[y0 * w + x0]
            val b = pixels[y0 * w + x1]
            val c = pixels[y1 * w + x0]
            val d = pixels[y1 * w + x1]
            for (channel in 0..2) {
                val shift = 16 - 8 * channel
                val top = (a ushr shift and 255) * (1 - fx) + (b ushr shift and 255) * fx
                val bottom = (c ushr shift and 255) * (1 - fx) + (d ushr shift and 255) * fx
                val value = (top * (1 - fy) + bottom * fy) / 255
                output[(channel * SIDE + row) * SIDE + col] = (value - mean[channel]) / deviation[channel]
            }
        }
    }
}

/** Preserve softmax mass for Unknown and all runner-ups. Both pigeon classes map to Columba livia. */
internal fun speciesScores(logits: FloatArray, labels: List<Pair<String, String>?>): List<VisualGuess> {
    if (logits.size != labels.size || logits.isEmpty() || logits.any { !it.isFinite() }) return emptyList()
    val peak = logits.max()
    val sums = LinkedHashMap<Pair<String, String>, Double>()
    var unknown = 0.0
    var total = 0.0
    for (i in logits.indices) {
        val weight = exp((logits[i] - peak).toDouble())
        total += weight
        val label = labels[i]
        if (label == null) unknown += weight else sums[label] = (sums[label] ?: 0.0) + weight
    }
    val best = sums.values.maxOrNull() ?: return emptyList()
    if (unknown >= best || best / total < .10) return emptyList()
    return sums.entries.sortedByDescending { it.value }.take(8).map { (label, weight) ->
        VisualGuess(label.first, label.second, (weight / total).toFloat())
    }
}

/** Birder RegNet-Y eu-common. Load on first usable bird crop, one session per viewfinder. */
internal class OnDeviceSpecies(assets: AssetManager) : VisualClassifier {
    private val environment = OrtEnvironment.getEnvironment()
    private val labels = assets.open("visual-species.txt").bufferedReader().useLines { rows ->
        rows.map {
            if (it == "?") null else {
                val (scientific, name) = it.split('\t', limit = 2)
                require(scientific.contains(' ') && name.isNotBlank())
                scientific to name
            }
        }.toList().also { require(it.size == CLASSES && it.count { label -> label == null } == 1) }
    }
    private val planes = FloatArray(3 * SIDE * SIDE)
    private val rgb = ByteBuffer.allocateDirect(4 * planes.size).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.addConfigEntry("session.inter_op.allow_spinning", "0")
        assets.open("visual-species.onnx").use { environment.createSession(it.readBytes(), options) }
    }

    override fun classify(crop: AnimalCrop): List<VisualGuess> {
        if (!crop.hint.bird) return emptyList()
        speciesInput(crop, planes)
        rgb.rewind()
        rgb.put(planes)
        rgb.rewind()
        OnnxTensor.createTensor(environment, rgb, longArrayOf(1, 3, 256, 256)).use { input ->
            session.run(mapOf("rgb" to input)).use { outputs ->
                val logits = FloatArray(CLASSES)
                (outputs[0] as OnnxTensor).floatBuffer.get(logits)
                return speciesScores(logits, labels)
            }
        }
    }

    override fun close() = session.close()
}

internal fun AnimalCrop.hasTexture(): Boolean {
    var sum = 0L
    var square = 0L
    for (i in 0 until width * height) {
        val p = argb[i]
        val luma = (77 * (p ushr 16 and 255) + 150 * (p ushr 8 and 255) + 29 * (p and 255)) shr 8
        sum += luma
        square += luma * luma
    }
    val count = width.toDouble() * height
    val mean = sum / count
    return square / count - mean * mean >= 25
}

/** AnimalScout hands over an owned crop. No copies, inference or waiting on the UI or GL threads. */
internal class SpeciesWorker(
    private val create: () -> VisualClassifier,
    private val unavailable: () -> Unit,
    private val clock: () -> Long = SystemClock::uptimeMillis,
    private val background: () -> Unit = { Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND) },
    val worldwide: Boolean = false,
) : AutoCloseable {
    private val worker = Executors.newSingleThreadExecutor { Thread(it, "Faunavia-specie") }
    private val epoch = AtomicLong()
    private val busy = AtomicBoolean()
    private val closed = AtomicBoolean()
    @Volatile private var next = 0L
    private var engine: VisualClassifier? = null

    fun reset() { epoch.incrementAndGet() }

    fun offer(crop: AnimalCrop, publish: (VisualReading) -> Unit) {
        val ticket = epoch.get()
        val now = clock()
        if (closed.get() || now < next || (!worldwide && !crop.hint.bird) || crop.at < 0 ||
            now - crop.at !in 0..MAX_AGE_MS ||
            minOf(crop.width, crop.height) < 24 || maxOf(crop.width, crop.height) < 32 ||
            crop.argb.size.toLong() != crop.width.toLong() * crop.height ||
            crop.degrees !in 0..270 || crop.degrees % 90 != 0 || !busy.compareAndSet(false, true)) return
        fun current() = !closed.get() && ticket == epoch.get() && clock() - crop.at in 0..MAX_AGE_MS
        try {
            worker.execute {
                var started: Long? = null
                try {
                    if (!current() || !crop.hasTexture()) return@execute
                    val model = engine ?: run {
                        background()
                        create().also { engine = it }
                    }
                    if (!current()) return@execute
                    started = clock()
                    val guesses = model.classify(crop)
                    if (current()) publish(VisualReading(crop.at, crop.hint, guesses))
                } catch (_: Exception) {
                    disable()
                } catch (_: LinkageError) {
                    disable()
                } catch (_: OutOfMemoryError) {
                    disable()
                } finally {
                    if (started != null && next != Long.MAX_VALUE) {
                        next = started + (6 * (clock() - started)).coerceIn(1000L, 5000L)
                    }
                    busy.set(false)
                }
            }
        } catch (_: RejectedExecutionException) {
            busy.set(false)
        }
    }

    private fun disable() {
        next = Long.MAX_VALUE
        if (!closed.get()) unavailable()
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        worker.execute {
            try { engine?.close() } catch (_: Exception) { /* Already unusable. */ }
            engine = null
        }
        worker.shutdown()
    }

    private companion object { const val MAX_AGE_MS = 1800L }
}
