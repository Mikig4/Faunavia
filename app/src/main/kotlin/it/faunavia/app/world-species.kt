package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.exp

private const val LABELS = 10_000
private const val SIDE = 256
private val mean = floatArrayOf(.5191f, .5306f, .4877f)
private val deviation = floatArrayOf(.2316f, .2304f, .2588f)

internal fun worldLabels(assets: AssetManager): List<VisualGuess?> =
    assets.open("world-species.tsv").bufferedReader().useLines { lines ->
        lines.map { line ->
            if (line == "?") null else {
                val (taxon, scientific, name) = line.split('\t', limit = 3)
                require(taxon.isNotBlank() && ' ' in scientific && name.isNotBlank())
                VisualGuess(scientific, name, 0f, taxon)
            }
        }.toList().also { require(it.size == LABELS && it.count { label -> label != null } == 5388) }
    }

/** All 10k classes, including plants and fungi, keep their probability mass.
 * Partial ranking avoids allocating or sorting thousands of objects per inference. */
internal fun worldScores(logits: FloatArray, labels: List<VisualGuess?>, reviewBird: Boolean = false): List<VisualGuess> {
    if (logits.isEmpty() || logits.size != labels.size) return emptyList()
    val top = IntArray(8) { -1 }
    var winner = 0
    for (i in logits.indices) {
        val value = logits[i]
        if (!value.isFinite()) return emptyList()
        if (value > logits[winner]) winner = i
        if (labels[i] == null) continue
        var slot = top.lastIndex
        if (top[slot] >= 0 && value <= logits[top[slot]]) continue
        while (slot > 0 && (top[slot - 1] < 0 || value > logits[top[slot - 1]])) {
            top[slot] = top[slot - 1]
            slot--
        }
        top[slot] = i
    }
    if (labels[winner] == null) return emptyList()
    val peak = logits[winner]
    var total = 0.0
    var animals = 0.0
    for (i in logits.indices) {
        val mass = exp((logits[i] - peak).toDouble())
        total += mass
        if (labels[i] != null) animals += mass
        if (total > 10.0 && !(reviewBird && labels[winner]?.taxon == "Aves")) return emptyList()
    }
    if (animals <= total * .5) return emptyList()
    return buildList {
        for (i in top) {
            if (i < 0) break
            val score = (exp((logits[i] - peak).toDouble()) / total).toFloat()
            add(requireNotNull(labels[i]).copy(score = score))
        }
    }
}

/** Retain diffuse bird scores only for review, never as independent identifications. */
internal class WorldSpecies(assets: AssetManager, private val reviewBirds: Boolean = false) : VisualClassifier {
    private val environment = OrtEnvironment.getEnvironment()
    private val labels = worldLabels(assets)
    private val planes = FloatArray(3 * SIDE * SIDE)
    private val rgb = ByteBuffer.allocateDirect(4 * planes.size).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val logits = FloatArray(LABELS)
    private val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.addConfigEntry("session.inter_op.allow_spinning", "0")
        options.setCPUArenaAllocator(false)
        // Stream the APK asset into a direct buffer, avoiding large intermediate heap copies.
        assets.open("world-species.onnx", AssetManager.ACCESS_STREAMING).use { input ->
            val bytes = ByteBuffer.allocateDirect(input.available())
            val chunk = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(chunk)
                if (n < 0) break
                bytes.put(chunk, 0, n)
            }
            bytes.flip()
            environment.createSession(bytes, options)
        }
    }

    override fun classify(crop: AnimalCrop): List<VisualGuess> {
        speciesInput(crop, planes, mean, deviation)
        rgb.rewind()
        rgb.put(planes)
        rgb.rewind()
        OnnxTensor.createTensor(environment, rgb, longArrayOf(1, 3, 256, 256)).use { input ->
            session.run(mapOf("rgb" to input)).use { output ->
                val values = (output[0] as OnnxTensor).floatBuffer
                check(values.remaining() == logits.size)
                values.get(logits)
                return worldScores(logits, labels, reviewBirds && crop.hint.bird)
            }
        }
    }

    override fun close() = session.close()
}
