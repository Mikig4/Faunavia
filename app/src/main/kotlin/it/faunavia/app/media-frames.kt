package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.os.Build
import androidx.core.graphics.scale
import it.faunavia.domain.MemoryVideo
import java.io.File
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive

/** One bounded sample group per three seconds. Spread groups over the entire clip if it is long. */
internal class ClipSchedule(val duration: Long) {
    private val groups = (duration + 2999) / 3000
    val sparse = groups > 40
    val starts = if (sparse) List(40) { it * (duration - 3000) / 39 }
        else List(groups.toInt()) { minOf(it * 3000L, (duration - 3000L).coerceAtLeast(0)) }.distinct()
    val targets = starts.flatMap { start ->
        List(4) { start + (2 * it + 1) * minOf(duration, 3000L) / 8 }
    }.distinct().sorted()
}

internal fun MediaExtractor.selectFirstTrack(prefix: String): MediaFormat? {
    for (index in 0 until trackCount) {
        val format = getTrackFormat(index)
        if (format.getString(MediaFormat.KEY_MIME)?.startsWith(prefix) == true) {
            selectTrack(index)
            return format
        }
    }
    return null
}

/** Use distinct presentation timestamps. A low frame rate must never multiply a single observation. */
internal suspend fun sampleTimes(file: File, schedule: ClipSchedule): List<Long> {
    val reader = MediaExtractor()
    try {
        reader.setDataSource(file.absolutePath)
        requireNotNull(reader.selectFirstTrack("video/"))
        val targets = schedule.targets
        val nearest = LongArray(targets.size) { -1 }
        var packets = 0
        while (true) {
            if (++packets % 512 == 0) currentCoroutineContext().ensureActive()
            if (packets > 2_000_000) throw VideoFailure("Video troppo lungo. Seleziona un tratto più breve.")
            val pts = reader.sampleTime
            if (pts < 0) break
            val ms = (pts + 500L) / 1000L
            val found = targets.binarySearch(ms)
            val index = if (found >= 0) found else -found - 1
            for (slot in maxOf(0, index - 1)..minOf(targets.lastIndex, index)) {
                if (nearest[slot] < 0 || kotlin.math.abs(ms - targets[slot]) < kotlin.math.abs(nearest[slot] - targets[slot]))
                    nearest[slot] = ms
            }
            if (!reader.advance()) break
        }
        return nearest.filter { it in 0 until schedule.duration }.distinct().sorted()
    } finally { reader.release() }
}

internal fun MediaMetadataRetriever.frameAt(video: MemoryVideo, timeMs: Long, edge: Int): Bitmap? {
    val option = MediaMetadataRetriever.OPTION_CLOSEST
    val timeUs = timeMs * 1000L
    if (Build.VERSION.SDK_INT >= 27) {
        val bound = minOf(edge, maxOf(video.width, video.height))
        return getScaledFrameAtTime(timeUs, option, bound, bound)
    }
    if (video.width.toLong() * video.height > 12_000_000L)
        throw VideoFailure("Il video è troppo grande per questo dispositivo.")
    val frame = getFrameAtTime(timeUs, option) ?: return null
    val ratio = edge.toFloat() / maxOf(frame.width, frame.height)
    if (ratio >= 1f) return frame
    return try {
        frame.scale(maxOf(1, (frame.width * ratio).toInt()), maxOf(1, (frame.height * ratio).toInt()))
    } finally { frame.recycle() }
}

internal fun File.readFrame(video: MemoryVideo, timeMs: Long, edge: Int): Bitmap {
    require(timeMs in 0 until video.durationMs)
    val reader = MediaMetadataRetriever()
    try {
        reader.setDataSource(absolutePath)
        return reader.frameAt(video, timeMs, edge) ?: throw VideoFailure("Fotogramma non leggibile.")
    } finally { reader.release() }
}

internal fun readPhotoForAnalysis(file: File, edge: Int = 1920): Bitmap {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, bounds)
    if (bounds.outWidth < 1 || bounds.outHeight < 1 ||
        bounds.outWidth.toLong() * bounds.outHeight > PrivatePhotoStore.MAX_PIXELS) throw PhotoFailure("Foto non leggibile.")
    var sample = 1
    while (maxOf(bounds.outHeight, bounds.outWidth) / sample > edge) sample *= 2
    return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample })
        ?: throw PhotoFailure("Foto non leggibile.")
}

private fun AnimalHint.inFrame(left: Int, top: Int, width: Int, height: Int, w: Int, h: Int) =
    copy(point = FramePoint((left + point.x * width) / w, (top + point.y * height) / h),
        width = this.width * width / w, height = this.height * height / h)

/** First localize in a wide view, then look for small subjects in overlapping regions.
 * The classifier always receives the original pixels, never the detector's contrast boost.
 */
internal class FrameRecognition(
    private val detector: AnimalDetector, private val species: VisualClassifier,
) {
    private val path = ScanPath()
    private var lastAt = -1L
    private var recent = emptyList<AnimalHint>()

    suspend fun read(bitmap: Bitmap, at: Long, photo: Boolean): List<MediaReading> {
        val w = bitmap.width
        val h = bitmap.height
        val pixels = IntArray(w * h)
        bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
        val regions = detector.regions(pixels, w, h, 0, true).toMutableList()
        val limit = if (photo) 6 else 3
        fun covered(box: AnimalHint) = regions.any {
            box.overlap(it) >= .25f || it.covers(box.point) || box.covers(it.point)
        }
        suspend fun inspectTile(window: ScanWindow) {
            currentCoroutineContext().ensureActive()
            val width = (window.width * w).toInt().coerceIn(1, w)
            val height = (window.height * h).toInt().coerceIn(1, h)
            val left = (window.center.x * w - width / 2).toInt().coerceIn(0, w - width)
            val top = (window.center.y * h - height / 2).toInt().coerceIn(0, h - height)
            val tile = IntArray(width * height)
            bitmap.getPixels(tile, 0, width, left, top, width, height)
            for (box in detector.regions(tile, width, height, 0, true)) {
                val global = box.inFrame(left, top, width, height, w, h)
                if (!covered(global)) regions.add(global)
            }
        }
        // A small animal seen only in a tile needs another chance on the next distinct frame.
        // Rerun detection on fresh pixels. Never propagate the previous box as a new vote.
        if (!photo && lastAt >= 0 && at - lastAt in 1..1600) for (box in recent) {
            if (regions.size >= limit) break
            if (covered(box)) continue
            val side = maxOf(box.width * w, box.height * h) / maxOf(w, h)
            inspectTile(ScanWindow.around(box.point, (side * 3f).coerceIn(.24f, .8f), w, h))
        }
        repeat(if (photo) 6 else 1) {
            if (regions.size < limit) {
                var window = path.next(w, h, null, progressive = !photo)
                if (window == ScanWindow.FULL) window = path.next(w, h, null, progressive = !photo)
                inspectTile(window)
            }
        }
        if (!photo) {
            recent = regions.take(limit)
            lastAt = at
        }
        val readings = mutableListOf<MediaReading>()
        suspend fun inspect(crop: AnimalCrop) {
            currentCoroutineContext().ensureActive()
            val (quality, signature) = subjectDetail(crop) ?: return
            val guesses = species.classify(crop)
            val first = guesses.firstOrNull() ?: return
            if (first.score < .20f) return
            if (crop.hint.source == RegionSource.DETECTOR && !crop.hint.bird && first.taxon == "Aves") return
            val margin = first.score - (guesses.getOrNull(1)?.score ?: 0f)
            val alternative = guesses.getOrNull(1)?.takeIf { cervidPair(crop.hint, first, it) }
            readings.add(MediaReading(at, crop.hint, first, margin, quality, signature, alternative))
        }
        for (box in regions.take(limit)) {
            animalCrop(pixels, w, h, 0, at, box, box)?.let { inspect(it) }
        }
        if (regions.isEmpty()) inspectionCrop(pixels, w, h, 0, at, null)?.let { inspect(it) }
        return readings
    }
}
