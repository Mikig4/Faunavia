package it.faunavia.app

import android.content.ContentResolver
import android.graphics.BitmapRegionDecoder
import android.graphics.Rect
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import kotlin.math.roundToInt

internal data class FramePoint(val x: Float, val y: Float) {
    fun rotated(degrees: Int) = when ((degrees + 360) % 360) {
        90 -> FramePoint(1f - y, x)
        180 -> FramePoint(1f - x, 1f - y)
        270 -> FramePoint(y, 1f - x)
        else -> this
    }

    /** Preview and still share the central field, potentially with different aspect crops. */
    fun toStill(previewAspect: Float, stillAspect: Float) = FramePoint(
        .5f + (x - .5f) * minOf(1f, previewAspect / stillAspect),
        .5f + (y - .5f) * minOf(1f, stillAspect / previewAspect))
}

internal data class ScopeFrame(val uri: Uri, val sharpness: Double?, val capturedAt: Long)
internal enum class PhotoMode(val count: Int, val label: String) {
    SINGLE(1, "Scatto ×1"), BURST(3, "Raffica ×3"), FUSION(5, "Fusione ×5");

    fun next() = entries[(ordinal + 1) % entries.size]
}

internal data class ScopeSeries(
    val frames: List<ScopeFrame>, val requested: Int, val subject: Boolean, val merged: ScopeFrame? = null,
) {
    val ranked = frames.size > 1 && frames.all { it.sharpness != null }
    val review get() = listOfNotNull(merged) + frames
    val recommended = frames.indices.maxByOrNull { frames[it].sharpness ?: -1.0 } ?: 0
}

@Suppress("DEPRECATION")
internal fun localSharpness(resolver: ContentResolver, uri: Uri, sensorPoint: FramePoint, orientation: Int): Double? {
    val exifRotation = resolver.openInputStream(uri)?.use { ExifInterface(it).rotationDegrees } ?: return null
    // A HAL can rotate the pixels, write an EXIF orientation, or combine the two.
    val point = sensorPoint.rotated(orientation - exifRotation)
    return resolver.openInputStream(uri)?.use { input ->
        val decoder = BitmapRegionDecoder.newInstance(input, false) ?: return@use null
        try {
            val side = (minOf(decoder.width, decoder.height) / 18).coerceIn(8, 192)
                .coerceAtMost(minOf(decoder.width, decoder.height))
            if (side < 3) return@use null
            val left = (point.x * decoder.width - side / 2f).roundToInt().coerceIn(0, decoder.width - side)
            val top = (point.y * decoder.height - side / 2f).roundToInt().coerceIn(0, decoder.height - side)
            val bitmap = decoder.decodeRegion(Rect(left, top, left + side, top + side), null) ?: return@use null
            try {
                val pixels = IntArray(side * side)
                bitmap.getPixels(pixels, 0, side, 0, 0, side, side)
                for (i in pixels.indices) {
                    val p = pixels[i]
                    pixels[i] = (77 * (p shr 16 and 255) + 150 * (p shr 8 and 255) + 29 * (p and 255)) shr 8
                }
                var energy = 0.0
                for (y in 1 until side - 1) for (x in 1 until side - 1) {
                    val i = y * side + x
                    val laplace = pixels[i] * 4 - pixels[i - 1] - pixels[i + 1] - pixels[i - side] - pixels[i + side]
                    energy += laplace * laplace
                }
                energy / ((side - 2) * (side - 2))
            } finally { bitmap.recycle() }
        } finally { decoder.recycle() }
    }
}
