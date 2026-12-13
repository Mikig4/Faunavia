package it.faunavia.app

import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Match the original patch at the tap, so a failed match cannot train the tracker on the background. */
internal class DigiscopingSubject private constructor(
    val width: Int, val height: Int, start: ImageShift, offset: ImageShift, selectedAt: Long, private val patch: IntArray,
) {
    var position = start
        private set
    var confirmed = false
        private set
    private var acquireFrom = selectedAt
    var expiresAt = selectedAt + ACQUISITION_MS
        private set
    private val anchor = ImageShift(start.x / width + offset.x, start.y / height + offset.y)
    private var beyondSince: Long? = null
    val desiredOffset get() = ImageShift(anchor.x - position.x / width, anchor.y - position.y / height)

    // A JPEG burst or DNG write may stall the preview. Keep the template, not proof of stillness.
    fun resumeAfterCapture(at: Long) {
        acquireFrom = at
        expiresAt = at + ACQUISITION_MS
        confirmed = false
        beyondSince = null
    }

    /** UI thread only. Return raw travel in the same 144-pixel units as the exposure gate. */
    fun observe(match: ImageShift?, at: Long, continuous: Boolean, ageMs: Long = 0): ImageShift? {
        if (at < acquireFrom) return null
        val fresh = ageMs in 0..100
        // Delayed matches can preserve the selection, but never move the marker or allow a shot.
        if (match != null && ageMs in 0..300) {
            expiresAt = if (fresh) at + LOSS_MS else maxOf(expiresAt, at + LOSS_MS)
        }
        val factor = 144f / maxOf(width, height)
        val raw = if (match != null && fresh && confirmed && continuous) {
            ImageShift((match.x - position.x) * factor, (match.y - position.y) * factor)
        } else null
        confirmed = match != null && fresh
        if (match != null && fresh) position = match else beyondSince = null
        return raw
    }

    fun leavingFrame(at: Long, margin: Float, turning: Boolean): Boolean {
        val desired = desiredOffset
        val outside = maxOf(abs(desired.x), abs(desired.y)) > margin * (if (turning) 0.85f else 1.25f)
        beyondSince = if (outside) beyondSince ?: at else null
        return beyondSince?.let { at - it >= 150 } == true
    }
    private val sum = patch.sum()
    private val energy = patch.size * patch.sumOf { it * it } - sum * sum
    private val search = (maxOf(width, height) * 0.15f).roundToInt()
    private val side = 2 * search + 1
    private val scores = FloatArray(side * side)
    private val filtered = IntArray(width * height)

    fun locate(frame: IntArray, near: ImageShift): ImageShift? {
        val cx = near.x.roundToInt()
        val cy = near.y.roundToInt()
        val reach = search + RADIUS
        val firstX = (cx - reach).coerceAtLeast(1)
        val lastX = (cx + reach).coerceAtMost(width - 2)
        for (y in (cy - reach).coerceAtLeast(1)..(cy + reach).coerceAtMost(height - 2)) {
            for (x in firstX..lastX) {
                val i = y * width + x
                filtered[i] = smooth(frame, width, i)
            }
        }
        scores.fill(-1f)
        var best = -1f
        var index = -1
        for (dy in -search..search) {
            val y = cy + dy
            if (y !in BORDER until height - BORDER) continue
            for (dx in -search..search) {
                val x = cx + dx
                if (x !in BORDER until width - BORDER) continue
                var total = 0
                var squares = 0
                var dot = 0
                var k = 0
                for (row in -RADIUS..RADIUS step 2) {
                    val base = (y + row) * width + x
                    for (col in -RADIUS..RADIUS step 2) {
                        val v = filtered[base + col]
                        total += v; squares += v * v; dot += v * patch[k++]
                    }
                }
                val variance = patch.size * squares - total * total
                if (variance < MIN_ENERGY) continue
                val score = ((patch.size * dot - sum * total) / sqrt(energy.toDouble() * variance)).toFloat()
                val at = (dy + search) * side + dx + search
                scores[at] = score
                if (score > best) { best = score; index = at }
            }
        }
        if (best < 0.80f) return null
        val x = index % side
        val y = index / side
        if (x !in 1 until side - 1 || y !in 1 until side - 1) return null
        if (scores.indices.any { (abs(it % side - x) > 2 || abs(it / side - y) > 2) && scores[it] > best - 0.065f }) return null
        fun fraction(step: Int): Float {
            val l = scores[index - step]
            val r = scores[index + step]
            return ((r - l) / (2 * (2 * best - l - r)).coerceAtLeast(0.001f)).coerceIn(-0.5f, 0.5f)
        }
        return ImageShift(cx + x - search + fraction(1), cy + y - search + fraction(side))
    }

    companion object {
        // Give the initial AF sweep and analysis-size change time to deliver the first usable frame.
        private const val ACQUISITION_MS = 2500L
        const val LOSS_MS = 450L
        private const val RADIUS = 6
        private const val BORDER = RADIUS + 1
        private const val MIN_ENERGY = 49 * 49 * 6 * 6

        // A 3x3 Gaussian reduces aliasing when fine detail moves by a fraction of an analysis pixel.
        private fun smooth(pixels: IntArray, w: Int, i: Int): Int {
            val sides = pixels[i - w] + pixels[i + w] + pixels[i - 1] + pixels[i + 1]
            val corners = pixels[i - w - 1] + pixels[i - w + 1] + pixels[i + w - 1] + pixels[i + w + 1]
            return (pixels[i] * 4 + sides * 2 + corners + 8) shr 4
        }

        fun select(frame: IntArray, width: Int, height: Int, x: Int, y: Int,
            offset: ImageShift, at: Long): DigiscopingSubject? {
            if (x !in BORDER until width - BORDER || y !in BORDER until height - BORDER) return null
            val patch = IntArray(49)
            var i = 0
            var dark = 0
            for (dy in -RADIUS..RADIUS step 2) for (dx in -RADIUS..RADIUS step 2) {
                val atPixel = (y + dy) * width + x + dx
                if (frame[atPixel] < 18) dark++
                patch[i++] = smooth(frame, width, atPixel)
            }
            if (dark > 7) return null
            val subject = DigiscopingSubject(width, height, ImageShift(x.toFloat(), y.toFloat()), offset, at, patch)
            return subject.takeIf { it.energy >= MIN_ENERGY }
        }
    }
}
