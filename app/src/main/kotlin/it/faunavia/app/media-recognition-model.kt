package it.faunavia.app

import android.content.res.AssetManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** Keep only the report across rotations. Decoded images belong to visible rows in the dialog. */
internal class MediaRecognitionModel : ViewModel() {
    var source by mutableStateOf<RecognitionSource?>(null)
        private set
    var report by mutableStateOf<MediaReport?>(null)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var saving by mutableStateOf<Long?>(null)
        private set
    var saved by mutableStateOf(emptySet<Long>())
        private set
    private var generation = 0L
    private var job: Job? = null
    var progress by mutableStateOf(MutableStateFlow(""))
        private set

    fun selectHabitat(habitat: FieldHabitat) {
        if (saving == null) report = report?.copy(habitat = habitat)
    }

    fun start(assets: AssetManager, manager: MemoryPhotos, input: RecognitionSource) {
        if (saving != null) return
        job?.cancel()
        if (source != input || generation != manager.store.restoreGeneration) saved = emptySet()
        val environment = if (source == input) report?.habitat else null
        source = input
        generation = manager.store.restoreGeneration
        report = null
        error = null
        val status = MutableStateFlow("Apro la copia privata…")
        progress = status
        job = viewModelScope.launch {
            try {
                val result = recognizeMedia(assets, manager, input, generation) { status.value = it }
                report = if (environment == null) result else result.copy(habitat = environment)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.mediaMessage("Analisi non riuscita. Riprova con una foto o un video più breve.")
            } catch (_: LinkageError) {
                error = "Riconoscimento locale non disponibile su questo dispositivo."
            } catch (_: OutOfMemoryError) {
                error = "Memoria insufficiente. Chiudi le altre app e riprova."
            }
        }
    }

    fun saveFrame(manager: MemoryPhotos, at: Long) {
        val video = (source as? RecognitionSource.Movie)?.video ?: return
        if (saving != null || at in saved || report?.sightings?.any { it.bestMs == at } != true) return
        saving = at
        error = null
        viewModelScope.launch {
            try {
                manager.attachFrame(video, at, generation)
                saved = saved + at
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.mediaMessage("Fotogramma non salvato. Controlla lo spazio disponibile e riprova.")
            } catch (_: OutOfMemoryError) {
                error = "Memoria insufficiente per salvare questo fotogramma."
            } finally { saving = null }
        }
    }

    private fun Exception.mediaMessage(fallback: String) =
        if (this is PhotoFailure || this is VideoFailure) message ?: fallback else fallback

    fun dismiss() {
        if (saving != null) return
        job?.cancel()
        job = null
        source = null
        report = null
        error = null
        saved = emptySet()
    }
}
