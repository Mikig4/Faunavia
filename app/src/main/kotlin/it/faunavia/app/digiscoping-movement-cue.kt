package it.faunavia.app

import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.roundToInt

/** Last confirmed local motion, in the coordinates of the current uncorrected frame. */
internal data class MovementHint(val point: FramePoint, val at: Long) {
    fun fresh(now: Long) = now - at in 0..180

    fun alpha(now: Long): Float {
        val age = now - at
        if (age !in 0 until LIFETIME_MS) return 0f
        return ((LIFETIME_MS - age) / 2200f).coerceAtMost(1f)
    }

    companion object { const val LIFETIME_MS = 2500L }
}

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
    private var registered = false
    private var lastRegistration = -1L
    private var rotation = 0
    private var memory: MovementHint? = null
    private var directionX = 0f
    private var directionY = 0f
    private var strong = false
    private var previousStrong = false
    private var axisX = 0f
    private var axisY = 0f
    private var siteX = 0f
    private var siteY = 0f
    private var lastChange = -1L
    private var reversal = -1L
    private var ignoreUntil = -1L
    private var oscillation = 0

    fun reset() {
        last = -1L
        lastShift = null
        hits = 0
        clearMemory()
    }

    private fun clearMemory() {
        memory = null
        lastRegistration = -1L
        lastChange = -1L
        reversal = -1L
        ignoreUntil = -1L
        oscillation = 0
        previousStrong = false
        axisX = 0f
        axisY = 0f
    }

    /** Call instead of update when the view also wants the last place something moved. */
    fun remember(luma: IntArray, width: Int, height: Int, scene: ImageShift?, at: Long, degrees: Int): MovementHint? {
        if (degrees != rotation) {
            reset()
            rotation = degrees
        }
        val live = update(luma, width, height, scene, at)
        if (!registered || scene == null) {
            // A skipped tracking sample can lose its displacement. Bridge only a short,
            // near-identical view, without extending the timestamp or adding motion evidence.
            if (scene == null && lastRegistration >= 0 && at - lastRegistration in 1..120 &&
                (memory?.alpha(at) ?: 0f) > 0f && sameView()) return memory
            clearMemory()
            return null
        }
        lastRegistration = at
        if (lastChange >= 0) {
            siteX += scene.x
            siteY += scene.y
        }
        if (hits > 0 && acceptChange(at, live != null)) {
            memory = MovementHint(live ?: FramePoint(x / width, y / height), at)
            return memory
        }
        val prior = memory ?: return null
        val px = prior.point.x * width + scene.x
        val py = prior.point.y * height + scene.y
        if (prior.alpha(at) <= 0f || px < 7 || py < 7 || px > width - 8 || py > height - 8 ||
            !insideField(current, py.roundToInt() * width + px.roundToInt())) {
            memory = null
        } else if (scene.x != 0f || scene.y != 0f) {
            memory = prior.copy(point = FramePoint(px / width, py / height))
        }
        return memory
    }

    private fun sameView(): Boolean {
        var changes = 0
        for (row in 6 until height - 6 step 6) for (col in 6 until width - 6 step 6) {
            val i = row * width + col
            if (abs(current[i] - previous[i]) > 12 && ++changes > 4) return false
        }
        return true
    }

    private fun acceptChange(at: Long, sustained: Boolean): Boolean {
        // Signed centroids form a local axis. A single head turn is fine. Repeated reversals
        // in one registered patch suggest a swaying twig or another unstable background.
        val local = lastChange >= 0 && at - lastChange <= 1100 && abs(x - siteX) <= 8 && abs(y - siteY) <= 8
        val alignment = if (local) axisX * directionX + axisY * directionY else 0f
        if (!local) {
            ignoreUntil = -1L
            reversal = -1L
            oscillation = 0
        } else if (alignment < -.65f) {
            // Persistent back-and-forth motion gets a longer cooldown than an isolated turn.
            oscillation = if (reversal >= 0 && at - reversal <= 1100) minOf(4, oscillation + 1) else 0
            if (oscillation > 0) ignoreUntil = at + 1100L + 400L * (oscillation - 1)
            reversal = at
        }
        // Two strong displacements in the same direction can be briefer than a three-frame track.
        val brief = hits == 2 && at - since >= 20 && previousStrong && strong && alignment > .65f
        lastChange = at
        siteX = x
        siteY = y
        previousStrong = strong
        axisX = directionX
        axisY = directionY
        if (at < ignoreUntil) {
            val p = memory?.point
            if (p != null && abs(p.x * width - x) <= 10 && abs(p.y * height - y) <= 10) memory = null
            return false
        }
        return sustained || brief
    }

    /** Scene is the previous-to-current displacement in grid pixels. Pass null across skipped frames. */
    fun update(luma: IntArray, width: Int, height: Int, scene: ImageShift?, at: Long): FramePoint? {
        registered = false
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
        var positiveX = 0
        var positiveY = 0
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
            var brighterX = 0
            var brighterY = 0
            for (v in row - 2..row + 2) for (u in col - 2..col + 2) {
                val i = v * width + u
                val delta = current[i] - interpolated(i + offset, fx, fy) - bias
                if (abs(delta) <= threshold) continue
                // Allow a quarter pixel of registration error along high-contrast boundaries.
                val gradient = maxOf(abs(current[i + 1] - current[i - 1]), abs(current[i + width] - current[i - width]))
                val weight = minOf(40, abs(delta) - threshold - gradient / 8)
                if (weight <= 0) continue
                if (delta > 0) {
                    brighter += weight
                    brighterX += u * weight
                    brighterY += v * weight
                } else darker += weight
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
            positiveX += brighterX
            positiveY += brighterY
            positive += brighter
            negative += darker
        }

        registered = true
        // Displacement reveals one side and covers another. A local flash has only one polarity.
        val total = positive + negative
        if (total < 80 || pixels < 6 || minOf(positive, negative) * 6 < total) return false
        val vx = positiveX.toFloat() / positive - (sumX - positiveX).toFloat() / negative
        val vy = positiveY.toFloat() / positive - (sumY - positiveY).toFloat() / negative
        val length = hypot(vx, vy)
        directionX = vx / maxOf(1f, length)
        directionY = vy / maxOf(1f, length)
        strong = length >= 1.5f && minOf(positive, negative) >= 70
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
