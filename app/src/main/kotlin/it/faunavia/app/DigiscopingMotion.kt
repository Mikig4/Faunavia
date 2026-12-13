package it.faunavia.app

import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.roundToInt

/** Coordinates are pixels of the small, uncompensated preview, before display rotation. */
internal data class ImageShift(val x: Float, val y: Float)

internal class BinocularTracker(private val width: Int, private val height: Int) {
    private val radius = 3
    private val search = 3
    private val costs = IntArray((2 * search + 1) * (2 * search + 1))
    private val anchors = IntArray(20)
    private val wideRadius = 20
    private val wideSide = 2 * wideRadius + 1
    private val wideCosts = IntArray(wideSide * wideSide)

    fun motion(previous: IntArray, current: IntArray): ImageShift? {
        // The bright field can be much smaller than the sensor and off-centre behind an eyepiece.
        var left = width
        var right = -1
        var top = height
        var bottom = -1
        for (y in 0 until height step 3) for (x in 0 until width step 3) {
            if (previous[y * width + x] >= 18) {
                left = minOf(left, x); right = maxOf(right, x)
                top = minOf(top, y); bottom = maxOf(bottom, y)
            }
        }
        if (right - left < 16 || bottom - top < 16) return null
        var count = 0
        for (row in 0 until 4) for (col in 0 until 5) {
            val cx = left + ((right - left) * (0.24 + col * 0.13)).roundToInt()
            val cy = top + ((bottom - top) * (0.26 + row * 0.16)).roundToInt()
            var best = 30
            var selected = -1
            for (y in cy - 4..cy + 4 step 2) for (x in cx - 4..cx + 4 step 2) {
                if (x !in 10 until width - 10 || y !in 10 until height - 10) continue
                val at = y * width + x
                val score = corner(previous, at)
                if (score > best && (0 until count).none { abs(x - anchors[it] % width) < 6 && abs(y - anchors[it] / width) < 6 }) {
                    best = score; selected = at
                }
            }
            if (selected >= 0) anchors[count++] = selected
        }
        if (count < 4) return null
        // Check the wider field even for near-zero motion: periodic details can otherwise
        // look stationary when they move by a whole period.
        val hint = wideShift(previous, current, count) ?: return null
        val votes = ArrayList<ImageShift>(count)
        for (i in 0 until count) match(previous, current, anchors[i], hint.x.toInt(), hint.y.toInt())?.let(votes::add)
        if (votes.size < 4) return null
        val center = votes.maxBy { candidate -> votes.count { near(it, candidate) } }
        val agreed = votes.filter { near(it, center) }
        if (agreed.size < 4 || agreed.size * 3 < count || agreed.size * 5 < votes.size * 3) return null
        return ImageShift(agreed.map { it.x }.sorted()[agreed.size / 2], agreed.map { it.y }.sorted()[agreed.size / 2])
    }

    private fun wideShift(previous: IntArray, current: IntArray, count: Int): ImageShift? {
        // Out-of-frame and occluded patches incur the same bounded cost.
        val cap = 5 * 45
        wideCosts.fill(count * cap)
        for (i in 0 until count) {
            val a = anchors[i]
            val x = a % width
            val y = a / width
            val firstX = maxOf(-wideRadius, 2 - x)
            val lastX = minOf(wideRadius, width - 3 - x)
            for (dy in maxOf(-wideRadius, 2 - y)..minOf(wideRadius, height - 3 - y)) {
                var b = a + dy * width + firstX
                var index = (dy + wideRadius) * wideSide + wideRadius + firstX
                for (dx in firstX..lastX) {
                    val patch = abs(previous[a] - current[b]) +
                        abs(previous[a - 2] - current[b - 2]) + abs(previous[a + 2] - current[b + 2]) +
                        abs(previous[a - 2 * width] - current[b - 2 * width]) + abs(previous[a + 2 * width] - current[b + 2 * width])
                    wideCosts[index++] -= cap - minOf(patch, cap)
                    b++
                }
            }
        }
        val index = wideCosts.indices.minBy { wideCosts[it] }
        val best = wideCosts[index]
        val bestX = index % wideSide - wideRadius
        val bestY = index / wideSide - wideRadius
        if (wideCosts.indices.any {
            (abs(it % wideSide - wideRadius - bestX) > 1 || abs(it / wideSide - wideRadius - bestY) > 1) &&
                wideCosts[it] <= best * 1.08 + count * 2
        }) return null
        return ImageShift(bestX.toFloat(), bestY.toFloat())
    }

    private fun near(a: ImageShift, b: ImageShift) = hypot(a.x - b.x, a.y - b.y) <= 1.25f

    private fun corner(pixels: IntArray, at: Int): Int {
        // The bright inner edge of the eyepiece can look like several good corners.
        // Keep a dark-free guard band outside the patch used for matching.
        for (dy in -8..8 step 8) for (dx in -8..8 step 8) {
            if (pixels[at + dy * width + dx] < 18) return 0
        }
        var xx = 0
        var yy = 0
        var xy = 0
        for (dy in -3..3 step 2) for (dx in -3..3 step 2) {
            val i = at + dy * width + dx
            if (pixels[i] < 18) return 0
            val gx = pixels[i + 1] - pixels[i - 1]
            val gy = pixels[i + width] - pixels[i - width]
            xx += gx * gx
            yy += gy * gy
            xy += gx * gy
        }
        return ((xx.toLong() * yy - xy.toLong() * xy) / (xx + yy + 1)).toInt()
    }

    private fun match(a: IntArray, b: IntArray, at: Int, hintX: Int, hintY: Int): ImageShift? {
        val side = 2 * search + 1
        val cx = at % width + hintX
        val cy = at / width + hintY
        var best = Int.MAX_VALUE
        var index = 0
        for (dy in -search..search) for (dx in -search..search) {
            val idx = (dy + search) * side + dx + search
            if (cx + dx !in radius until width - radius || cy + dy !in radius until height - radius) {
                costs[idx] = Int.MAX_VALUE
                continue
            }
            val target = (cy + dy) * width + cx + dx
            var cost = 0
            for (y in -radius..radius) {
                val start = at + y * width
                val other = target + y * width
                for (x in -radius..radius) cost += abs(a[start + x] - b[other + x])
            }
            costs[idx] = cost
            if (cost < best) { best = cost; index = idx }
        }
        val x = index % side
        val y = index / side
        if (best > 49 * 24 || x == 0 || y == 0 || x == side - 1 || y == side - 1) return null
        // Repeated patterns have several equally plausible displacements.
        if ((0 until side * side).any { (abs(it % side - x) > 1 || abs(it / side - y) > 1) && costs[it] <= best * 1.15 + 24 }) return null
        fun fraction(step: Int): Float {
            val left = costs[index - step]
            val right = costs[index + step]
            if (left == Int.MAX_VALUE || right == Int.MAX_VALUE) return 0f
            return ((left - right).toFloat() / (2 * (left + right - 2 * best)).coerceAtLeast(1)).coerceIn(-0.5f, 0.5f)
        }
        return ImageShift(hintX + x - search + fraction(1), hintY + y - search + fraction(side))
    }
}

internal const val STABILIZED_SCALE = 1.12f

internal class PreviewCorrection(lensRatio: Double? = null) {
    val scale = if ((lensRatio ?: 1.0) >= 1.5) 1.25f else STABILIZED_SCALE
    val margin = (1f - 1f / scale) / 2f
    // Fractions of the untransformed frame so changing analysis resolution preserves framing.
    var offset = ImageShift(0f, 0f)
        private set
    private var lastFreeShift: ImageShift? = null

    fun free(shift: ImageShift?, dtMs: Long, width: Int, height: Int, turning: Boolean): ImageShift {
        val last = lastFreeShift
        lastFreeShift = shift
        val directed = shift != null && last != null && shift.x * last.x + shift.y * last.y >
            0.8f * hypot(shift.x, shift.y) * hypot(last.x, last.y)
        val pan = turning || shift == null || hypot(shift.x, shift.y) > 0.065f * dtMs || directed
        val decay = exp(-dtMs.coerceAtLeast(1) / if (pan) 38.0 else 75.0).toFloat()
        fun axis(old: Float, delta: Float, size: Int): Float {
            val nudge = if (pan) 0f else (delta / size).coerceIn(-0.006f, 0.006f)
            return ((old - nudge) * decay).coerceIn(-margin, margin)
        }
        offset = ImageShift(axis(offset.x, shift?.x ?: 0f, width), axis(offset.y, shift?.y ?: 0f, height))
        return offset
    }

    fun hold(desired: ImageShift): ImageShift {
        lastFreeShift = null
        offset = ImageShift(desired.x.coerceIn(-margin, margin), desired.y.coerceIn(-margin, margin))
        return offset
    }
}

internal enum class ShutterState { READY, WAITING, TIMED_OUT, CAPTURING }

internal class SteadyShutter(private val optic: ScopeOptic = ScopeOptic.BINOCULARS) {
    var state = ShutterState.READY
        private set
    private var armedAt = 0L
    private var stillSince: Long? = null
    var timeoutMs = 2000L
        private set

    private var strict = false

    fun arm(now: Long, subject: Boolean = false, sharpEye: Boolean = false) {
        armedAt = now
        strict = sharpEye
        timeoutMs = if (sharpEye) SecondShot.WINDOW_MS else if (subject) 4000L else 2000L
        stillSince = null
        state = ShutterState.WAITING
    }

    fun immediate() {
        strict = false
        stillSince = null
        state = ShutterState.CAPTURING
    }

    fun tick(now: Long) {
        if (state == ShutterState.WAITING && now - armedAt >= timeoutMs) state = ShutterState.TIMED_OUT
    }

    fun sample(
        now: Long, shift: ImageShift?, dtMs: Long, exposureMs: Float,
        readiness: ScopeReadiness = ScopeReadiness.READY, trackedExposureMs: Float? = null,
        eyeReady: Boolean = false,
    ) {
        tick(now)
        if (state != ShutterState.WAITING || now - dtMs < armedAt) return
        if ((strict && !eyeReady) || readiness != ScopeReadiness.READY) { stillSince = null; return }
        val conservative = (0.32f / exposureMs.coerceAtLeast(1f)).coerceAtMost(0.017f)
        // Only a confirmed detail and a short, supported still exposure can relax the speed gate.
        val maxSpeed = if (strict || trackedExposureMs == null) conservative
            else maxOf(conservative, (.06f / trackedExposureMs.coerceAtLeast(.5f)).coerceAtMost(.065f))
        if (shift == null || dtMs !in 1..120 || hypot(shift.x, shift.y) > maxSpeed * dtMs) {
            stillSince = null
            return
        }
        val start = stillSince ?: (now - dtMs)
        stillSince = start
        if (now - start >= optic.settleMs) state = ShutterState.CAPTURING
    }

    fun reset() { state = ShutterState.READY; stillSince = null }
    fun force() { if (!strict && state == ShutterState.TIMED_OUT) state = ShutterState.CAPTURING }
}
