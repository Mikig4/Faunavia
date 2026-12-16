package it.faunavia.app

/**
 * NanoDet has no insect, amphibian, reptile or fish classes. When it sees no box, reuse
 * the natural colours already sampled for a wide check or a priority region. Sampling a
 * square limits geometric distortion. This crop is never a detected box or an AF target.
 */
internal fun inspectionCrop(
    pixels: IntArray, w: Int, h: Int, degrees: Int, at: Long, tile: ScanTile?,
): AnimalCrop? {
    val selected = tile?.request?.target != null
    val priority = selected || tile?.request?.motion == true
    if (!priority && tile != null && tile.request.window != ScanWindow.FULL) return null
    val side = minOf(w, h)
    if (side < 32 || w.toLong() * h > pixels.size) return null
    val left = (w - side) / 2
    val top = (h - side) / 2
    val local = AnimalHint(frameCenter, side.toFloat() / w, side.toFloat() / h, false)
    val source = when {
        selected -> RegionSource.SELECTED
        priority -> RegionSource.MOVEMENT
        else -> RegionSource.CENTRE
    }
    val hint = (tile?.geometry?.restore(local) ?: local).copy(source = source)
    val square = if (w == h) pixels else IntArray(side * side).also { cropped ->
        for (row in 0 until side) {
            val start = (top + row) * w + left
            pixels.copyInto(cropped, row * side, start, start + side)
        }
    }
    return AnimalCrop(square, side, side, degrees, at, hint)
}
