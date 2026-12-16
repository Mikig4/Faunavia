package it.faunavia.app

import android.os.Process
import android.os.SystemClock
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.abs
import kotlin.math.roundToInt

/** Serial tracking callbacks own all history. Inference owns its model and publishes a single result. */
internal class AnimalScout(
    private val create: () -> AnimalDetector,
    private val unavailable: () -> Unit,
    private val clock: () -> Long = SystemClock::uptimeMillis,
    private val background: () -> Unit = { Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND) },
) : AutoCloseable {
    private data class Scan(
        val epoch: Long, val at: Long, val x: Float, val y: Float, val hint: AnimalHint?,
        val reference: ByteArray, val crop: AnimalCrop? = null, val boosted: Boolean = false,
    )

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
    private var inspection: Scan? = null
    private var revisit = false

    /** Keep a reference for two slow classifications only while its pixels agree. Never draw it. */
    fun inspectionHint(): AnimalHint? = inspection?.current()

    fun confirmInspection(at: Long) {
        val lastArea = inspection ?: return
        if (lastArea.at == at && lastArea.hint?.source != RegionSource.DETECTOR) revisit = true
    }
    private var requestedColor = false
    private var enhance = false
    private val path = ScanPath()
    private var settledFrom = 0L
    private var pending: ScanRequest? = null
    private var crop: AnimalCrop? = null
    private var focusTurn = 0

    /** May be queried by GL just before it unpacks the next thumbnail. */
    fun wantsColor(at: Long) = !closed.get() && !busy.get() && at >= next

    /** Call on the tracking worker after update. Skipping this keeps the thumbnail-only mode. */
    fun nextTile(at: Long, cue: FramePoint?, focus: FramePoint? = null): ScanRequest? {
        if (last < 0 || last - settledFrom < 180 || !wantsColor(at)) return null
        pending?.takeIf { last - it.at in 0..120 }?.let { return it }
        val animal = candidate?.takeIf { last - it.at in 0..CONFIRM_MS }?.current()
        val again = inspection?.takeIf { revisit && last - it.at in 1100..CONFIRM_MS }?.current()
        if (animal == null && again != null && (focus == null || again.covers(focus))) {
            revisit = false
            val motion = again.source == RegionSource.MOVEMENT
            val window = if (motion || focus != null) ScanWindow(again.point, again.width, again.height) else ScanWindow.FULL
            return ScanRequest(window, last, next, motion, confirmation = true, target = focus).also { pending = it }
        }
        val window = if (animal != null) {
            // Include the complete subject, increasing detail for the species model on confirmation.
            val size = maxOf(animal.width * width, animal.height * height) / maxOf(width, height)
            ScanWindow.around(animal.point, (size * 2.1f).coerceIn(.18f, 1f), width, height)
        } else if (focus != null) {
            // Two turns per magnification, so the second reading can independently confirm the first.
            val fraction = when (focusTurn / 2) { 0 -> .24f; 1 -> .13f; else -> .42f }
            focusTurn = (focusTurn + 1) % 6
            ScanWindow.around(focus, fraction, width, height)
        } else path.next(width, height, cue, progressive = true)
        return ScanRequest(window, last, next, motion = focus == null && animal == null && path.served,
            target = focus).also { pending = it }
    }

    /** At most one owned colour crop per inference, either a confirmed box or a region to verify. */
    fun takeCrop(): AnimalCrop? = crop.also { crop = null }

    fun reset() {
        epoch++
        result.set(null)
        last = -1L
        prior = null
        pending = null
        crop = null
        path.reset()
        focusTurn = 0
        x = 0f
        y = 0f
        requestedColor = false
        enhance = false
        candidate = null
        confirmed = null
        inspection = null
        revisit = false
    }

    /** Scene displacement is in tracking pixels. Positions in a Scan include the offset at submission. */
    fun update(
        luma: IntArray, width: Int, height: Int, scene: ImageShift?, at: Long, degrees: Int,
        argb: IntArray? = null, tile: ScanTile? = null, inspect: Boolean = false, focus: FramePoint? = null,
    ): AnimalHint? {
        crop = null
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
            settledFrom = at
            last = at
            return null
        }
        // A steady view can tolerate sub-pixel jitter and an occasional skipped registration.
        val moving = if (scene == null) changed > 5
            else scene.x * scene.x + scene.y * scene.y > .000625f * dt * dt
        if (moving) {
            settledFrom = at
            pending = null
        }
        last = at
        prior = scene
        if (scene != null) {
            x += scene.x / width
            y += scene.y / height
        }

        val area = inspection
        if (area != null && (!inspect || at - area.at > 4500 || !area.stillHere(luma))) {
            inspection = null
            revisit = false
        }
        val scan = result.getAndSet(null)
        if (scan != null && scan.epoch == epoch && at - scan.at in 0..MAX_AGE_MS &&
            (at - scan.at <= 350 || scan.hint == null || scan.stillHere(luma))) {
            val old = candidate
            val previous = old?.current()
            val found = scan.current()?.takeIf { focus == null || it.covers(focus) }
            if (old != null && previous != null && found != null && scan.at - old.at in 1..CONFIRM_MS &&
                (scan.at - old.at <= 2400 || old.stillHere(luma)) && previous.matches(found)) {
                confirmed = scan
                crop = scan.crop
            } else if (found != null) confirmed = null
            candidate = scan.takeIf { found != null }
            val recent = confirmed
            if (found != null) {
                inspection = if (inspect && confirmed === scan) scan.copy(crop = null) else null
                revisit = false
            } else if (inspect && scan.hint == null && scan.crop != null &&
                (recent == null || at - recent.at > 1150)) {
                val region = scan.copy(hint = scan.crop.hint, crop = null)
                if (region.stillHere(luma) && (focus == null || region.current()?.covers(focus) == true)) {
                    inspection = region
                    revisit = false
                    crop = scan.crop
                }
            }
            if (scan.hint == null && inspection?.hint?.source == RegionSource.DETECTOR) inspection = null
            // Alternate only after misses. The next confirmation must use the same preprocessing.
            enhance = if (found == null) !enhance else scan.boosted
        }

        if (wantsColor(at)) {
            val high = tile?.takeIf { it.request === pending && at - it.request.at in 0..150 }
            val color = argb?.takeIf { it.size >= width * height }
            // GL may have missed the request. Allow one extra frame before falling back to luminance.
            if (high == null && color == null && !requestedColor) requestedColor = true
            else {
                requestedColor = false
                pending = null
                val scan = Scan(epoch, at, x, y, null, ByteArray(width * height) { luma[it].toByte() })
                offer(color ?: luma, width, height, degrees, color != null, scan, high,
                    inspect && at - settledFrom >= 180, focus)
            }
        }
        val shown = confirmed ?: return null
        // A negative rescan ends the extra grace period, even on an identical background.
        if (at - shown.at > 1150 && (candidate == null || at - shown.at > 2000 || !shown.stillHere(luma))) {
            confirmed = null
            return null
        }
        return shown.current()
    }

    /** Only extend a slow result on a continuous, stationary view with unchanged subject pixels. */
    private fun Scan.stillHere(luma: IntArray): Boolean {
        val box = hint ?: return false
        if (at < settledFrom || current() == null) return false
        val dx = ((this@AnimalScout.x - x) * width).roundToInt()
        val dy = ((this@AnimalScout.y - y) * height).roundToInt()
        var difference = 0
        var changed = 0
        for (i in 0 until 64) {
            val col = ((box.point.x + (i % 8 - 3.5f) * box.width / 8) * width).toInt()
            val row = ((box.point.y + (i / 8 - 3.5f) * box.height / 8) * height).toInt()
            if (col !in 0 until width || row !in 0 until height ||
                col + dx !in 0 until width || row + dy !in 0 until height) return false
            val delta = abs((reference[row * width + col].toInt() and 255) - luma[(row + dy) * width + col + dx])
            difference += delta
            if (delta > 24) changed++
        }
        return changed <= 10 && difference <= 64 * 12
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

    private fun AnimalHint.matches(other: AnimalHint) = bird == other.bird && overlap(other) >= .35f

    private fun offer(
        pixels: IntArray, width: Int, height: Int, degrees: Int, hasColor: Boolean, scan: Scan, tile: ScanTile?,
        inspect: Boolean, focus: FramePoint?,
    ) {
        if (!busy.compareAndSet(false, true)) return
        try {
            val snapshot = if (tile == null) pixels.copyOf(width * height) else null
            // A newly cued region has not failed detection yet. Preserve its natural colours first.
            val boost = enhance && tile?.request?.motion != true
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
                    val w = tile?.geometry?.width ?: width
                    val h = tile?.geometry?.height ?: height
                    val color = tile != null || hasColor
                    val original = tile?.argb() ?: requireNotNull(snapshot)
                    // Re-read the same area on the next scheduled turn. The species model can
                    // verify a butterfly without another COCO pass that has no butterfly class.
                    val confirming = inspect && tile?.request?.confirmation == true
                    val local = if (confirming) null else {
                        val image = if (boost) original.copyOf().also { contrast.apply(it, w, h, color) } else original
                        if (focus == null) engine.detect(image, w, h, degrees, color)
                        else engine.regions(image, w, h, degrees, color).firstOrNull {
                            (tile?.geometry?.restore(it) ?: it).covers(focus)
                        }
                    }
                    if (!scan.fresh()) return@execute
                    val hint = local?.let { tile?.geometry?.restore(it) ?: it }
                    val region = when {
                        !color -> null
                        local != null && hint != null -> animalCrop(original, w, h, degrees, scan.at, local, hint)
                        inspect && focus != null && tile == null -> {
                            val area = ScanWindow.around(focus, .30f, w, h)
                            val target = AnimalHint(focus, area.width, area.height, false, RegionSource.SELECTED)
                            animalCrop(original, w, h, degrees, scan.at, target, target)
                        }
                        inspect -> inspectionCrop(original, w, h, degrees, scan.at, tile)
                        else -> null
                    }
                    if (scan.fresh()) result.set(scan.copy(hint = hint, crop = region, boosted = boost))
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
        const val MAX_AGE_MS = 850L
        const val CONFIRM_MS = 3800L
    }
}
