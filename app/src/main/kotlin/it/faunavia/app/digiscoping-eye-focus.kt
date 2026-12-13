package it.faunavia.app

import kotlin.math.abs

/** Distance is in diopters on calibrated lenses, in a vendor-specific scale otherwise. */
internal class EyeFocusRange(val nearest: Float, calibrated: Boolean) {
    val step = if (calibrated) minOf(.15f, nearest * .025f) else nearest * .025f
}

/**
 * Camera-thread contrast search. A score and a stationary lens result can arrive in either order.
 * The first position comes from normal AF. Probe its neighbours, then verify the winning position.
 */
internal class EyeFocusSweep(private val range: EyeFocusRange, private val startMs: Long) {
    companion object {
        const val BASELINE_MS = 450L
        const val RETURN_MS = 1080L
        const val TIMEOUT_MS = 1500L
    }

    private data class Reading(val value: Float, val atMs: Long)
    private val distances = linkedMapOf<Long, Reading>()
    private val scores = linkedMapOf<Long, Reading>()
    private var lastStamp = 0L
    private var center = Float.NaN
    private val probes = ArrayDeque<Float>()
    private val samples = FloatArray(3)
    private var count = 0
    private var bestDistance = Float.NaN
    private var bestScore = 0f
    private var verifying = false
    var distance: Float? = null
        private set
    var complete = false
        private set

    fun tick(nowMs: Long) {
        if (complete) return
        val age = nowMs - startMs
        when {
            age >= TIMEOUT_MS || (age >= BASELINE_MS && distance == null) -> {
                distance = null
                complete = true
            }
            age >= RETURN_MS && !verifying -> verifyBest()
        }
    }

    fun lens(stampNs: Long, actual: Float, manual: Boolean, stationary: Boolean, nowMs: Long) {
        if (!stationary || actual !in 0f..range.nearest || manual != (distance != null)) return
        if (distance?.let { abs(actual - it) > range.step * .35f } == true) return
        pair(stampNs, actual, nowMs, isLens = true)
    }

    fun detail(stampNs: Long, sharpness: Float, stable: Boolean, nowMs: Long) {
        if (stable && sharpness in 0f..1f) pair(stampNs, sharpness, nowMs, isLens = false)
    }

    private fun pair(stamp: Long, value: Float, nowMs: Long, isLens: Boolean) {
        if (complete || stamp <= lastStamp || nowMs < startMs) return
        val other = (if (isLens) scores else distances).remove(stamp)
        if (other == null) {
            val waiting = if (isLens) distances else scores
            waiting[stamp] = Reading(value, nowMs)
            if (waiting.size > 8) waiting.remove(waiting.keys.first())
            return
        }
        if (abs(nowMs - other.atMs) > 160) return
        lastStamp = stamp
        val actual = if (isLens) value else other.value
        val score = if (isLens) other.value else value
        if (verifying) {
            // Require a fresh, sharp frame at the chosen setting, also when returning to the AF origin.
            if (score >= bestScore * .85f) complete = true
            return
        }
        if (distance == null && (count == 0 || abs(actual - center) > range.step * .25f)) {
            center = actual
            count = 0
        }
        samples[count++] = score
        if (count < samples.size) return
        samples.sort()
        val median = samples[1]
        if (distance == null) {
            bestScore = median
            bestDistance = center
            if (center + range.step <= range.nearest) probes.add(center + range.step)
            if (center - range.step >= 0f) probes.add(center - range.step)
        } else if (median > bestScore + maxOf(.001f, bestScore * .03f)) {
            bestScore = median
            bestDistance = actual
        }
        if (probes.isEmpty()) verifyBest() else move(probes.removeFirst())
    }

    private fun verifyBest() {
        // A completely blurred origin may still have a sharp neighbour. With no signal anywhere,
        // release the lens instead of accepting a zero-score confirmation.
        if (bestScore <= 0f) {
            distance = null
            complete = true
            return
        }
        verifying = true
        move(bestDistance)
    }

    private fun move(target: Float) {
        distance = target
        count = 0
        scores.clear()
        distances.clear()
    }
}
