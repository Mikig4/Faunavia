package it.faunavia.app

import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private data class MemoryCover(val photo: File? = null, val video: Bitmap? = null)

/** Decode only a visible row's first gallery photo, or the saved video's opening frame. */
@Composable
internal fun MemoryMediaPreview(memoryId: String, manager: MemoryPhotos, refresh: Int, onOpen: () -> Unit,
    openLabel: String = "Apri foto e video") {
    val cover by produceState<MemoryCover?>(null, memoryId, manager, refresh) {
        value = null
        value = withContext(Dispatchers.IO) {
            try {
                val photo = manager.list(memoryId).firstOrNull()
                if (photo != null) MemoryCover(photo = manager.store.verifiedFile(photo))
                else manager.videos?.let { videos ->
                    videos.get(memoryId)?.let { video -> MemoryCover(video = videoCover(videos.store.file(video.relativePath))) }
                }
            } catch (cancelled: CancellationException) { throw cancelled }
            catch (_: Exception) { MemoryCover() }
        }
    }
    val preview = cover ?: return
    Box(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.small)
        .clickable(role = Role.Button, onClickLabel = openLabel, onClick = onOpen)
        .testTag("diary-media-$memoryId")) {
        val frame = preview.video
        if (preview.photo != null) {
            OriginalPhoto(preview.photo, "Prima foto del ricordo", "diary-media-image-$memoryId",
                "diary-media-unavailable-$memoryId", Modifier.fillMaxWidth().height(200.dp))
        } else if (frame != null) {
            Image(frame.asImageBitmap(), "Anteprima video del ricordo",
                contentScale = ContentScale.Fit, modifier = Modifier.fillMaxWidth().height(200.dp)
                    .testTag("diary-media-image-$memoryId"))
            Text("▶ Video", color = Color.White,
                modifier = Modifier.align(Alignment.BottomStart).background(Color.Black.copy(alpha = 0.75f)).padding(8.dp)
                    .testTag("diary-media-video-$memoryId"))
        } else Text("Anteprima non disponibile · $openLabel", color = FaunaviaColors.Muted,
            modifier = Modifier.padding(8.dp).testTag("diary-media-unavailable-$memoryId"))
    }
}

private fun videoCover(file: File): Bitmap? {
    val reader = MediaMetadataRetriever()
    try {
        reader.setDataSource(file.absolutePath)
        return reader.getFrameAtTime(0, MediaMetadataRetriever.OPTION_CLOSEST)
    } finally { reader.release() }
}
