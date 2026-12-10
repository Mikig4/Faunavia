package it.faunavia.app

import kotlin.math.exp
import kotlin.math.hypot

/** Enter slowly, leave on the current frame. Distances are in the 144-pixel analysis grid. */
internal class TemporalFusion {
    private var quietMs = 0L
    private var driftX = 0f
    private var driftY = 0f

    fun weight(shift: ImageShift?, dtMs: Long, turning: Boolean): Float {
        if (turning || dtMs !in 1..100 || shift == null || hypot(shift.x, shift.y) > 0.018f * dtMs) {
            reset()
            return 0f
        }
        val decay = exp(-dtMs / 180.0).toFloat()
        driftX = driftX * decay + shift.x
        driftY = driftY * decay + shift.y
        if (hypot(driftX, driftY) > 0.85f) {
            quietMs = 0
            return 0f
        }
        quietMs = (quietMs + dtMs).coerceAtMost(220)
        return ((quietMs - 120) / 100f).coerceIn(0f, 1f) * 0.65f
    }

    fun reset() {
        driftX = 0f
        driftY = 0f
        quietMs = 0
    }
}
