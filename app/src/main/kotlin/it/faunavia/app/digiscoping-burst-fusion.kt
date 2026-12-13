package it.faunavia.app

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.ColorSpace
import android.graphics.Matrix
import android.graphics.Paint
import android.net.Uri
import androidx.core.graphics.createBitmap
import androidx.exifinterface.media.ExifInterface
import java.io.OutputStream
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.roundToInt

/**
 * Worker only. Keep the chosen shot's field of view, including areas without overlap.
 * The caller owns the pending output and discards it on false. Sources are read-only.
 */
internal fun fuseBurst(resolver: ContentResolver, frames: List<ScopeFrame>, referenceIndex: Int, output: OutputStream): Boolean {
    val reference = frames.getOrNull(referenceIndex) ?: return false
    if (frames.size !in 3..5) return false
    return try {
        val geometry = resolver.jpegGeometry(reference.uri) ?: return false
        if (!geometry.fitsMemory()) return false
        val scale = geometry.sampleSize()
        val guide = resolver.guide(reference.uri, scale) ?: return false
        val tracker = BinocularTracker(guide.width, guide.height)
        val candidates = frames.asSequence().map { it.uri }.distinct().filter { it != reference.uri }.mapNotNull { uri ->
            if (resolver.jpegGeometry(uri) != geometry) return@mapNotNull null
            val other = resolver.guide(uri, scale) ?: return@mapNotNull null
            if (other.width != guide.width || other.height != guide.height) return@mapNotNull null
            val shift = tracker.motion(guide.luma, other.luma) ?: return@mapNotNull null
            uri to ImageShift(shift.x * scale, shift.y * scale)
        }.toList()
        if (candidates.size < 2) return false

        val result = resolver.decodeJpeg(reference.uri) ?: return false
        try {
            val patches = if (scale == 1) emptyList() else registrationPatches(result)
            val strip = createBitmap(result.width, STRIP_ROWS)
            var source: Bitmap? = null
            try {
                val blend = BurstBlend(result, strip)
                var registered = 1
                var useful = 0
                for ((uri, estimate) in candidates) {
                    if (Thread.currentThread().isInterrupted) return false
                    val next = resolver.decodeJpeg(uri, reuse = source) ?: continue
                    if (next !== source) source?.recycle()
                    source = next
                    if (next.width != result.width || next.height != result.height) continue
                    val shift = if (scale == 1) estimate else refineShift(patches, next, estimate) ?: continue
                    registered++
                    if (blend.merge(next, shift, registered)) useful++
                }
                if (useful < 2) return false
            } finally {
                source?.recycle()
                strip.recycle()
            }
            geometry.write(result, output)
        } finally { result.recycle() }
    } catch (_: Exception) {
        false
    } catch (_: OutOfMemoryError) {
        // The camera and gallery may have allocated more buffers after the initial check.
        false
    }
}

private const val STRIP_ROWS = 64

private data class JpegGeometry(val width: Int, val height: Int, val flipped: Boolean, val rotation: Int) {
    fun fitsMemory(): Boolean {
        if (minOf(width, height) < 96 || maxOf(width, height) > 12000) return false
        // At most two full ARGB buffers, including during orientation. Pixel storage is
        // native on API 26+, use the app heap class as a conservative additional ceiling.
        val runtime = Runtime.getRuntime()
        val remaining = runtime.maxMemory() - runtime.totalMemory() + runtime.freeMemory()
        val pixels = width.toLong() * height
        return pixels <= 52_000_000L && pixels * 8 + width * STRIP_ROWS * 16 + 32L * 1024 * 1024 < remaining
    }

    fun sampleSize(): Int {
        var scale = 1
        while (maxOf(width, height) / scale > 512 && minOf(width, height) / scale >= 192) scale *= 2
        return scale
    }

    fun write(bitmap: Bitmap, output: OutputStream): Boolean {
        // ExifInterface reports horizontal mirroring before clockwise rotation.
        val transform = Matrix().apply {
            if (flipped) setScale(-1f, 1f)
            postRotate(rotation.toFloat())
        }
        val upright = if (transform.isIdentity) bitmap else Bitmap.createBitmap(bitmap, 0, 0, width, height, transform, false)
        return try {
            upright.compress(Bitmap.CompressFormat.JPEG, 98, output)
        } finally { if (upright !== bitmap) upright.recycle() }
    }
}

private fun ContentResolver.jpegGeometry(uri: Uri): JpegGeometry? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
    if (bounds.outMimeType != "image/jpeg") return null
    return openInputStream(uri)?.use {
        val exif = ExifInterface(it)
        JpegGeometry(bounds.outWidth, bounds.outHeight, exif.isFlipped, exif.rotationDegrees)
    }
}

private fun ContentResolver.decodeJpeg(uri: Uri, scale: Int = 1, reuse: Bitmap? = null): Bitmap? = openInputStream(uri)?.use {
    BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply {
        inPreferredConfig = Bitmap.Config.ARGB_8888
        inPreferredColorSpace = ColorSpace.get(ColorSpace.Named.SRGB)
        inMutable = true
        inBitmap = reuse
        inSampleSize = scale
    })
}

private data class Guide(val width: Int, val height: Int, val luma: IntArray)

private fun ContentResolver.guide(uri: Uri, scale: Int): Guide? {
    val bitmap = decodeJpeg(uri, scale) ?: return null
    return try {
        Guide(bitmap.width, bitmap.height, bitmap.lumaAt(0, 0, bitmap.width, bitmap.height))
    } finally { bitmap.recycle() }
}

private fun Bitmap.lumaAt(x: Int, y: Int, w: Int, h: Int): IntArray {
    val pixels = IntArray(w * h)
    getPixels(pixels, 0, w, x, y, w, h)
    for (i in pixels.indices) {
        val p = pixels[i]
        pixels[i] = (77 * (p shr 16 and 255) + 150 * (p shr 8 and 255) + 29 * (p and 255)) shr 8
    }
    return pixels
}

private const val PATCH = 96
private data class RegistrationPatch(val x: Int, val y: Int, val luma: IntArray)

// Keep immutable detail from the sharp shot. Never register against the progressively denoised image.
private fun registrationPatches(bitmap: Bitmap) = buildList {
    for (row in 2..6) for (col in 2..6) {
        val x = bitmap.width * col / 8 - PATCH / 2
        val y = bitmap.height * row / 8 - PATCH / 2
        add(RegistrationPatch(x, y, bitmap.lumaAt(x, y, PATCH, PATCH)))
    }
}

private fun refineShift(patches: List<RegistrationPatch>, next: Bitmap, estimate: ImageShift): ImageShift? {
    val tracker = BinocularTracker(PATCH, PATCH)
    val dx = estimate.x.roundToInt()
    val dy = estimate.y.roundToInt()
    val votes = patches.mapNotNull { patch ->
        val x = patch.x + dx
        val y = patch.y + dy
        if (x !in 0..next.width - PATCH || y !in 0..next.height - PATCH) return@mapNotNull null
        tracker.motion(patch.luma, next.lumaAt(x, y, PATCH, PATCH))
    }
    if (votes.size < 3) return null
    fun close(a: ImageShift, b: ImageShift) = hypot(a.x - b.x, a.y - b.y) <= 0.85f
    val consensus = votes.maxBy { a -> votes.count { close(a, it) } }
    val agreed = votes.filter { close(consensus, it) }
    if (agreed.size < 3 || agreed.size * 2 <= votes.size) return null
    val mid = agreed.size / 2
    return ImageShift(dx + agreed.map { it.x }.sorted()[mid], dy + agreed.map { it.y }.sorted()[mid])
}

/** Reproject in small strips with native bilinear filtering. Reject colour changes and their immediate neighbourhood. */
private class BurstBlend(private val result: Bitmap, private val strip: Bitmap) {
    private val width = result.width
    private val canvas = Canvas(strip)
    private val paint = Paint(Paint.FILTER_BITMAP_FLAG)
    private val transform = Matrix()
    private val base = IntArray(width * STRIP_ROWS)
    private val aligned = IntArray(base.size)
    private val errors = IntArray(base.size)

    fun merge(next: Bitmap, shift: ImageShift, count: Int): Boolean {
        // Full running-average weight up to 8 code values, then taper to zero at 24.
        val weights = IntArray(256) { (24 - it).coerceIn(0, 16) * 16 / count }
        var used = 0
        for (top in 0 until result.height step STRIP_ROWS) {
            val rows = minOf(STRIP_ROWS, result.height - top)
            result.getPixels(base, 0, width, 0, top, width, rows)
            strip.eraseColor(0)
            transform.setTranslate(-shift.x, -shift.y - top)
            canvas.drawBitmap(next, transform, paint)
            strip.getPixels(aligned, 0, width, 0, 0, width, rows)
            for (i in 0 until rows * width) {
                val a = base[i]
                val b = aligned[i]
                errors[i] = if (b ushr 24 != 255) 255 else maxOf(
                    abs((a shr 16 and 255) - (b shr 16 and 255)),
                    abs((a shr 8 and 255) - (b shr 8 and 255)),
                    abs((a and 255) - (b and 255)))
            }
            for (y in 0 until rows) for (x in 1 until width - 1) {
                val i = y * width + x
                val horizontal = maxOf(errors[i - 1], errors[i + 1])
                val vertical = maxOf(if (y == 0) 0 else errors[i - width], if (y + 1 == rows) 0 else errors[i + width])
                val weight = weights[maxOf(errors[i], maxOf(horizontal, vertical) / 2)]
                if (weight == 0) continue
                val a = base[i]
                val b = aligned[i]
                val dr = (b shr 16 and 255) - (a shr 16 and 255)
                val dg = (b shr 8 and 255) - (a shr 8 and 255)
                val db = (b and 255) - (a and 255)
                // Each signed delta stays inside its channel because the blend is convex.
                base[i] = a + (((dr * weight + 128) shr 8) shl 16) +
                    (((dg * weight + 128) shr 8) shl 8) + ((db * weight + 128) shr 8)
                if (base[i] != a && (a shr 8 and 255) >= 18) used++
            }
            result.setPixels(base, 0, width, 0, top, width, rows)
        }
        return used > result.width * result.height / 100
    }
}
