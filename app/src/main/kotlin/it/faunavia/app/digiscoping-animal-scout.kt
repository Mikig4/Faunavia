package it.faunavia.app

import android.os.Process
import android.os.SystemClock
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.abs

/** Serial tracking callbacks own all history. Inference owns its model and publishes a single result. */
internal class AnimalScout(
    private val create: () -> AnimalDetector,
    private val unavailable: () -> Unit,
    private val clock: () -> Long = SystemClock::uptimeMillis,
    private val background: () -> Unit = { Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND) },
) : AutoCloseable {
    private data class Scan(val epoch: Long, val at: Long, val x: Float, val y: Float, val hint: AnimalHint?)

    private val executor = Executors.newSingleThreadExecutor { Thread(it, "Faunavia-sagome") }
    private val closed = AtomicBoolean()
    private val busy = AtomicBoolean()
    private val result = AtomicReference<Scan?>()
    private var detector: AnimalDetector? = null
    private val contrast = AnimalContrast()
    @Volatile private var next = 0L
    @Volatile private var epoch = 0L

    private var width = 0
    private var height = 0
    private var rotation = 0
    private var last = -1L
    private var prior: ImageShift? = null
    private var x = 0f
    private var y = 0f
    private val samples = IntArray(12 * 9)
    private var candidate: Scan? = null
    private var confirmed: Scan? = null
    private var requestedColor = false
    private var enhance = false

    /** May be queried by GL just before it unpacks the next thumbnail. */
    fun wantsColor(at: Long) = !closed.get() && !busy.get() && at >= next

    fun reset() {
        epoch++
        result.set(null)
        last = -1L
        prior = null
        x = 0f
        y = 0f
        requestedColor = false
        enhance = false
        candidate = null
        confirmed = null
    }

    /** Scene displacement is in tracking pixels. Positions in a Scan include the offset at submission. */
    fun update(
        luma: IntArray, width: Int, height: Int, scene: ImageShift?, at: Long, degrees: Int,
        argb: IntArray? = null,
    ): AnimalHint? {
        if (closed.get() || next == Long.MAX_VALUE) return null
        if (minOf(width, height) < 16 || luma.size < width.toLong() * height || at < 0 ||
            degrees % 90 != 0 || degrees !in 0..270) {
            reset()
            return null
        }
        val dt = at - last
        val changed = sampleChange(luma, width, height)
        val before = prior
        val speedLimit = minOf(4f, dt * .10f)
        val pan = scene != null && (!scene.x.isFinite() || !scene.y.isFinite() ||
            scene.x * scene.x + scene.y * scene.y > speedLimit * speedLimit ||
            (before != null && scene.x * before.x + scene.y * before.y > .0016f * dt * dt))
        if (last < 0 || dt !in 1..120 || width != this.width || height != this.height ||
            rotation != degrees || pan || changed > 34 || (scene == null && changed > 10)) {
            reset()
            this.width = width
            this.height = height
            rotation = degrees
            last = at
            return null
        }
        last = at
        prior = scene
        if (scene != null) {
            x += scene.x / width
            y += scene.y / height
        }

        val scan = result.getAndSet(null)
        if (scan != null && scan.epoch == epoch && at - scan.at in 0..MAX_AGE_MS) {
            val old = candidate
            val previous = old?.current()
            val found = scan.current()
            if (old != null && previous != null && found != null && scan.at - old.at in 1..2400 &&
                previous.matches(found)) confirmed = scan
            else if (found != null) confirmed = null
            candidate = scan.takeIf { found != null }
            // Alternate only after misses. The next confirmation must use the same preprocessing.
            if (found == null) enhance = !enhance
        }

        if (wantsColor(at)) {
            val color = argb?.takeIf { it.size >= width * height }
            // GL may have missed the request. Allow one extra frame before falling back to luminance.
            if (color == null && !requestedColor) requestedColor = true
            else {
                requestedColor = false
                offer(color ?: luma, width, height, degrees, color != null, Scan(epoch, at, x, y, null))
            }
        }
        return confirmed?.takeIf { at - it.at in 0..1150 }?.current()
    }

    // A skipped frame can lose the shift estimate. Bridge it only when the scene still looks the same.
    private fun sampleChange(luma: IntArray, width: Int, height: Int): Int {
        var sum = 0
        for (i in samples.indices) {
            val row = (2 * (i / 12) + 1) * height / 18
            val col = (2 * (i % 12) + 1) * width / 24
            val value = luma[row * width + col]
            sum += abs(samples[i] - value)
            samples[i] = value
        }
        return sum / samples.size
    }

    private fun Scan.current(): AnimalHint? {
        val box = hint ?: return null
        val dx = this@AnimalScout.x - x
        val dy = this@AnimalScout.y - y
        if (abs(dx) > .12f || abs(dy) > .12f) return null
        val center = FramePoint(box.point.x + dx, box.point.y + dy)
        if (center.x !in 0f..1f || center.y !in 0f..1f) return null
        return box.copy(point = center)
    }

    private fun AnimalHint.matches(other: AnimalHint): Boolean {
        if (bird != other.bird) return false
        val w = minOf(width, other.width, (width + other.width) / 2 - abs(point.x - other.point.x))
        val h = minOf(height, other.height, (height + other.height) / 2 - abs(point.y - other.point.y))
        return w > 0 && h > 0 && w * h >= .35f * (width * height + other.width * other.height - w * h)
    }

    private fun offer(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean, scan: Scan) {
        if (!busy.compareAndSet(false, true)) return
        try {
            val snapshot = pixels.copyOf(w * h)
            val boost = enhance
            executor.execute {
                var started: Long? = null
                try {
                    if (closed.get()) return@execute
                    val engine = detector ?: run {
                        background()
                        create().also { detector = it }
                    }
                    if (!scan.fresh()) return@execute
                    started = clock()
                    if (boost) contrast.apply(snapshot, w, h, color)
                    val hint = engine.detect(snapshot, w, h, degrees, color)
                    if (scan.fresh()) result.set(scan.copy(hint = hint))
                } catch (_: Exception) {
                    disable()
                } catch (_: LinkageError) {
                    disable()
                } catch (_: OutOfMemoryError) {
                    disable()
                } finally {
                    // Low duty cycle even when the CPU throttles. Never queue a second frame.
                    if (started != null && next != Long.MAX_VALUE) {
                        next = started + (7 * (clock() - started)).coerceIn(600L, 3500L)
                    }
                    busy.set(false)
                }
            }
        } catch (_: RejectedExecutionException) {
            busy.set(false)
        }
    }

    private fun Scan.fresh() = !closed.get() && this@AnimalScout.epoch == epoch && clock() - at in 0..MAX_AGE_MS

    private fun disable() {
        next = Long.MAX_VALUE
        if (!closed.get()) unavailable()
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        executor.execute {
            try { detector?.close() } catch (_: Exception) { /* Already unusable. */ }
            detector = null
        }
        executor.shutdown()
    }

    private companion object {
        const val MAX_AGE_MS = 350L
    }
}
