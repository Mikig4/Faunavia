package it.faunavia.app

import kotlin.math.hypot

/** The thumbnail is for tracking only. Resolve the current eye inside the previous hint's native crop. */
internal class EyePatch(val width: Int, val height: Int, val left: Int, val top: Int) {
    companion object { const val SIDE = 96 }
    val luma = IntArray(SIDE * SIDE)

    fun score(point: FramePoint): Float {
        val x = point.x * width - left
        val y = point.y * height - top
        // Include the eyelid and glint even if the 144 px tracker is a few native pixels off centre.
        val radius = (minOf(width, height) * .02f).coerceIn(18f, 22f)
        if (minOf(x, y, SIDE - x, SIDE - y) < radius + 4f) return Float.NaN
        return eyeSharpness(luma, SIDE, SIDE, x, y, radius)
    }
}

internal enum class EyeWait(val label: String) {
    SEEK("Cerco l’occhio…"),
    LOST("Ho perso l’occhio · riprova se hai cambiato soggetto"),
    REFINE("Affino il fuoco…"),
    DETAIL("Occhio poco nitido · regola l’ottica"),
    STEADY("Attendo stabilità…"),
    LIGHT("Attendo la regolazione della luce…"),
    READY("Occhio nitido · mantieni la posizione"),
}

/** A volume press can acquire one eye. It must never silently switch birds. */
internal class EyeGate {
    private val clarity = EyeClarity()
    private var start = 0L
    var pinned: Long? = null
        private set
    var wait: EyeWait? = null
        private set
    var sharp = false
        private set

    fun reset() {
        pinned = null
        wait = null
        sharp = false
        clarity.reset()
    }

    fun arm(id: Long?, now: Long) {
        reset()
        start = now
        pinned = id
        wait = if (id == null) EyeWait.SEEK else EyeWait.STEADY
    }

    fun observe(
        eye: DigiscopingAutoTarget.Reading?, at: Long, quality: Float,
        scene: ImageShift?, dt: Long, exposure: Float, readiness: ScopeReadiness,
        refine: (Long, Float, Boolean) -> Boolean,
    ): Boolean {
        val armed = wait != null
        if (armed && at <= start) return false
        if (eye == null || !eye.eye || eye.point == null || (pinned != null && eye.id != pinned)) {
            sharp = false
            clarity.reset()
            if (armed) wait = if (pinned == null) EyeWait.SEEK else EyeWait.LOST
            return false
        }
        if (armed) pinned = eye.id
        val limit = minOf(.017f, .32f / exposure.coerceAtLeast(1f)) * dt
        fun still(s: ImageShift?) = s != null && hypot(s.x, s.y) <= limit
        val stable = dt in 1..120 && still(eye.shift) && still(scene)
        val settled = !armed || refine(eye.id, quality, stable && quality.isFinite())
        sharp = clarity.observe(eye.id, at, if (settled) quality else 0f) && readiness == ScopeReadiness.READY
        if (armed) wait = when {
            !stable -> EyeWait.STEADY
            readiness == ScopeReadiness.EXPOSURE -> EyeWait.LIGHT
            !settled || readiness == ScopeReadiness.FOCUS -> EyeWait.REFINE
            !sharp -> EyeWait.DETAIL
            else -> EyeWait.READY
        }
        return sharp && stable
    }
}
