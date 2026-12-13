package it.faunavia.app

import android.hardware.camera2.CameraMetadata.*
import kotlin.math.abs
import kotlin.math.roundToInt

internal enum class ScopeOptic(val label: String, val settleMs: Long) {
    BINOCULARS("Binocolo", 200), SCOPE("Cannocchiale", 400),
}

internal enum class ScopeReadiness { READY, FOCUS, EXPOSURE }

/** Missing metadata (e.g. a fixed-focus LEGACY camera) must not block capture. */
internal fun scopeReadiness(af: Int?, ae: Int?, seeking: Boolean): ScopeReadiness = when {
    seeking || af == CONTROL_AF_STATE_PASSIVE_SCAN || af == CONTROL_AF_STATE_ACTIVE_SCAN ||
        af == CONTROL_AF_STATE_PASSIVE_UNFOCUSED || af == CONTROL_AF_STATE_NOT_FOCUSED_LOCKED -> ScopeReadiness.FOCUS
    ae == CONTROL_AE_STATE_SEARCHING || ae == CONTROL_AE_STATE_PRECAPTURE -> ScopeReadiness.EXPOSURE
    else -> ScopeReadiness.READY
}

internal val frameCenter = FramePoint(.5f, .5f)
internal data class MeterBox(val x: Int, val y: Int, val side: Int)

/** Camera2 regions use the active array after zoomRatio, not a second crop by the zoom factor. */
internal fun FramePoint.meterBox(width: Int, height: Int, previewAspect: Float, fraction: Float): MeterBox {
    val aspect = width.toFloat() / height
    val center = toStill(previewAspect, aspect)
    val shortSide = minOf(width.toFloat(), height.toFloat(), width / previewAspect, height * previewAspect)
    val side = (shortSide * fraction).roundToInt().coerceIn(1, minOf(width, height))
    return MeterBox((center.x * width - side / 2f).roundToInt().coerceIn(0, width - side),
        (center.y * height - side / 2f).roundToInt().coerceIn(0, height - side), side)
}

/** Do not require texture before AF: a blurred, illuminated target may become trackable only after focusing. */
internal fun illuminatedTap(luma: IntArray, w: Int, h: Int, x: Int, y: Int): Boolean {
    if (x !in 4 until w - 4 || y !in 4 until h - 4) return false
    var lit = 0
    for (dy in -4..4 step 2) for (dx in -4..4 step 2) if (luma[(y + dy) * w + x + dx] >= 18) lit++
    return lit >= 20
}

/** Accept only a compact, roughly circular patch surrounded by dark pixels. Ignore isolated glints. */
internal fun eyepieceCenter(luma: IntArray, w: Int, h: Int): FramePoint? {
    var left = w
    var right = 0
    var top = h
    var bottom = 0
    var lit = 0
    for (y in 1 until h - 1 step 2) for (x in 1 until w - 1 step 2) {
        val i = y * w + x
        if (luma[i] < 18 || luma[i - 1] < 18 || luma[i + 1] < 18 || luma[i - w] < 18 || luma[i + w] < 18) continue
        left = minOf(left, x); right = maxOf(right, x)
        top = minOf(top, y); bottom = maxOf(bottom, y)
        lit++
    }
    val dx = right - left + 2
    val dy = bottom - top + 2
    if (minOf(dx, dy) < 16 || left < 3 || top < 3 || right >= w - 3 || bottom >= h - 3 ||
        dx.toFloat() / dy !in .8f..1.25f || lit * 4f / (dx * dy) !in 0.52f..0.90f) return null
    return FramePoint((left + right) / (2f * w), (top + bottom) / (2f * h))
}

/** Move the default measuring point only after several agreeing frames. A tap always takes priority. */
internal class EyepieceMeter {
    var point = frameCenter
        private set
    private var candidate = frameCenter
    private var repeats = 0

    fun update(detected: FramePoint?): Boolean {
        val next = detected ?: frameCenter
        if (next.distance(candidate) > .035f) { candidate = next; repeats = 0 }
        if (++repeats < 5 || candidate.distance(point) < .055f) return false
        point = candidate
        return true
    }

    private fun FramePoint.distance(other: FramePoint) = maxOf(abs(x - other.x), abs(y - other.y))
}
