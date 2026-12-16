package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtLoggingLevel
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.exp

/** A tentative region on the original analysis grid. Never use as an eye or a species ID. */
internal enum class RegionSource { DETECTOR, CENTRE, MOVEMENT, SELECTED }

internal data class AnimalHint(
    val point: FramePoint, val width: Float, val height: Float, val bird: Boolean,
    val source: RegionSource = RegionSource.DETECTOR,
)

internal interface AnimalDetector : AutoCloseable {
    fun detect(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean): AnimalHint?
    fun regions(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean): List<AnimalHint> =
        listOfNotNull(detect(pixels, w, h, degrees, color))
}

private const val SIDE = 416
private const val BIRD = 14
private const val CLASSES = 80

private fun floats(size: Int) = ByteBuffer.allocateDirect(size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()

/** OpenCV Zoo NanoDet-Plus 1.5x. One CPU thread, fixed buffers including the six ONNX outputs. */
internal class OnDeviceAnimals(assets: AssetManager) : AnimalDetector {
    private val environment = OrtEnvironment.getEnvironment()
    private val plane = FloatArray(SIDE * SIDE)
    private var channel = IntArray(0)
    private val mean = floatArrayOf(103.53f, 116.28f, 123.675f)
    private val deviation = floatArrayOf(57.375f, 57.12f, 58.395f)
    private val input = floats(3 * SIDE * SIDE)
    private val heads = listOf(AnimalHead(8, "792", "795"), AnimalHead(16, "814", "817"), AnimalHead(32, "836", "839"))
    private val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.addConfigEntry("session.inter_op.allow_spinning", "0")
        // The upstream ONNX export also lists its initializers as inputs.
        options.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR)
        assets.open("nanodet.onnx").use { environment.createSession(it.readBytes(), options) }
    }

    override fun detect(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean): AnimalHint? =
        regions(pixels, w, h, degrees, color).firstOrNull()

    override fun regions(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean): List<AnimalHint> {
        // Reuse the eye model's rotation and symmetric letterbox. NanoDet requires normalized BGR.
        if (channel.size < w * h) channel = IntArray(w * h)
        input.rewind()
        repeat(3) { c ->
            val shift = if (color) 8 * c else 0
            for (i in 0 until w * h) channel[i] = pixels[i] ushr shift and 255
            eyeInput(channel, w, h, degrees, plane, SIDE)
            for (i in plane.indices) plane[i] = (plane[i] * 255 - mean[c]) / deviation[c]
            input.put(plane)
        }
        input.rewind()
        OnnxTensor.createTensor(environment, input, longArrayOf(1, 3, 416, 416)).use { tensor ->
            val outputs = mutableMapOf<String, OnnxTensor>()
            try {
                for (head in heads) {
                    val count = head.count.toLong()
                    outputs[head.scoresName] = OnnxTensor.createTensor(environment, head.scores, longArrayOf(1, count, 80))
                    outputs[head.boxesName] = OnnxTensor.createTensor(environment, head.boxes, longArrayOf(1, count, 32))
                }
                session.run(mapOf("input.1" to tensor), outputs).close()
            } finally {
                outputs.values.forEach { it.close() }
            }
        }
        return animalRegions(heads, w, h, degrees)
    }

    override fun close() = session.close()
}

internal class AnimalHead(val stride: Int, val scoresName: String, val boxesName: String) {
    val size = SIDE / stride
    val count = size * size
    val scores: FloatBuffer = floats(count * CLASSES)
    val boxes: FloatBuffer = floats(count * 32)

    // Each side of the bounding box is a distribution over eight distances, in stride units.
    fun distance(index: Int, edge: Int): Float {
        val offset = index * 32 + edge * 8
        var peak = Float.NEGATIVE_INFINITY
        for (i in 0..7) peak = maxOf(peak, boxes[offset + i])
        var sum = 0f
        var weighted = 0f
        for (i in 0..7) {
            val p = exp(boxes[offset + i] - peak)
            weighted += p * i
            sum += p
        }
        return stride * weighted / sum
    }
}

internal fun animalRegion(heads: List<AnimalHead>, w: Int, h: Int, degrees: Int): AnimalHint? =
    animalRegions(heads, w, h, degrees).firstOrNull()

internal fun AnimalHint.overlap(other: AnimalHint): Float {
    val w = minOf(width, other.width, (width + other.width) / 2 - kotlin.math.abs(point.x - other.point.x))
    val h = minOf(height, other.height, (height + other.height) / 2 - kotlin.math.abs(point.y - other.point.y))
    if (w <= 0f || h <= 0f) return 0f
    return w * h / (width * height + other.width * other.height - w * h)
}

/** Suppress overlapping cells before assigning separate subjects. Preview still draws only the best. */
private fun animalRegions(heads: List<AnimalHead>, w: Int, h: Int, degrees: Int): List<AnimalHint> {
    val sideways = degrees % 180 != 0
    val scale = SIDE.toFloat() / maxOf(w, h)
    val width = (if (sideways) h else w) * scale
    val height = (if (sideways) w else h) * scale
    val boxes = mutableListOf<Pair<Float, AnimalHint>>()
    for (head in heads) for (cell in 0 until head.count) {
        val offset = cell * CLASSES
        // COCO contiguous IDs: bird followed by nine mammal classes (cat through giraffe).
        var animal = BIRD
        for (i in BIRD + 1..23) if (head.scores[offset + i] > head.scores[offset + animal]) animal = i
        val score = head.scores[offset + animal]
        if (score <= .42f || !score.isFinite() || score > 1f) continue
        if ((0 until CLASSES).any { it != animal && head.scores[offset + it] >= score }) continue
        val x = (cell % head.size + .5f) * head.stride - (SIDE - width) / 2
        val y = (cell / head.size + .5f) * head.stride - (SIDE - height) / 2
        val left = (x - head.distance(cell, 0)).coerceAtLeast(0f)
        val top = (y - head.distance(cell, 1)).coerceAtLeast(0f)
        val right = (x + head.distance(cell, 2)).coerceAtMost(width)
        val bottom = (y + head.distance(cell, 3)).coerceAtMost(height)
        val dx = (right - left) / width
        val dy = (bottom - top) / height
        if (dx !in .03f..1f || dy !in .03f..1f || dx * dy > .8f) continue
        val center = FramePoint((left + right) / (2 * width), (top + bottom) / (2 * height)).rotated(degrees)
        boxes += score to AnimalHint(center, if (sideways) dy else dx, if (sideways) dx else dy, animal == BIRD)
    }
    val picked = mutableListOf<AnimalHint>()
    for ((_, box) in boxes.sortedByDescending { it.first }) {
        if (picked.none { box.overlap(it) >= .40f }) picked += box
        if (picked.size == 6) break
    }
    return picked
}

/** Increase weak local colour and luma differences on the inference copy only.
 * A summed-area table keeps the cost linear in thumbnail size. Cap the boost to limit noise. */
internal class AnimalContrast {
    private var sums = IntArray(0)

    fun apply(pixels: IntArray, w: Int, h: Int, color: Boolean) {
        val stride = w + 1
        if (sums.size < stride * (h + 1)) sums = IntArray(stride * (h + 1))
        sums.fill(0, 0, stride)
        for (y in 0 until h) {
            val row = (y + 1) * stride
            sums[row] = 0
            var total = 0
            for (x in 0 until w) {
                val p = pixels[y * w + x]
                total += if (color) (77 * (p ushr 16 and 255) + 150 * (p ushr 8 and 255) + 29 * (p and 255)) shr 8 else p
                sums[row + x + 1] = total + sums[row + x + 1 - stride]
            }
        }
        val radius = maxOf(w, h) / 16
        for (y in 0 until h) {
            val top = maxOf(0, y - radius)
            val bottom = minOf(h, y + radius + 1)
            for (x in 0 until w) {
                val left = maxOf(0, x - radius)
                val right = minOf(w, x + radius + 1)
                val sum = sums[bottom * stride + right] + sums[top * stride + left] -
                    sums[bottom * stride + left] - sums[top * stride + right]
                val mean = sum / ((right - left) * (bottom - top))
                val i = y * w + x
                val p = pixels[i]
                if (color) {
                    pixels[i] = (p and -0x1000000) or (boost(p ushr 16 and 255, mean) shl 16) or
                        (boost(p ushr 8 and 255, mean) shl 8) or boost(p and 255, mean)
                } else pixels[i] = boost(p, mean)
            }
        }
    }

    private fun boost(value: Int, mean: Int) = (value + (value - mean).coerceIn(-36, 36)).coerceIn(0, 255)
}
