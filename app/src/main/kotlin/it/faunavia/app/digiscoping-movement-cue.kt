package it.faunavia.app

import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.roundToInt

/** One local motion hint on the raw analysis grid. This neither identifies nor selects an animal. */
internal class MovementCue {
    private var width = 0
    private var height = 0
    private var current = ShortArray(0)
    private var previous = ShortArray(0)
    private var last = -1L
    private var lastShift: ImageShift? = null
    private var x = 0f
    private var y = 0f
    private var hits = 0
    private var since = 0L

    fun reset() {
        last = -1L
        lastShift = null
        hits = 0
    }

    /** Scene is the previous-to-current displacement in grid pixels. Pass null across skipped frames. */
    fun update(luma: IntArray, width: Int, height: Int, scene: ImageShift?, at: Long): FramePoint? {
        if (minOf(width, height) < 16 || luma.size < width.toLong() * height || at < 0) {
            reset()
            return null
        }
        if (this.width != width || this.height != height) {
            reset()
            this.width = width
            this.height = height
            current = ShortArray(width * height)
            previous = ShortArray(width * height)
        }
        val swap = previous
        previous = current
        current = swap
        // The producer can immediately reuse its array. A small Gaussian reduces sampling noise.
        for (row in 1 until height - 1) for (col in 1 until width - 1) {
            val i = row * width + col
            val sides = luma[i - width] + luma[i + width] + luma[i - 1] + luma[i + 1]
            val corners = luma[i - width - 1] + luma[i - width + 1] + luma[i + width - 1] + luma[i + width + 1]
            current[i] = ((4 * luma[i] + 2 * sides + corners + 8) shr 4).toShort()
        }

        val dt = if (last < 0) 0 else at - last
        last = at
        val prior = lastShift
        if (scene == null || !scene.x.isFinite() || !scene.y.isFinite() || dt !in 1..120) {
            lastShift = null
            hits = 0
            return null
        }
        lastShift = scene
        val speedLimit = minOf(4f, dt * .10f)
        val pan = scene.x * scene.x + scene.y * scene.y > speedLimit * speedLimit ||
            (prior != null && scene.x * prior.x + scene.y * prior.y > .0016f * dt * dt)
        if (pan || !findChange(scene)) {
            hits = 0
            return null
        }
        if (hits == 0) since = at
        hits++
        return if (hits >= 3 && at - since >= 50) FramePoint(x / width, y / height) else null
    }

    private fun findChange(scene: ImageShift): Boolean {
        // Warp the previous grid into the current frame at subpixel precision, without a third buffer.
        val dx = floor(-scene.x).toInt()
        val dy = floor(-scene.y).toInt()
        val fx = ((-scene.x - dx) * 256).roundToInt()
        val fy = ((-scene.y - dy) * 256).roundToInt()
        val offset = dy * width + dx
        val left = maxOf(7, 7 - dx)
        val top = maxOf(7, 7 - dy)
        val right = minOf(width - 8, width - 8 - dx)
        val bottom = minOf(height - 8, height - 8 - dy)

        var samples = 0
        var bias = 0
        var change = 0
        for (row in top..bottom step 3) for (col in left..right step 3) {
            val i = row * width + col
            val old = interpolated(i + offset, fx, fy)
            if (old < 18 || current[i] < 18) continue
            val delta = current[i] - old
            bias += delta
            change += abs(delta)
            samples++
        }
        // Exposure jumps, bad registration and widespread motion suppress the whole cue.
        if (samples < 24 || abs(bias) > 10 * samples || change > 13 * samples) return false
        bias /= samples
        val threshold = maxOf(9, 5 + 2 * change / samples)

        var positive = 0
        var negative = 0
        var sumX = 0
        var sumY = 0
        var pixels = 0
        var minX = width
        var maxX = 0
        var minY = height
        for (row in top..bottom step 5) for (col in left..right step 5) {
            val middle = row * width + col
            if (!insideField(current, middle) || !insideField(previous, middle + offset)) continue
            var brighter = 0
            var darker = 0
            var changed = 0
            var localX = 0
            var localY = 0
            for (v in row - 2..row + 2) for (u in col - 2..col + 2) {
                val i = v * width + u
                val delta = current[i] - interpolated(i + offset, fx, fy) - bias
                if (abs(delta) <= threshold) continue
                // Allow a quarter pixel of registration error along high-contrast boundaries.
                val gradient = maxOf(abs(current[i + 1] - current[i - 1]), abs(current[i + width] - current[i - width]))
                val weight = minOf(40, abs(delta) - threshold - gradient / 8)
                if (weight <= 0) continue
                if (delta > 0) brighter += weight else darker += weight
                changed++
                localX += u * weight
                localY += v * weight
            }
            if (changed < 3 || brighter + darker < 18) continue
            minX = minOf(minX, col)
            maxX = maxOf(maxX, col)
            minY = minOf(minY, row)
            pixels += changed
            if (maxX - minX > 15 || row - minY > 15 || pixels > 140) return false
            sumX += localX
            sumY += localY
            positive += brighter
            negative += darker
        }

        // Displacement reveals one side and covers another. A local flash has only one polarity.
        val total = positive + negative
        if (total < 80 || pixels < 6 || minOf(positive, negative) * 6 < total) return false
        val nextX = sumX.toFloat() / total
        val nextY = sumY.toFloat() / total
        if (abs(nextX - x - scene.x) > 6f || abs(nextY - y - scene.y) > 6f) hits = 0
        x = nextX
        y = nextY
        return true
    }

    private fun insideField(image: ShortArray, i: Int): Boolean {
        // Keep the black mask and bright inner rim outside each 5 x 5 change tile.
        for (dy in -6..6 step 6) for (dx in -6..6 step 6) {
            if ((dy != 0 || dx != 0) && image[i + dy * width + dx] < 18) return false
        }
        return true
    }

    private fun interpolated(i: Int, fx: Int, fy: Int): Int {
        val upper = previous[i] * (256 - fx) + previous[i + 1] * fx
        val lower = previous[i + width] * (256 - fx) + previous[i + width + 1] * fx
        return (upper * (256 - fy) + lower * fy + 32768) shr 16
    }
}
