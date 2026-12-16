package it.faunavia.app

import kotlin.math.abs
import kotlin.math.roundToInt

/** Unmodified ARGB, top row first, in the same orientation as the tracking thumbnail. */
internal class AnimalCrop(
    val argb: IntArray, val width: Int, val height: Int, val degrees: Int, val at: Long, val hint: AnimalHint,
)

/** Coordinates refer to the unrotated camera image before stabilisation, as for FramePoint. */
internal data class ScanWindow(val center: FramePoint, val width: Float, val height: Float) {
    companion object {
        val FULL = ScanWindow(frameCenter, 1f, 1f)

        /** Keep context around the animal and use a square field unless clipped by the frame. */
        fun around(center: FramePoint, side: Float, w: Int, h: Int): ScanWindow {
            val size = maxOf(w, h) * side
            return ScanWindow(center, minOf(1f, size / w), minOf(1f, size / h))
        }
    }

    /** Round once, then use exactly the same geometry for the GL viewport and the inverse mapping. */
    fun geometry(w: Int, h: Int): ScanGeometry {
        val scale = minOf(1f, ScanGeometry.SIDE / maxOf(width * w, height * h))
        val fullWidth = (w * scale).roundToInt().coerceAtLeast(1)
        val fullHeight = (h * scale).roundToInt().coerceAtLeast(1)
        val cols = (fullWidth * width).roundToInt().coerceIn(1, minOf(fullWidth, ScanGeometry.SIDE))
        val rows = (fullHeight * height).roundToInt().coerceIn(1, minOf(fullHeight, ScanGeometry.SIDE))
        val left = (fullWidth * center.x - cols / 2f).roundToInt().coerceIn(0, fullWidth - cols)
        val top = (fullHeight * center.y - rows / 2f).roundToInt().coerceIn(0, fullHeight - rows)
        return ScanGeometry(left, top, cols, rows, fullWidth, fullHeight)
    }
}

internal data class ScanGeometry(
    val left: Int, val top: Int, val width: Int, val height: Int, val fullWidth: Int, val fullHeight: Int,
) {
    companion object { const val SIDE = 320 }

    fun restore(local: AnimalHint): AnimalHint {
        val center = FramePoint((left + local.point.x * width) / fullWidth, (top + local.point.y * height) / fullHeight)
        return AnimalHint(center, local.width * width / fullWidth, local.height * height / fullHeight, local.bird)
    }
}

/** At most one outstanding request. Identity also rejects a texture delivered after a pan or lens change. */
internal class ScanRequest(
    val window: ScanWindow, val at: Long, val due: Long, val motion: Boolean = false,
    val confirmation: Boolean = false, val target: FramePoint? = null,
)

internal class ScanTile(val request: ScanRequest, val geometry: ScanGeometry, private val rgba: IntArray) {
    // Defer conversion to the background model worker. GL only copies rows from its existing readback.
    fun argb(): IntArray = IntArray(rgba.size) { i ->
        val c = rgba[i]
        (c and 0xff00) or ((c and 255) shl 16) or (c ushr 16 and 255) or -0x1000000
    }
}

/** A recent movement may jump the queue once, without starving the rest of the scene. */
internal class ScanPath {
    private var step = 2 // Start with the whole field, then move through the overlapping regions.
    private var priority: FramePoint? = null
    private var closer = false
    private var scaleStep = 0
    private var detailIndex = 0
    var served = false
        private set

    fun reset() {
        step = 2
        priority = null
        closer = false
        scaleStep = 0
        detailIndex = 0
        served = false
    }

    fun next(width: Int, height: Int, cue: FramePoint?, progressive: Boolean = false): ScanWindow {
        val old = priority
        if (cue != null && !served && (old == null || abs(old.x - cue.x) > .10f || abs(old.y - cue.y) > .10f)) {
            priority = cue
            served = true
            closer = progressive
            return ScanWindow.around(cue, .22f, width, height)
        }
        // A single, tighter revisit only while the cue is still registered. Interleave a grid turn.
        if (progressive && cue != null && !served && closer) {
            closer = false
            served = true
            return ScanWindow.around(cue, .12f, width, height)
        }
        served = false
        if (cue == null) { priority = null; closer = false }
        // Two detail turns per nine ordinary turns keep the augmented cycle odd too.
        // The wide sweep keeps its own cursor, independent of movement and the 5 by 4 grid.
        if (progressive) scaleStep = (scaleStep + 1) % 11
        if (progressive && (scaleStep == 4 || scaleStep == 9)) {
            val index = detailIndex
            detailIndex = (detailIndex + 7) % 20
            val long = .11f + (index % 5) * .195f
            val short = .14f + (index / 5) * .24f
            return if (width >= height) ScanWindow(FramePoint(long, short), .24f, .32f)
                else ScanWindow(FramePoint(short, long), .32f, .24f)
        }
        // An odd cycle lets every tile alternate plain and boosted images after repeated misses.
        // Refresh the wide field after two tiles instead of spending the whole cycle looking away.
        val visit = step
        step = (step + 1) % 9
        if (visit % 3 == 2) {
            if (!progressive) priority = null
            return ScanWindow.FULL
        }
        val index = visit - visit / 3
        val column = when (index % 3) {
            0 -> .50f
            1 -> .22f
            else -> .78f
        }
        val row = if (index < 3) .30f else .70f
        // Three tiles along the long axis and two along the short axis, with overlap across seams.
        return if (width >= height) ScanWindow(FramePoint(column, row), .44f, .60f)
            else ScanWindow(FramePoint(row, column), .60f, .44f)
    }
}

/** Match the actual point even when the viewport was clamped against an edge. */
internal fun AnimalHint.covers(target: FramePoint): Boolean =
    abs(target.x - point.x) <= width * .55f + .008f && abs(target.y - point.y) <= height * .55f + .008f

internal fun animalCrop(
    argb: IntArray, width: Int, height: Int, degrees: Int, at: Long, local: AnimalHint, global: AnimalHint,
): AnimalCrop? {
    val cx = local.point.x * width
    val cy = local.point.y * height
    val rx = local.width * width * .65f
    val ry = local.height * height * .65f
    val left = (cx - rx).toInt().coerceAtLeast(0)
    val top = (cy - ry).toInt().coerceAtLeast(0)
    val cols = (cx + rx + 1).toInt().coerceAtMost(width) - left
    val rows = (cy + ry + 1).toInt().coerceAtMost(height) - top
    if (cols < 2 || rows < 2) return null
    val result = IntArray(cols * rows)
    for (row in 0 until rows) {
        val start = (top + row) * width + left
        argb.copyInto(result, row * cols, start, start + cols)
    }
    return AnimalCrop(result, cols, rows, degrees, at, global)
}
