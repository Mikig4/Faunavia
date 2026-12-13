package it.faunavia.app

import kotlin.math.hypot

/** One bounded opportunity after a manual exposure. Never follow a different eye or a pan. */
internal class SecondShot(
    private val start: Long, private val rotation: Int, private val anchor: FramePoint,
    private val radius: Float, initialEye: Long?,
) {
    val until = start + WINDOW_MS
    private var lastEye = start
    private var id = initialEye
    private var refining = false
    private var previous: ImageShift? = null
    var first: ScopeFrame? = null

    fun follows(
        at: Long, degrees: Int, turning: Boolean, scene: ImageShift?, dt: Long,
        eye: DigiscopingAutoTarget.Reading?,
    ): Boolean {
        if (at >= until || rotation != degrees || dt > MAX_GAP_MS) return false
        if (at <= start) return true
        val prev = previous
        previous = scene
        val pan = scene != null && dt in 1..120 &&
            (hypot(scene.x, scene.y) > .10f * dt ||
                (prev != null && scene.x * prev.x + scene.y * prev.y > .0016f * dt * dt))
        // The finger pressing the rocker can jolt the binoculars. Briefly retain the original
        // template only, with no stability credit and no permission to pick a replacement.
        if (turning || pan) return id != null && at - start <= 140
        if (id != null && at - lastEye > MAX_GAP_MS) return false
        val p = eye?.point ?: return true
        if (!eye.eye || (id != null && id != eye.id) || hypot(anchor.x - p.x, anchor.y - p.y) > radius) return false
        id = eye.id
        lastEye = at
        return true
    }

    /** Do not start a focus sweep when the eye is already crisp. Finish any sweep we did start. */
    fun settled(quality: Float, stable: Boolean, refine: () -> Boolean): Boolean {
        if (!refining) {
            if (!stable) return false
            if (quality in EyeClarity.MIN_QUALITY..1f) return true
            refining = true
        }
        return refine()
    }

    companion object {
        const val WINDOW_MS = 2000L
        const val MAX_GAP_MS = 450L
    }
}

/** The camera delivers one terminal event per accepted request, in order, even if IO overlaps. */
internal class CaptureReceipts {
    private data class Request(val pair: SecondShot?, val second: Boolean)
    private val queue = ArrayDeque<Request>()
    val pending get() = queue.isNotEmpty()

    fun accepted(pair: SecondShot?, second: Boolean) { queue.addLast(Request(pair, second)) }
    fun clear() = queue.clear()

    fun finish(event: CameraEvent): CameraEvent? {
        val request = queue.removeFirstOrNull() ?: return null
        val pair = request.pair ?: return event
        val frame = (event as? CameraEvent.Saved)?.series?.frames?.singleOrNull()
        if (!request.second) {
            pair.first = frame
            return event
        }
        val original = pair.first ?: return if (event == CameraEvent.Missed) null else event
        // A stale or failed optional shot must not replace the first exposure in the review.
        if (frame == null) return null
        return CameraEvent.Saved(ScopeSeries(listOf(original, frame), requested = 2, subject = true))
    }
}
