package it.faunavia.app

import java.io.File
import androidx.compose.foundation.layout.*
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.window.DialogProperties
import androidx.compose.material3.Surface
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickMultipleVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.OpenDocument
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import it.faunavia.domain.ObservationPhoto
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** IO continues across Activity recreation; committed albums always reload from Room. */
internal class PhotoGalleryModel : ViewModel() {
    var photos by mutableStateOf<List<ObservationPhoto>>(emptyList())
        private set
    private val operations = Mutex()
    private var pending by mutableIntStateOf(0)
    val busy: Boolean get() = pending > 0
    var error by mutableStateOf<String?>(null)
        private set

    fun load(id: String, manager: MemoryPhotos) {
        if (busy) return
        runOperation {
            val recovered = manager.recover()
            photos = manager.list(id)
            if (!recovered) error = "Alcuni file temporanei non sono stati rimossi. Riprova; i ricordi sono conservati."
        }
    }

    fun import(id: String, uris: List<Uri>, manager: MemoryPhotos) = runOperation {
        var failed = 0
        var reason: String? = null
        for (uri in uris.take(5)) {
            try { manager.attach(id, uri) }
            catch (cancelled: CancellationException) { throw cancelled }
            catch (failure: Exception) { failed++; reason = (failure as? PhotoFailure)?.message }
        }
        photos = manager.list(id)
        if (failed > 0) error = "$failed foto non aggiunte. ${reason ?: "Riprova a selezionarle; il ricordo è conservato."}"
        else if (uris.size > 5) error = "Aggiunte le prime 5 foto. Seleziona di nuovo le altre immagini."
    }

    fun delete(id: String, photo: ObservationPhoto, manager: MemoryPhotos) = runOperation {
        val cleaned = manager.delete(id, photo.id)
        photos = manager.list(id)
        if (!cleaned) error = "Foto scollegata. Alcuni file privati attendono la pulizia: riprova più tardi."
    }

    fun pickerFailed() { error = "Il selettore foto non è disponibile. Riprova; il ricordo è conservato." }

    private fun runOperation(block: suspend () -> Unit) {
        // A restored picker result can arrive while the recreated gallery is still loading.
        pending++
        viewModelScope.launch {
            try { operations.withLock { error = null; block() } }
            catch (cancelled: CancellationException) { throw cancelled }
            catch (failure: Exception) { error = (failure as? PhotoFailure)?.message ?: "Non riesco a gestire le foto locali. Riprova; il ricordo è conservato." }
            finally { pending-- }
        }
    }
}

@Composable
internal fun PhotoGallery(memoryId: String, manager: MemoryPhotos, onClose: () -> Unit) {
    val app = androidx.compose.ui.platform.LocalContext.current.applicationContext as FaunaviaApplication
    val destination = FieldDestination(null, null, memoryId)
    var refresh by remember { mutableIntStateOf(0) }
    var fieldError by remember { mutableStateOf(false) }
    val encounters by produceState(emptyList<it.faunavia.local.FieldEncounter>(), memoryId, refresh) {
        runCatching { app.repositories.encounters(memoryId) }.onSuccess { value = it; fieldError = false }
            .onFailure { fieldError = true }
    }
    val model = viewModel<PhotoGalleryModel>(key = "photos-$memoryId")
    val recognition = viewModel<MediaRecognitionModel>(key = "recognition-$memoryId")
    var fullPhotoId by rememberSaveable(memoryId) { mutableStateOf<String?>(null) }
    var removingId by rememberSaveable(memoryId) { mutableStateOf<String?>(null) }
    var choosingShot by rememberSaveable(memoryId) { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(PickMultipleVisualMedia(5)) { uris ->
        if (uris.isNotEmpty()) {
            choosingShot = false
            model.import(memoryId, uris, manager)
        }
    }
    val files = rememberLauncherForActivityResult(OpenDocument()) { uri ->
        if (uri != null) {
            choosingShot = false
            model.import(memoryId, listOf(uri), manager)
        }
    }
    LaunchedEffect(memoryId, refresh) { model.load(memoryId, manager) }
    LaunchedEffect(recognition.saved) {
        if (recognition.saved.isNotEmpty()) model.load(memoryId, manager)
    }
    Dialog(onDismissRequest = { if (!model.busy) onClose() }) {
        Card(Modifier.fillMaxWidth().heightIn(max = 640.dp).testTag("photo-gallery")) {
            LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.testTag("photo-list")) {
                item {
                    Text("Foto, video e richiami", style = MaterialTheme.typography.titleLarge)
                    Text("File privati sul dispositivo.",
                        style = MaterialTheme.typography.bodySmall)
                    Text("${model.photos.size} foto" + encounters.count { it.audioPath != null }.let { if (it > 0) " · $it richiami" else "" }, modifier = Modifier.testTag("photo-count"))
                    if (choosingShot) Text("Scegli le foto o aggiungi un video qui sotto. Gli originali restano nella galleria del telefono.",
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.testTag("photo-camera-return"))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            try { picker.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
                            catch (_: Exception) { model.pickerFailed() }
                        }, enabled = !model.busy, modifier = Modifier.testTag("photo-add")) {
                            Text(if (choosingShot) "Scegli gli scatti" else "Aggiungi foto")
                        }
                        DigiscopingButton(enabled = !model.busy, destination = destination, onReturn = { refresh++ },
                            onOpened = { choosingShot = true })
                        ListenButton(destination) { refresh++ }
                    }
                    TextButton(onClick = {
                        // Some file providers report a DNG as a generic binary file.
                        try { files.launch(arrayOf("*/*")) }
                        catch (_: Exception) { model.pickerFailed() }
                    }, enabled = !model.busy, modifier = Modifier.testTag("photo-files")) { Text("Scegli RAW da File") }
                    if (model.busy) Text("Preparazione foto…", modifier = Modifier.testTag("photo-busy"))
                    model.error?.let {
                        Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.testTag("photo-error"))
                        OutlinedButton(onClick = { model.load(memoryId, manager) }, enabled = !model.busy) { Text("Riprova lettura") }
                    }
                    TextButton(onClick = onClose, enabled = !model.busy, modifier = Modifier.testTag("photo-close")) { Text("Chiudi") }
                }
                if (fieldError) item { TextButton(onClick = { refresh++ }) { Text("Riprova a caricare gli incontri") } }
                items(encounters, key = { "field-${it.id}" }) { entry -> EncounterDetails(entry) { refresh++ } }
                manager.videos?.let { videos ->
                    item {
                        MemoryVideoSection(memoryId, videos, refresh) { video ->
                            recognition.start(app.assets, manager, RecognitionSource.Movie(video))
                        }
                    }
                }
                if (!model.busy && model.photos.isEmpty()) item {
                    Text("Nessuna foto.", modifier = Modifier.testTag("photo-empty"))
                }
                items(model.photos, key = { it.id }) { photo ->
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        PrivatePhotoPreview(photo, manager.store, Modifier.fillMaxWidth().height(192.dp), onOpen = { fullPhotoId = photo.id })
                        Text("${if (photo.width > 0) "${photo.width} × ${photo.height}" else "Dimensioni non disponibili"} · ${photo.byteSize / 1024} KB",
                            style = MaterialTheme.typography.bodySmall)
                        TextButton(onClick = { fullPhotoId = photo.id },
                            modifier = Modifier.testTag("photo-open-${photo.id}")) {
                            Text("Apri foto")
                        }
                        OutlinedButton(onClick = { recognition.start(app.assets, manager, RecognitionSource.Photo(photo)) },
                            enabled = !model.busy, modifier = Modifier.testTag("analyze-photo-${photo.id}")) {
                            Text("Identifica nella foto")
                        }
                        if (removingId == photo.id) {
                            Text("Eliminare solo questa foto? Il ricordo sarà conservato.")
                            Button(onClick = { model.delete(memoryId, photo, manager); removingId = null }, enabled = !model.busy,
                                modifier = Modifier.testTag("photo-delete-confirm-${photo.id}")) { Text("Elimina foto") }
                            TextButton(onClick = { removingId = null }) { Text("Annulla") }
                        } else TextButton(onClick = { removingId = photo.id }, enabled = !model.busy,
                            modifier = Modifier.testTag("photo-delete-${photo.id}")) { Text("Rimuovi foto") }
                    }
                }
            }
        }
    }
    RecognitionDialog(recognition, manager)
    model.photos.firstOrNull { it.id == fullPhotoId }?.let { photo ->
        var detail by rememberSaveable(photo.id) { mutableStateOf(false) }
        Dialog(onDismissRequest = { fullPhotoId = null }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
            Surface(Modifier.fillMaxSize()) {
                Column(Modifier.fillMaxSize().systemBarsPadding()) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                        TextButton(onClick = { detail = !detail }) { Text(if (detail) "Adatta allo schermo" else "Dettaglio 1:1") }
                        TextButton(onClick = { fullPhotoId = null }) { Text("Chiudi foto") }
                    }
                    PrivatePhotoPreview(photo, manager.store, Modifier.weight(1f).fillMaxWidth(), detail)
                }
            }
        }
    }
}

@Composable
private fun PrivatePhotoPreview(photo: ObservationPhoto, store: PrivatePhotoStore, modifier: Modifier, detail: Boolean = false, onOpen: (() -> Unit)? = null) {
    var loaded by remember(photo, store) { mutableStateOf(false) }
    val file by produceState<File?>(null, photo, store) {
        value = withContext(Dispatchers.IO) { runCatching { store.verifiedFile(photo) }.getOrNull() }
        loaded = true
    }
    val original = file
    if (original != null) OriginalPhoto(original, "Foto privata del ricordo", "photo-image-${photo.id}",
        "photo-unavailable-${photo.id}", modifier, detail, IntSize(photo.width, photo.height), onOpen)
    else Text(if (loaded) "Foto mancante o illeggibile. Puoi aggiungerla di nuovo." else "Caricamento…",
        modifier = Modifier.padding(8.dp).testTag("photo-unavailable-${photo.id}"))
}
