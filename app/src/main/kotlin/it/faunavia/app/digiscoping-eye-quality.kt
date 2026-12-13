package it.faunavia.app

import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.sqrt

/** Unsharpened, unregistered preview luma. All coordinates and the ROI radius are native crop pixels. */
internal fun eyeSharpness(luma: IntArray, width: Int, height: Int, x: Float, y: Float, radius: Float): Float {
    if (width < 7 || height < 7 || luma.size < width.toLong() * height ||
        !x.isFinite() || !y.isFinite() || !radius.isFinite() || radius < 4f ||
        x - radius < 3 || y - radius < 3 || x + radius > width - 4 || y + radius > height - 4) return 0f

    val inverseRadius2 = 1f / (radius * radius)
    var mass = 0f
    var noise = 0f
    var xx = 0f
    var xy = 0f
    var yy = 0f
    var wide = 0f
    var dot = 0f
    var sumX = 0f
    var sumY = 0f
    var sumLength = 0f
    var squaredEnergy = 0f
    val left = ceil(x - radius).toInt()
    val right = floor(x + radius).toInt()
    for (row in ceil(y - radius).toInt()..floor(y + radius).toInt()) {
        val dy = row - y
        for (col in left..right) {
            val dx = col - x
            val falloff = 1f - (dx * dx + dy * dy) * inverseRadius2
            if (falloff <= 0f) continue
            val weight = falloff * falloff
            val i = row * width + col

            // Sobel derivatives at distances one and three. Orthogonal smoothing is the same at
            // both scales, and their disjoint samples keep white noise out of the expected dot product.
            val gx = (line(luma, i + 1, width) - line(luma, i - 1, width)) * .25f
            val gy = (line(luma, i + width, 1) - line(luma, i - width, 1)) * .25f
            val wx = (line(luma, i + 3, width) - line(luma, i - 3, width)) * .25f
            val wy = (line(luma, i + 3 * width, 1) - line(luma, i - 3 * width, 1)) * .25f
            val energy = gx * gx + gy * gy
            mass += weight
            xx += weight * gx * gx
            xy += weight * gx * gy
            yy += weight * gy * gy
            wide += weight * (wx * wx + wy * wy)
            dot += weight * (gx * wx + gy * wy)
            sumX += weight * gx
            sumY += weight * gy
            sumLength += weight * sqrt(energy)
            squaredEnergy += weight * weight * energy * energy

            // Immerkær's high-pass stencil estimates local noise without treating a ramp as texture.
            val corners = luma[i - width - 1] + luma[i - width + 1] + luma[i + width - 1] + luma[i + width + 1]
            val sides = luma[i - width] + luma[i + width] + luma[i - 1] + luma[i + 1]
            noise += weight * abs(corners - 2 * sides + 4 * luma[i])
        }
    }

    val sigma = .208886f * noise / mass // sqrt(pi / 2) / 6
    val noiseEnergy = 1.5f * sigma * sigma * mass // two gradient components of variance 3/4 each
    val fine = xx + yy - noiseEnergy
    val coarse = wide - noiseEnergy
    if (fine <= 0f || coarse <= 0f || dot <= 0f) return 0f

    // On a broad ramp the wide gradient is three times the fine one. A narrow edge has
    // extra fine-scale energy even at the same contrast. Keep a continuous score for lens search.
    val extra = fine - dot / 3f
    if (extra <= 0f) return 0f
    val focus = extra / (extra + .185f * dot)

    // A branch or rim has one dominant orientation. A hot pixel has too little spatial support.
    val spread = 1f - sqrt((xx - yy) * (xx - yy) + 4f * xy * xy) / fine
    val bias = sqrt(sumX * sumX + sumY * sumY) / sumLength
    val support = (xx + yy) * (xx + yy) / squaredEnergy
    val structure = minOf((spread - .10f) / .32f, (.70f - bias) / .24f, (support - 8f) / 18f)
    val agreement = dot / sqrt(fine * coarse)
    val signal = sqrt(fine / mass) / maxOf(16f, 2.1f * sigma)
    val confidence = minOf(structure, (agreement - .12f) / .18f, signal).coerceIn(0f, 1f)
    return focus * confidence
}

private fun line(luma: IntArray, i: Int, step: Int) = luma[i - step] + 2 * luma[i] + luma[i + step]

/** Per-target shutter gate. Feed a zero score when a measurement is missing or the eye is lost. */
internal class EyeClarity {
    private var target = 0L
    private var last = -1L
    private var peak = 0f
    private var previous = 0f
    private var clear = false

    fun reset() {
        last = -1L
        peak = 0f
        previous = 0f
        clear = false
    }

    fun observe(id: Long, at: Long, quality: Float): Boolean {
        if (at < 0 || (last >= 0 && at <= last)) {
            previous = 0f
            clear = false
            return false
        }
        if (id != target || last < 0 || at - last > MAX_GAP_MS) reset()
        val sample = if (quality in 0f..1f) quality else 0f
        // Let past maxima decay instead of permanently rejecting a changed head pose or exposure.
        if (last >= 0) peak *= 1f - (at - last) / 2000f
        peak = maxOf(peak, sample)
        val threshold = maxOf(MIN_QUALITY, peak * if (clear) .82f else .90f)
        clear = previous >= threshold && sample >= threshold
        previous = if (sample >= threshold) sample else 0f
        target = id
        last = at
        return clear
    }

    companion object {
        const val MIN_QUALITY = .55f
        const val MAX_GAP_MS = 150L
    }
}
