package it.faunavia.app

import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import it.faunavia.domain.GeoPoint
import java.util.Locale

internal data class VideoProfile(val width: Int, val height: Int, val frameNanos: Long)

// Retry at HD or below if the HAL rejects two simultaneous Full HD streams.
internal fun videoProfiles(sizes: List<VideoProfile>): List<VideoProfile> {
    val candidates = sizes.filter { it.width in 320..1920 && it.height in 240..1080 && it.width % 2 == 0 && it.height % 2 == 0 }
        .sortedWith(compareBy<VideoProfile> { it.frameNanos > 35_000_000L }
            .thenByDescending { it.width * it.height })
    val first = candidates.firstOrNull() ?: return emptyList()
    val retry = candidates.firstOrNull { it.width <= 1280 && it.height <= 720 && it.width * it.height < first.width * first.height }
    return listOfNotNull(first, retry)
}

internal fun recordingTime(elapsedMs: Long): String {
    val seconds = elapsedMs.coerceAtLeast(0) / 1000
    return String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60)
}

internal data class RecordedClip(
    val uri: Uri, val capturedAt: Long, val point: GeoPoint?, val durationMs: Long, val bytes: Long, val hash: String?,
)

internal enum class VideoPhase { IDLE, STARTING, RECORDING, SAVING }

/** Lives across a pause or rotation. A recorder may finish publishing after its preview has gone. */
internal class VideoCaptureModel : ViewModel() {
    var phase by mutableStateOf(VideoPhase.IDLE)
        private set
    var startedAt by mutableLongStateOf(0L)
        private set
    var latest by mutableStateOf<RecordedClip?>(null)
        private set
    var notice by mutableStateOf<String?>(null)
    val busy get() = phase != VideoPhase.IDLE

    fun press(preview: DigiscopingPreview?, folder: Uri?, audio: Boolean, point: GeoPoint?) {
        when (phase) {
            VideoPhase.IDLE -> {
                notice = null
                phase = VideoPhase.STARTING
                if (preview?.startVideo(folder, audio, point) != true) failed("Attendi il mirino e riprova.")
            }
            VideoPhase.RECORDING -> {
                phase = VideoPhase.SAVING
                preview?.stopVideo()
            }
            else -> Unit
        }
    }

    fun started(at: Long) {
        if (phase != VideoPhase.STARTING) return
        startedAt = at
        phase = VideoPhase.RECORDING
    }

    fun saving() { phase = VideoPhase.SAVING }

    fun published(clip: RecordedClip, message: String) {
        latest = clip
        notice = message
        phase = VideoPhase.IDLE
    }

    fun failed(message: String) {
        notice = message
        phase = VideoPhase.IDLE
    }
}
