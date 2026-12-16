package it.faunavia.app

import android.content.res.AssetManager
import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import java.io.File
import java.nio.ByteOrder
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext

internal data class ClipCalls(val calls: List<MediaSighting>, val notice: String)

/** Read the movie's own sound only. No AudioRecord, microphone permission or audio sidecar. */
internal suspend fun clipCalls(
    assets: AssetManager, file: File, schedule: ClipSchedule, progress: (Int, Int) -> Unit,
): ClipCalls = withContext(callDispatcher) {
    val source = MediaExtractor()
    try {
        source.setDataSource(file.absolutePath)
        val format = source.selectFirstTrack("audio/")
            ?: return@withContext ClipCalls(emptyList(), "Video senza traccia audio.")
        if (schedule.duration < 3000)
            return@withContext ClipCalls(emptyList(), "Servono almeno 3 secondi di audio.")
        val decoder = MediaCodec.createDecoderByType(requireNotNull(format.getString(MediaFormat.KEY_MIME)))
        val detections = mutableListOf<Pair<Long, CallGuess>>()
        var analyzed = 0
        try {
            decoder.configure(format, null, null, 0)
            decoder.start()
            FieldCallClassifier(assets).use { model ->
                val overlap = CallOverlap(model::classify)
                for ((index, start) in schedule.starts.withIndex()) {
                    currentCoroutineContext().ensureActive()
                    progress(index, schedule.starts.size)
                    // Seek to each sparse group directly. Never stitch audio across gaps.
                    if (index > 0) {
                        source.seekTo(start * 1000, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
                        decoder.flush()
                    }
                    val signal = decodeWindow(source, decoder, start * 1000) ?: continue
                    analyzed++
                    val guesses = overlap.analyze(signal, start + 3000, signal.size / 3)
                    for (guess in guesses.filter { it.distinct || it.score >= .32f }.take(3)) detections += start to guess
                }
            }
        } finally { decoder.release() }
        val events = mutableListOf<MediaSighting>()
        for (group in detections.groupBy { speciesKey(it.second.scientific) }.values) {
            var i = 0
            while (i < group.size) {
                val first = group[i].first
                var last = first
                var best = group[i++].second
                while (i < group.size && group[i].first <= last + 3000) {
                    last = group[i].first
                    val next = group[i].second
                    if ((next.distinct && !best.distinct) ||
                        (next.distinct == best.distinct && next.score > best.score)) best = next
                    i++
                }
                // Overlapping windows at the clip tail do not independently confirm a call.
                if (best.distinct || last - first >= 3000)
                    events += MediaSighting(best.name, best.scientific, first, last + 3000, 0, heard = true,
                        background = best.background)
            }
        }
        val notice = when {
            analyzed == 0 -> "Nessuna finestra audio completa."
            analyzed < schedule.starts.size -> "Audio analizzato solo in parte."
            events.isEmpty() -> "Nessun richiamo riconosciuto nei tratti esaminati."
            else -> "Un richiamo può provenire da fuori campo."
        }
        ClipCalls(events, notice)
    } finally { source.release() }
}

/** Decode a single continuous three-second interval into mono. AAC packet boundaries do not
 * coincide with the requested times. Trim by the decoded PCM presentation timestamps.
 */
private suspend fun decodeWindow(source: MediaExtractor, codec: MediaCodec, startUs: Long): ShortArray? {
    val info = MediaCodec.BufferInfo()
    var inputDone = false
    var mono: ShortArray? = null
    var count = 0
    var stalled = 0
    var packets = 0
    while (true) {
        currentCoroutineContext().ensureActive()
        if (++stalled > 160 || ++packets > 4096) throw VideoFailure("Decodifica audio interrotta.")
        if (!inputDone) {
            val slot = codec.dequeueInputBuffer(0)
            if (slot >= 0) {
                val pts = source.sampleTime
                val buffer = requireNotNull(codec.getInputBuffer(slot))
                buffer.clear()
                val bytes = if (pts < 0 || pts > startUs + 3_100_000) -1 else source.readSampleData(buffer, 0)
                if (bytes < 0) {
                    codec.queueInputBuffer(slot, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                    inputDone = true
                } else {
                    codec.queueInputBuffer(slot, 0, bytes, pts, 0)
                    source.advance()
                }
                stalled = 0
            }
        }
        val slot = codec.dequeueOutputBuffer(info, 5_000)
        if (slot < 0) continue
        stalled = 0
        try {
            if (info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0) {
                val format = codec.getOutputFormat(slot)
                val rate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                val channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                require(rate in 8000..48000 && channels in 1..8)
                require(!format.containsKey(MediaFormat.KEY_PCM_ENCODING) ||
                    format.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_16BIT)
                val output = mono ?: ShortArray(rate * 3).also { mono = it }
                require(output.size == rate * 3)
                val decoded = requireNotNull(codec.getOutputBuffer(slot)).order(ByteOrder.nativeOrder()).asShortBuffer()
                val first = Math.round((info.presentationTimeUs - startUs) * rate / 1_000_000.0).toInt()
                if (first - count > rate / 25) return null
                for (i in 0 until decoded.remaining() / channels) {
                    var value = 0
                    repeat(channels) { value += decoded.get().toInt() }
                    val sample = first + i
                    if (sample < 0 || sample < count) continue
                    if (sample >= output.size) break
                    output[sample] = (value / channels).toShort()
                    count = sample + 1
                }
                if (count == output.size) return output
            }
            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return null
        } finally { codec.releaseOutputBuffer(slot, false) }
    }
}
