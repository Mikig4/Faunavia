package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.channels.Channels
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin

internal data class CallGuess(val scientific: String, val name: String, val score: Float, val background: Boolean = false) {
    val distinct get() = score in .55f..1f || (background && score in .15f..1f)
}

/** BirdNET v2.4. One session per listening worker. See field-call-license.txt and birdnet_credit. */
internal class FieldCallClassifier(assets: AssetManager) : AutoCloseable {
    companion object {
        const val SAMPLES = 3 * 44_100
        private const val CLASSES = 6522
    }

    private val environment = OrtEnvironment.getEnvironment()
    private val labels = assets.open("field-call-it.txt").bufferedReader().useLines { lines ->
        lines.map { line ->
            val scientific = line.substringBefore('_')
            val name = line.substringAfter('_', "")
            check(scientific.isNotBlank() && name.isNotBlank())
            // Keep the indices of all 6,522 logits, including the ten generic sound classes.
            if (' ' !in scientific || scientific.startsWith("Human ")) null else CallGuess(scientific, name, 0f)
        }.toList().also { check(it.size == CLASSES) }
    }
    private val input = ByteBuffer.allocateDirect(MODEL_SAMPLES * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val logits = FloatArray(CLASSES)
    private val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.addConfigEntry("session.inter_op.allow_spinning", "0")
        options.setCPUArenaAllocator(false)
        assets.open("field-call.onnx", AssetManager.ACCESS_STREAMING).use { stream ->
            // AssetInputStream reports the remaining decompressed length. Avoid growing
            // a byte array and then copying the entire model again on the Java heap.
            val model = ByteBuffer.allocateDirect(stream.available()).order(ByteOrder.nativeOrder())
            val channel = Channels.newChannel(stream)
            while (model.hasRemaining()) check(channel.read(model) > 0)
            model.flip()
            environment.createSession(model, options)
        }
    }

    /** Independent per-class scores allow simultaneous calls. No location or season prior. */
    @Synchronized
    fun classify(pcm: ShortArray, sampleRate: Int = CallBuffer.RATE): List<CallGuess> {
        if (!fieldCallInput(pcm, input, sampleRate)) return emptyList()
        OnnxTensor.createTensor(environment, input, longArrayOf(1, MODEL_SAMPLES.toLong())).use { tensor ->
            session.run(mapOf("input" to tensor)).use { result ->
                (result[0] as OnnxTensor).floatBuffer.get(logits)
            }
        }
        val guesses = ArrayList<CallGuess>()
        for (i in logits.indices) {
            val label = labels[i] ?: continue
            if (!logits[i].isFinite()) continue
            val score = (1.0 / (1.0 + exp(-logits[i].toDouble()))).toFloat()
            if (score >= .15f) guesses.add(label.copy(score = score))
        }
        return guesses.sortedByDescending { it.score }
    }

    @Synchronized
    override fun close() = session.close()
}

private const val MODEL_SAMPLES = 3 * 48_000
private const val RADIUS = 8
private const val PHASES = 160

// 48,000 / 44,100 = 160 / 147. A short Hann-windowed sinc preserves high whistles
// without synthesising the strong spectral images produced by nearest-neighbour sampling.
private val phases = Array(PHASES) { phase ->
    val taps = FloatArray(2 * RADIUS) { i ->
        val x = i - RADIUS + 1 - phase.toDouble() / PHASES
        if (x == 0.0) 1f else (sin(PI * x) / (PI * x) * (.5 + .5 * cos(PI * x / RADIUS))).toFloat()
    }
    val sum = taps.sum()
    for (i in taps.indices) taps[i] /= sum
    taps
}

/** Last complete 3 s of mono signed PCM16. Native 48 kHz video needs no extra resampling. */
internal fun fieldCallInput(pcm: ShortArray, destination: FloatBuffer, sampleRate: Int = CallBuffer.RATE): Boolean {
    require(sampleRate in 8000..48000)
    val start = pcm.size - 3 * sampleRate
    if (start < 0 || !hasAcousticDetail(pcm, start)) return false
    destination.clear()
    if (sampleRate == 48000) {
        for (i in start until pcm.size) destination.put(pcm[i] / 32768f)
        destination.flip()
        return true
    }
    for (i in 0 until MODEL_SAMPLES) {
        val position = if (sampleRate == CallBuffer.RATE) i * 147 else (i.toLong() * sampleRate / 300L).toInt()
        val first = start + position / PHASES - RADIUS + 1
        val kernel = phases[position % PHASES]
        var value = 0f
        for (j in kernel.indices) value += pcm[(first + j).coerceIn(start, pcm.lastIndex)] * kernel[j]
        destination.put(value / 32768f)
    }
    destination.flip()
    return true
}

// BirdNET normalises each input by its extrema. Skip flat signals and featureless
// white hiss before normalisation turns them into plausible high-confidence calls.
private fun hasAcousticDetail(pcm: ShortArray, start: Int): Boolean {
    val block = 900 // 147 complete blocks per inference
    for (offset in start..pcm.size - block step block) {
        var sum = 0
        for (i in offset until offset + block) sum += pcm[i]
        val mean = sum.toFloat() / block
        var energy = 0f
        var lag1 = 0f
        var lag2 = 0f
        var previous = 0f
        var older = 0f
        for (i in offset until offset + block) {
            val x = pcm[i] - mean
            energy += x * x
            lag1 += x * previous
            lag2 += x * older
            older = previous
            previous = x
        }
        if (energy > 4 * block && maxOf(abs(lag1), abs(lag2)) > .25f * energy) return true
    }
    return false
}
