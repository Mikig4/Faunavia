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
import kotlin.math.floor

internal interface EyeDetector : AutoCloseable {
    fun detect(luma: IntArray, w: Int, h: Int, center: FramePoint, displayDegrees: Int): FramePoint?
}

internal class OnDeviceBirdEyes(assets: AssetManager) : EyeDetector {
    private val environment = OrtEnvironment.getEnvironment()
    private val side = 256
    private val input = ByteBuffer.allocateDirect(3 * side * side * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val plane = FloatArray(side * side)
    private val output = FloatArray(23 * 1344)
    private val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.addConfigEntry("session.inter_op.allow_spinning", "0")
        assets.open("bird-eye.onnx").use { environment.createSession(it.readBytes(), options) }
    }

    override fun detect(luma: IntArray, w: Int, h: Int, center: FramePoint, displayDegrees: Int): FramePoint? {
        // The GL pass has already applied sensor orientation. Only the screen rotation remains.
        val sideways = displayDegrees % 180 != 0
        val width = if (sideways) h else w
        val height = if (sideways) w else h
        eyeInput(luma, w, h, displayDegrees, plane, side)
        input.rewind()
        repeat(3) { input.put(plane) }
        input.rewind()
        OnnxTensor.createTensor(environment, input, longArrayOf(1, 3, side.toLong(), side.toLong())).use { tensor ->
            session.run(mapOf("images" to tensor)).use { result ->
                (result[0] as OnnxTensor).floatBuffer.get(output)
            }
        }
        return birdEyePose(output, side, width, height, center.rotated(-displayDegrees))?.rotated(displayDegrees)
    }

    override fun close() = session.close()
}

/** Bilinear resize with symmetric padding. Reuse the same luminance plane for all three channels. */
internal fun eyeInput(luma: IntArray, w: Int, h: Int, degrees: Int, output: FloatArray, side: Int) {
    val step = maxOf(w, h).toFloat() / side
    val midpoint = (side - 1) * .5f
    for (row in 0 until side) {
        val v = (row - midpoint) * step
        for (col in 0 until side) {
            val u = (col - midpoint) * step
            val x = (w - 1) * .5f + when (degrees) { 90 -> -v; 180 -> -u; 270 -> v; else -> u }
            val y = (h - 1) * .5f + when (degrees) { 90 -> u; 180 -> -v; 270 -> -u; else -> v }
            val dest = row * side + col
            if (x < -.5f || y < -.5f || x >= w - .5f || y >= h - .5f) {
                output[dest] = 114f / 255
                continue
            }
            val sx = x.coerceIn(0f, w - 1f)
            val sy = y.coerceIn(0f, h - 1f)
            val x0 = floor(sx).toInt()
            val y0 = floor(sy).toInt()
            val x1 = minOf(x0 + 1, w - 1)
            val y1 = minOf(y0 + 1, h - 1)
            val dx = sx - x0
            val dy = sy - y0
            val top = luma[y0 * w + x0] * (1 - dx) + luma[y0 * w + x1] * dx
            val bottom = luma[y1 * w + x0] * (1 - dx) + luma[y1 * w + x1] * dx
            output[dest] = (top * (1 - dy) + bottom * dy) / 255
        }
    }
}

internal data class EyeProposal(val subject: DigiscopingSubject, val at: Long, val degrees: Int)

/** Keep at most one frame, including model startup. No inference or blocking waits on camera, UI or GL. */
internal class BirdEyeWorker(
    private val create: () -> EyeDetector,
    private val unavailable: () -> Unit,
    private val clock: () -> Long = SystemClock::uptimeMillis,
    private val background: () -> Unit = { Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND) },
) : AutoCloseable {
    private val executor = Executors.newSingleThreadExecutor { Thread(it, "Faunavia-occhio") }
    private val busy = AtomicBoolean()
    private var detector: EyeDetector? = null
    @Volatile private var closed = false
    @Volatile private var next = 0L

    fun offer(
        pixels: IntArray, w: Int, h: Int, center: FramePoint, degrees: Int, at: Long,
        publish: (EyeProposal) -> Unit,
    ) {
        if (closed || at < next || !busy.compareAndSet(false, true)) return
        try {
            // In direct preview the camera worker recycles the array on the next frame.
            val snapshot = pixels.copyOf()
            executor.execute {
                var started = clock()
                var warming = detector == null
                try {
                    if (closed) return@execute
                    val engine = detector ?: run {
                        background()
                        create().also { detector = it }
                    }
                    // Discard the startup image if it aged out, then let the very next live frame through.
                    if (closed || clock() - at !in 0..MAX_AGE_MS) return@execute
                    started = clock()
                    warming = false
                    val point = engine.detect(snapshot, w, h, center, degrees) ?: return@execute
                    if (closed || clock() - at !in 0..MAX_AGE_MS) return@execute
                    val target = DigiscopingSubject.selectEye(snapshot, w, h, point, at) ?: return@execute
                    if (!closed) publish(EyeProposal(target, at, degrees))
                } catch (_: Exception) {
                    disable()
                } catch (_: LinkageError) {
                    disable()
                } catch (_: OutOfMemoryError) {
                    disable()
                } finally {
                    // At most four detections/s. Back off further on slow devices.
                    if (next != Long.MAX_VALUE) next = if (warming) clock()
                        else started + (5 * (clock() - started)).coerceIn(250L, 2500L)
                    busy.set(false)
                }
            }
        } catch (_: RejectedExecutionException) {
            busy.set(false) // The view was disposed while an already scheduled camera callback was running.
        }
    }

    private fun disable() {
        next = Long.MAX_VALUE
        if (!closed) unavailable()
    }

    override fun close() {
        if (closed) return
        closed = true
        executor.execute {
            try { detector?.close() } catch (_: Exception) { /* Already unusable. */ }
            detector = null
        }
        executor.shutdown()
    }

    companion object {
        const val MAX_AGE_MS = 250L
    }
}
