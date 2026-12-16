package it.faunavia.app

import android.Manifest
import android.content.pm.PackageManager
import android.media.MediaPlayer
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import it.faunavia.domain.GeoPoint
import it.faunavia.local.EncounterKind
import it.faunavia.local.FieldEncounter
import java.time.Instant
import java.util.UUID
import kotlinx.coroutines.launch

internal val EncounterKind.label get() = when (this) {
    EncounterKind.SEEN -> "Visto"
    EncounterKind.HEARD -> "Udito"
    EncounterKind.UNKNOWN -> "Da identificare"
}

internal class EncounterSaveModel : ViewModel() {
    var busy by mutableStateOf(false)
        private set
    var saved by mutableStateOf<String?>(null)
        private set
    var attachment by mutableStateOf<RecognitionSource?>(null)
        private set
    var lastAttempt by mutableStateOf<String?>(null)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    fun save(store: FieldEncounterStore, id: String, destination: FieldDestination, at: Long, point: GeoPoint?,
        kind: EncounterKind, uri: Uri? = null, wav: ByteArray? = null, video: RecordedClip? = null) {
        if (busy || saved == id) return
        lastAttempt = id
        busy = true
        error = null
        viewModelScope.launch {
            try {
                attachment = store.save(id, destination, Instant.ofEpochMilli(at), point, kind, uri, wav, video)
                saved = id
            }
            catch (e: Exception) {
                error = (e as? PhotoFailure)?.message ?: (e as? VideoFailure)?.message
                    ?: "Salvataggio non riuscito. Controlla lo spazio e riprova."
            }
            finally { busy = false }
        }
    }
}

@Composable internal fun KindPicker(kind: EncounterKind, onPick: (EncounterKind) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { expanded = true }) { Text(kind.label) }
        DropdownMenu(expanded, onDismissRequest = { expanded = false }) {
            EncounterKind.entries.forEach { item ->
                DropdownMenuItem(text = { Text(item.label) }, onClick = { onPick(item); expanded = false })
            }
        }
    }
}

@Composable internal fun ListenButton(destination: FieldDestination, asRow: Boolean = false, onSaved: () -> Unit = {}) {
    var open by rememberSaveable { mutableStateOf(false) }
    if (asRow) FieldAction(FieldIcon.Sound, "Ascolta i richiami", "field-listen") { open = true }
    else OutlinedButton(onClick = { open = true }, modifier = Modifier.testTag("field-listen")) { Text("Ascolta") }
    var confirmed by remember { mutableStateOf(false) }
    if (confirmed) Text("Richiamo salvato", style = MaterialTheme.typography.labelMedium)
    LaunchedEffect(confirmed) { if (confirmed) { kotlinx.coroutines.delay(2400); confirmed = false } }
    if (open) ListeningDialog(destination, onClose = { open = false }, onSaved = { confirmed = true; onSaved() })
}

@Composable private fun ListeningDialog(destination: FieldDestination, onClose: () -> Unit, onSaved: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as FaunaviaApplication
    val position = rememberObserverPosition()
    val owner = LocalLifecycleOwner.current
    var active by remember { mutableStateOf(false) }
    var permitted by remember { mutableStateOf(false) }
    var denied by remember { mutableStateOf(false) }
    var listener by remember { mutableStateOf<FieldListener?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var kind by rememberSaveable { mutableStateOf(EncounterKind.HEARD) }
    val model = viewModel<EncounterSaveModel>(key = "call-save")
    val id = rememberSaveable { UUID.randomUUID().toString() }
    // A failed save can be retried after the bird has stopped calling.
    var selectedClip by remember { mutableStateOf<ByteArray?>(null) }
    var selectedAt by remember { mutableLongStateOf(0L) }
    var selectedPoint by remember { mutableStateOf<GeoPoint?>(null) }
    val request = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { permitted = it; denied = !it }
    LaunchedEffect(Unit) {
        permitted = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (!permitted) request.launch(Manifest.permission.RECORD_AUDIO)
    }
    DisposableEffect(owner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                active = true
                permitted = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
            }
            if (event == Lifecycle.Event.ON_PAUSE) active = false
        }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer) }
    }
    var attempt by remember { mutableIntStateOf(0) }
    DisposableEffect(active, permitted, attempt) {
        var current = true
        val mic = if (active && permitted) runCatching {
            FieldListener { if (current) { notice = "Microfono interrotto."; listener = null } }
        }.onFailure { notice = "Microfono non disponibile." }.getOrNull() else null
        listener = mic
        onDispose { current = false; mic?.close(); listener = null }
    }
    val buffered by produceState(false, listener) {
        value = false
        val current = listener ?: return@produceState
        while (!current.buffer.ready()) kotlinx.coroutines.delay(60)
        value = true
    }
    LaunchedEffect(model.saved, id) { if (model.saved == id) { onSaved(); onClose() } }
    AlertDialog(onDismissRequest = { if (!model.busy) onClose() }, title = { Text("Ascolto sul campo") },
        text = { Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(if (listener != null) "In ascolto · ultimi 8 secondi" else if (denied) "Per ascoltare serve il microfono." else "Apertura del microfono…")
            listener?.takeIf { active && permitted }?.let {
                val input by it.input.collectAsState()
                var calls by remember(it) { mutableStateOf(emptyList<RecentCall>()) }
                FieldCallMonitor(it.buffer, input) { recent -> calls = recent }
                Text("Analisi sul telefono. Salvi solo se premi Salva.", style = MaterialTheme.typography.bodySmall)
                DigiscopingButton(enabled = !model.busy, destination = destination, calls = calls, onOpened = onClose)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                KindPicker(kind) { kind = it }
                TextButton(onClick = position.request, enabled = !position.granted) { Text(position.label) }
            }
            if (listener == null && (denied || notice != null)) TextButton(onClick = {
                notice = null
                if (permitted) attempt++ else request.launch(Manifest.permission.RECORD_AUDIO)
            }) { Text("Riprova microfono") }
            (model.error ?: notice)?.let { Text(it) }
        } },
        confirmButton = { Button(enabled = (selectedClip != null || buffered) && !model.busy, onClick = {
            val wav = selectedClip ?: listener?.buffer?.wav()
            if (wav == null) notice = "Ascolta ancora un istante."
            else {
                if (selectedClip == null) {
                    selectedClip = wav
                    selectedAt = System.currentTimeMillis()
                    selectedPoint = position.near(selectedAt)
                }
                model.save(app.fieldEncounters, id, destination, selectedAt, selectedPoint, kind, wav = wav)
            }
        }) { Text(if (model.busy) "Salvataggio…" else destination.action) } },
        dismissButton = { TextButton(onClick = onClose, enabled = !model.busy) { Text("Chiudi") } })
}

@Composable internal fun EncounterDetails(entry: FieldEncounter, onChanged: () -> Unit) {
    val app = LocalContext.current.applicationContext as FaunaviaApplication
    val kind = EncounterKind.valueOf(entry.kind)
    val scope = rememberCoroutineScope()
    val owner = LocalLifecycleOwner.current
    var player by remember(entry) { mutableStateOf<MediaPlayer?>(null) }
    var message by remember(entry) { mutableStateOf<String?>(null) }
    fun stop() { player?.release(); player = null }
    DisposableEffect(entry, owner) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_PAUSE) stop() }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer); stop() }
    }
    Column {
        val date = Instant.parse(entry.capturedAt).atZone(java.time.ZoneId.systemDefault())
        Text(date.format(java.time.format.DateTimeFormatter.ofPattern("dd/MM/yyyy · HH:mm:ss")))
        entry.latitude?.let { Text("Osservatore · %.5f, %.5f".format(it, entry.longitude)) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            KindPicker(kind) { picked -> scope.launch {
                runCatching { app.repositories.labelEncounter(entry.id, picked) }.onSuccess { onChanged() }
                    .onFailure { message = "Modifica non riuscita." }
            } }
            entry.audioPath?.let { path ->
                OutlinedButton(onClick = {
                    if (player != null) stop() else try {
                        val sound = MediaPlayer()
                        player = sound
                        sound.setDataSource(audioFile(app.noBackupFilesDir, path).absolutePath)
                        sound.setOnCompletionListener { stop() }
                        sound.setOnErrorListener { _, _, _ -> stop(); message = "Richiamo non leggibile."; true }
                        sound.setOnPreparedListener { it.start() }
                        sound.prepareAsync()
                    } catch (_: Exception) { stop(); message = "Richiamo non disponibile." }
                }) { Text(if (player == null) "Riascolta" else "Ferma") }
            }
        }
        message?.let { Text(it) }
    }
}
