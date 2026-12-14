package it.faunavia.app

import android.content.Context
import android.media.MediaCodec
import android.media.MediaRecorder
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.StatFs
import android.os.SystemClock
import android.util.Size
import android.view.Surface
import it.faunavia.domain.GeoPoint
import it.faunavia.domain.MAX_MEMORY_VIDEO_BYTES
import java.io.File
import java.util.concurrent.Executors

/** Only the camera handler touches the encoder. Publication runs independently of the viewfinder. */
internal class DigiscopingRecorder(
    private val app: Context,
    private val size: Size,
    private val model: VideoCaptureModel,
    private val requestStop: () -> Unit,
) {
    private val main = Handler(Looper.getMainLooper())
    private var input: Surface? = null
    private var take: Take? = null
    private class Take(val encoder: MediaRecorder, val file: File, val folder: Uri?, val point: GeoPoint?, val at: Long)
    val target: Surface? get() = if (take == null) null else input

    private fun temporaryFile(): File {
        val folder = File(app.noBackupFilesDir, "video-staging")
        if (!folder.isDirectory && !folder.mkdirs() && !folder.isDirectory) throw VideoFailure("Spazio video non disponibile.")
        return File.createTempFile("capture-", ".mp4", folder)
    }

    // Prime the buffer dimensions before Camera2 configures its outputs. No microphone is opened here.
    fun configure(): Surface {
        val surface = MediaCodec.createPersistentInputSurface()
        input = surface
        val file = temporaryFile()
        try { prepare(file, false, 0).release() } finally { file.delete() }
        return surface
    }

    @Suppress("DEPRECATION")
    private fun prepare(file: File, audio: Boolean, rotation: Int): MediaRecorder {
        val recorder = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(app) else MediaRecorder()
        try {
            if (audio) recorder.setAudioSource(MediaRecorder.AudioSource.MIC)
            recorder.setVideoSource(MediaRecorder.VideoSource.SURFACE)
            recorder.setInputSurface(requireNotNull(input))
            recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            recorder.setVideoEncoder(MediaRecorder.VideoEncoder.H264)
            recorder.setVideoSize(size.width, size.height)
            recorder.setVideoFrameRate(30)
            recorder.setVideoEncodingBitRate((size.width * size.height * 7).coerceIn(2_000_000, 15_000_000))
            recorder.setOrientationHint(rotation)
            if (audio) {
                recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
                recorder.setAudioSamplingRate(44_100)
                recorder.setAudioChannels(1)
                recorder.setAudioEncodingBitRate(128_000)
            }
            // Reserve room for the published copy as well as the in-progress MP4.
            val capacity = (StatFs(app.noBackupFilesDir.absolutePath).availableBytes - 96L * 1024 * 1024) / 2
            if (capacity < 8 * 1024 * 1024) throw VideoFailure("Libera spazio sul telefono e riprova.")
            recorder.setMaxFileSize(minOf(capacity, PrivateVideoStore.MAX_SOURCE_BYTES - 1024 * 1024))
            recorder.setOutputFile(file)
            recorder.prepare()
            return recorder
        } catch (failure: Exception) {
            recorder.release()
            throw failure
        }
    }

    fun start(folder: Uri?, audio: Boolean, rotation: Int, point: GeoPoint?, route: () -> Unit) {
        val file = try { temporaryFile() } catch (_: Exception) {
            main.post { model.failed("Spazio video non disponibile. Libera spazio e riprova.") }
            return
        }
        var encoder: MediaRecorder? = null
        try {
            val current = prepare(file, audio, rotation)
            encoder = current
            current.setOnInfoListener { source, what, _ ->
                if (take?.encoder === source && (what == MediaRecorder.MEDIA_RECORDER_INFO_MAX_FILESIZE_APPROACHING ||
                    what == MediaRecorder.MEDIA_RECORDER_INFO_MAX_FILESIZE_REACHED)) requestStop()
            }
            current.setOnErrorListener { source, _, _ -> if (take?.encoder === source) requestStop() }
            val at = System.currentTimeMillis()
            current.start()
            take = Take(current, file, folder, point, at)
            route()
            val startedAt = SystemClock.elapsedRealtime()
            main.post { model.started(startedAt) }
        } catch (failure: Exception) {
            take = null
            encoder?.release()
            file.delete()
            main.post {
                model.failed((failure as? VideoFailure)?.message ?: if (audio)
                    "Registrazione non disponibile. Disattiva l’audio e riprova."
                else "Video non disponibile. Riprova o cambia obiettivo.")
            }
        }
    }

    fun finish(detach: () -> Unit = {}) {
        val active = take ?: return
        take = null
        main.post { model.saving() }
        try {
            detach()
        } finally {
            // An almost immediate stop can produce no samples. Never publish an unreadable clip.
            val finalized = try { active.encoder.stop(); true } catch (_: RuntimeException) { false }
            finally { active.encoder.release() }
            publisher.execute { publish(active, finalized) }
        }
    }

    private fun publish(active: Take, finalized: Boolean) {
        val file = active.file
        try {
            val info = VideoInspection.info(file)
            val bytes = file.length()
            val hash = if (bytes <= MAX_MEMORY_VIDEO_BYTES) VideoInspection.hash(file) else null
            val uri = saveDigiscopingVideo(app.contentResolver, active.folder, file)
            val clip = RecordedClip(uri, active.at, active.point, info.durationMs, bytes, hash)
            val message = when {
                !finalized -> "Ripresa interrotta. Verifica il video salvato."
                Build.VERSION.SDK_INT >= 29 -> "Video salvato in Filmati/Faunavia."
                else -> "Video salvato nella cartella scelta."
            }
            main.post { model.published(clip, message) }
        } catch (_: Exception) {
            main.post {
                model.failed(if (finalized) "Video non salvato. Controlla lo spazio e la cartella e riprova."
                    else "Video troppo breve o interrotto. Riprova.")
            }
        } finally { file.delete() }
    }

    fun close() {
        finish()
        input?.release()
        input = null
    }

    private companion object {
        val publisher = Executors.newSingleThreadExecutor { Thread(it, "Faunavia-video") }
    }
}
