package it.faunavia.app

import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.roundToInt

/** Coordinates are pixels of the small, uncompensated preview, before display rotation. */
internal data class ImageShift(val x: Float, val y: Float)

internal class BinocularTracker(private val width: Int, private val height: Int) {
    private val radius = 3
    private val search = 6
    private val costs = IntArray((2 * search + 1) * (2 * search + 1))

    fun motion(previous: IntArray, current: IntArray): ImageShift? {
        val votes = ArrayList<ImageShift>(20)
        // Spread features across the central image. Ignore the ocular rim and dark patches.
        for (row in 0 until 4) for (col in 0 until 5) {
            val cx = (width * (0.24 + col * 0.13)).roundToInt()
            val cy = (height * (0.26 + row * 0.16)).roundToInt()
            var best = 30
            var selected = -1
            for (y in cy - 4..cy + 4 step 2) for (x in cx - 4..cx + 4 step 2) {
                if (x !in 10 until width - 10 || y !in 10 until height - 10) continue
                val at = y * width + x
                val score = corner(previous, at)
                if (score > best) { best = score; selected = at }
            }
            if (selected >= 0) match(previous, current, selected)?.let(votes::add)
        }
        if (votes.size < 4) return null
        val center = votes.maxBy { candidate -> votes.count { near(it, candidate) } }
        val agreed = votes.filter { near(it, center) }
        if (agreed.size < 4 || agreed.size * 5 < votes.size * 3) return null
        return ImageShift(agreed.map { it.x }.sorted()[agreed.size / 2], agreed.map { it.y }.sorted()[agreed.size / 2])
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

    private fun match(a: IntArray, b: IntArray, at: Int): ImageShift? {
        val side = 2 * search + 1
        var best = Int.MAX_VALUE
        var index = 0
        for (dy in -search..search) for (dx in -search..search) {
            val target = at + dy * width + dx
            var cost = 0
            for (y in -radius..radius) {
                val start = at + y * width
                val other = target + y * width
                for (x in -radius..radius) cost += abs(a[start + x] - b[other + x])
            }
            val idx = (dy + search) * side + dx + search
            costs[idx] = cost
            if (cost < best) { best = cost; index = idx }
        }
        val x = index % side
        val y = index / side
        if (best > 49 * 24 || x == 0 || y == 0 || x == side - 1 || y == side - 1) return null
        // Repeated patterns have several equally plausible displacements.
        if (costs.indices.any { (abs(it % side - x) > 1 || abs(it / side - y) > 1) && costs[it] <= best * 1.15 + 24 }) return null
        fun fraction(step: Int): Float {
            val left = costs[index - step]
            val right = costs[index + step]
            return ((left - right).toFloat() / (2 * (left + right - 2 * best)).coerceAtLeast(1)).coerceIn(-0.5f, 0.5f)
        }
        return ImageShift(x - search + fraction(1), y - search + fraction(side))
    }
}

internal const val STABILIZED_SCALE = 1.12f

internal class PreviewCorrection {
    var offset = ImageShift(0f, 0f)
        private set

    fun update(shift: ImageShift?, dtMs: Long, width: Int, height: Int): ImageShift {
        val follow = exp(-dtMs.coerceAtLeast(1) / if (shift == null) 65.0 else 240.0).toFloat()
        fun axis(old: Float, movement: Float, size: Int): Float {
            val limit = size * (1f - 1f / STABILIZED_SCALE) / 2f
            return ((old - movement) * follow).coerceIn(-limit, limit)
        }
        offset = ImageShift(axis(offset.x, shift?.x ?: 0f, width), axis(offset.y, shift?.y ?: 0f, height))
        return offset
    }
}

internal enum class ShutterState { READY, WAITING, TIMED_OUT, CAPTURING }

internal class SteadyShutter {
    var state = ShutterState.READY
        private set
    private var armedAt = 0L
    private var stillSince: Long? = null

    fun arm(now: Long) {
        armedAt = now
        stillSince = null
        state = ShutterState.WAITING
    }

    fun tick(now: Long) {
        if (state == ShutterState.WAITING && now - armedAt >= 2000) state = ShutterState.TIMED_OUT
    }

    fun sample(now: Long, shift: ImageShift?, dtMs: Long, exposureMs: Float) {
        tick(now)
        if (state != ShutterState.WAITING || now - dtMs < armedAt) return
        val maxSpeed = (0.32f / exposureMs.coerceAtLeast(1f)).coerceAtMost(0.017f)
        if (shift == null || dtMs !in 1..120 || hypot(shift.x, shift.y) > maxSpeed * dtMs) {
            stillSince = null
            return
        }
        val start = stillSince ?: (now - dtMs)
        stillSince = start
        if (now - start >= 200) state = ShutterState.CAPTURING
    }

    fun reset() { state = ShutterState.READY; stillSince = null }
    fun force() { if (state == ShutterState.TIMED_OUT) state = ShutterState.CAPTURING }
}
