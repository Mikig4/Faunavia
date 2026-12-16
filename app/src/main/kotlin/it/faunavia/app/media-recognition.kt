package it.faunavia.app

import android.content.res.AssetManager
import android.media.MediaMetadataRetriever
import it.faunavia.domain.MemoryVideo
import it.faunavia.domain.ObservationPhoto
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

internal sealed interface RecognitionSource {
    data class Photo(val photo: ObservationPhoto) : RecognitionSource
    data class Movie(val video: MemoryVideo) : RecognitionSource
}

internal data class MediaReport(
    private val byHabitat: Map<FieldHabitat, List<MediaSighting>>,
    val notice: String, val file: File, val habitat: FieldHabitat = FieldHabitat.ANY,
) {
    val sightings get() = byHabitat.getValue(habitat)
}

private val mediaAnalysisLock = Mutex()

/** Serialize model ownership even if the user dismisses a scan while native inference is returning. */
internal suspend fun recognizeMedia(
    assets: AssetManager, manager: MemoryPhotos, input: RecognitionSource, generation: Long,
    progress: (String) -> Unit,
): MediaReport = withContext(Dispatchers.IO) {
    mediaAnalysisLock.withLock {
        val video = (input as? RecognitionSource.Movie)?.video
        val schedule = video?.let { ClipSchedule(it.durationMs) }
        val file = when (input) {
            is RecognitionSource.Photo -> manager.store.verifiedFile(input.photo)
                ?: throw PhotoFailure("La copia della foto manca o è danneggiata.")
            is RecognitionSource.Movie -> {
                val videos = requireNotNull(manager.videos)
                if (videos.get(input.video.memoryId) != input.video) throw VideoFailure("Il video è cambiato. Riapri il ricordo.")
                videos.store.file(input.video.relativePath).also { VideoInspection.validate(input.video, it) }
            }
        }
        check(generation == manager.store.restoreGeneration)
        currentCoroutineContext().ensureActive()
        val tracks = MediaTracks()
        val notes = mutableListOf<String>()
        var partial = false
        progress("Cerco gli animali…")
        // Close both vision networks before opening BirdNET.
        OnDeviceAnimals(assets).use { detector ->
            OfflineSpecies(assets) { partial = true }.use { species ->
                val recognition = FrameRecognition(detector, species)
                if (video == null || schedule == null) {
                    val photo = readPhotoForAnalysis(file)
                    try { tracks.addFrame(recognition.read(photo, 0, true)) } finally { photo.recycle() }
                } else {
                    val times = sampleTimes(file, schedule)
                    var scanned = 0
                    val reader = MediaMetadataRetriever()
                    try {
                        reader.setDataSource(file.path)
                        for ((index, time) in times.withIndex()) {
                            currentCoroutineContext().ensureActive()
                            progress("Fotogramma ${index + 1} di ${times.size} · ${videoTime(time)}")
                            val frame = reader.frameAt(video, time, 960) ?: continue
                            try {
                                tracks.addFrame(recognition.read(frame, time, false))
                                scanned++
                            } finally { frame.recycle() }
                        }
                    } finally { reader.release() }
                    notes += when {
                        scanned == 0 -> "Nessun fotogramma leggibile."
                        scanned == 1 -> "Un solo fotogramma leggibile. Ne servono almeno due."
                        else -> "$scanned fotogrammi esaminati."
                    }
                    if (scanned < times.size) notes += "Alcuni fotogrammi non sono leggibili."
                    if (schedule.sparse) notes += "Video lungo. Immagini e audio campionati in 40 intervalli lungo il filmato."
                }
            }
        }
        if (partial) notes += "Secondo controllo sugli uccelli non disponibile."
        val id = video?.memoryId ?: (input as RecognitionSource.Photo).photo.observationId
        val stored = try {
            manager.recordedContext(id)
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            FieldContext()
        }
        val profiles = runCatching { WildlifeProfiles(assets) }.getOrNull()
        val birds = runCatching { FieldHabitats(assets) }.getOrNull()
        val calls = if (schedule == null) emptyList() else {
            currentCoroutineContext().ensureActive()
            progress("Controllo la traccia audio…")
            val audio = try {
                clipCalls(assets, file, schedule) { index, total -> progress("Ascolto · tratto ${index + 1} di $total") }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ClipCalls(emptyList(), "Traccia audio non analizzabile su questo dispositivo.")
            } catch (_: LinkageError) {
                ClipCalls(emptyList(), "Modello per i richiami non disponibile.")
            } catch (_: OutOfMemoryError) {
                ClipCalls(emptyList(), "Memoria insufficiente per i richiami.")
            }
            notes += audio.notice
            audio.calls
        }
        // Only retain compact results. Changing habitat never reopens a file or reruns a model.
        val items = FieldHabitat.entries.associateWith { habitat ->
            currentCoroutineContext().ensureActive()
            val site = stored.copy(wildlife = stored.wildlife.copy(table = profiles, habitat = habitat),
                supportsHabitat = { birds?.supports(habitat, it) == true })
            val visual = tracks.results(photo = video == null, context = site)
            if (calls.isEmpty()) visual else joinMediaSignals(visual, calls)
        }
        currentCoroutineContext().ensureActive()
        if (generation != manager.store.restoreGeneration) throw PhotoFailure("Dati ripristinati. Riapri il ricordo.")
        MediaReport(items, notes.joinToString(" "), file)
    }
}
