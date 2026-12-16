package it.faunavia.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.camera2.CameraManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.edit
import androidx.core.net.toUri
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import it.faunavia.local.EncounterKind
import it.faunavia.domain.GeoPoint
import androidx.lifecycle.viewmodel.compose.viewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class DigiscopingActivity : ComponentActivity() {
    private var foreground by mutableStateOf(false)
    private var allowed by mutableStateOf(false)
    private var generation by mutableIntStateOf(0)
    private var live: DigiscopingPreview? = null
    private var volumeShutter: (() -> Unit)? = null
    private var heldVolumeKey: Int? = null
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowCompat.getInsetsController(window, window.decorView).apply {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
        setContent {
            FaunaviaTheme {
                var asked by rememberSaveable { mutableStateOf(false) }
                val request = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
                Surface(Modifier.fillMaxSize()) {
                    if (allowed) DigiscopingScreen(foreground, generation,
                        FieldDestination(intent.getStringExtra("trip"), intent.getStringExtra("outing"), intent.getStringExtra("memory")),
                        initialCalls = remember { intent.recentCalls(android.os.SystemClock.elapsedRealtime()) },
                        onPreview = { live = it },
                        onVolumeAction = { volumeShutter = it; heldVolumeKey = null }, onClose = ::finish)
                    else Column(Modifier.safeDrawingPadding().padding(20.dp),
                        verticalArrangement = Arrangement.Center) {
                        Text("Digiscoping", style = MaterialTheme.typography.headlineSmall)
                        Text("Consenti l’accesso alla fotocamera per scattare foto e registrare video.")
                        val settings = asked && !shouldShowRequestPermissionRationale(Manifest.permission.CAMERA)
                        Button(onClick = {
                            if (settings) startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri()))
                            else { asked = true; request.launch(Manifest.permission.CAMERA) }
                        }) { Text(if (settings) "Apri impostazioni" else "Consenti fotocamera") }
                        TextButton(onClick = ::finish) { Text("Chiudi") }
                    }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        allowed = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        foreground = true
    }
    override fun onPause() {
        volumeShutter = null
        heldVolumeKey = null
        live?.dispose()
        live = null
        generation++
        foreground = false
        super.onPause()
    }

    private fun isVolumeShutterKey(keyCode: Int) = foreground && volumeShutter != null &&
        (keyCode == KeyEvent.KEYCODE_VOLUME_UP || keyCode == KeyEvent.KEYCODE_VOLUME_DOWN)

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (!isVolumeShutterKey(keyCode)) return super.onKeyDown(keyCode, event)
        if (!event.isCanceled && event.repeatCount == 0 && heldVolumeKey == null) {
            heldVolumeKey = keyCode
            volumeShutter?.invoke()
        }
        return true
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (!isVolumeShutterKey(keyCode)) return super.onKeyUp(keyCode, event)
        if (heldVolumeKey == keyCode) heldVolumeKey = null
        return true
    }
}

@Composable
internal fun DigiscopingButton(enabled: Boolean = true, asRow: Boolean = false, calls: List<RecentCall> = emptyList(),
    destination: FieldDestination = FieldDestination(null, null, null), onReturn: () -> Unit = {}, onOpened: () -> Unit = {}) {
    val context = LocalContext.current
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { onReturn() }
    val open = {
        val intent = Intent(context, DigiscopingActivity::class.java).apply {
            putRecentCalls(calls, android.os.SystemClock.elapsedRealtime())
            destination.tripId?.let { putExtra("trip", it) }
            destination.outingId?.let { putExtra("outing", it) }
            destination.memoryId?.let { putExtra("memory", it) }
        }
        if (destination.memoryId == null) context.startActivity(intent) else launcher.launch(intent)
        onOpened()
    }
    if (asRow) FieldAction(FieldIcon.Camera, "Fotocamera digiscoping", "digiscoping", open)
    else OutlinedButton(onClick = open, enabled = enabled, modifier = Modifier.testTag("digiscoping")) { Text("Digiscoping") }
}

@Composable
private fun DigiscopingScreen(foreground: Boolean, generation: Int, destination: FieldDestination, onPreview: (DigiscopingPreview) -> Unit,
    initialCalls: List<RecentCall>, onVolumeAction: ((() -> Unit)?) -> Unit, onClose: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as FaunaviaApplication
    val position = rememberObserverPosition()
    val saveModel = viewModel<EncounterSaveModel>()
    val recognition = viewModel<MediaRecognitionModel>()
    val media = remember(app) {
        MemoryPhotos(app.privatePhotos, app.repositories.diary, app.repositories.unidentified, app.memoryVideos,
            app.fieldEncounters, app.repositories::fieldHistory)
    }
    val onAnalyze = saveModel.attachment?.let { input ->
        { recognition.start(app.assets, media, input) }
    }
    val recording = viewModel<VideoCaptureModel>()
    var videoMode by rememberSaveable { mutableStateOf(false) }
    var withAudio by rememberSaveable { mutableStateOf(false) }
    val microphone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        withAudio = granted
        recording.notice = if (granted) null else "Microfono negato. Puoi registrare senza audio."
    }
    val audio = withAudio && context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    val lastClip = recording.latest
    var clipKind by rememberSaveable(lastClip?.uri) { mutableStateOf(EncounterKind.SEEN) }
    LaunchedEffect(lastClip, recording.notice) {
        if (recording.notice != null) { delay(4500); recording.notice = null }
    }
    val activity = androidx.activity.compose.LocalActivity.current
    if (activity != null && recording.busy) DisposableEffect(activity) {
        val previous = activity.requestedOrientation
        activity.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LOCKED
        onDispose { activity.requestedOrientation = previous }
    }
    val preferences = remember { context.getSharedPreferences("digiscoping", Context.MODE_PRIVATE) }
    val identification = rememberIdentification(initialCalls)
    var animals by rememberSaveable { mutableStateOf(preferences.getBoolean("animals", true)) }
    var movements by rememberSaveable { mutableStateOf(preferences.getBoolean("movements", true)) }
    var eyePriority by rememberSaveable { mutableStateOf(preferences.getBoolean("eyePriority", true)) }
    var optic by rememberSaveable { mutableStateOf(
        if (preferences.getBoolean("scope", false)) ScopeOptic.SCOPE else ScopeOptic.BINOCULARS) }
    var photoMode by rememberSaveable { mutableStateOf(PhotoMode.SINGLE) }
    var hasFusion by rememberSaveable { mutableStateOf(false) }
    var uris by rememberSaveable { mutableStateOf<List<String>>(emptyList()) }
    var best by rememberSaveable { mutableIntStateOf(-1) }
    var chosen by rememberSaveable { mutableIntStateOf(0) }
    var exposureTimes by rememberSaveable { mutableStateOf(longArrayOf()) }
    var latitude by rememberSaveable { mutableStateOf<Double?>(null) }
    var longitude by rememberSaveable { mutableStateOf<Double?>(null) }
    var rankLabel by rememberSaveable { mutableStateOf("") }
    var wasRaw by rememberSaveable { mutableStateOf(false) }
    var kind by rememberSaveable { mutableStateOf(EncounterKind.SEEN) }
    var attempt by remember { mutableIntStateOf(0) }
    var selected by rememberSaveable { mutableStateOf(preferences.getString("lens", null)) }
    var wantRaw by rememberSaveable { mutableStateOf(false) }
    var folder by rememberSaveable { mutableStateOf<String?>(null) }
    val pickFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { if (it != null) folder = it.toString() }
    val lenses by produceState<List<DigiscopingLens>?>(null, attempt) {
        value = withContext(Dispatchers.IO) {
            try { DigiscopingLens.rear(context.getSystemService(Context.CAMERA_SERVICE) as CameraManager) }
            catch (_: Exception) { emptyList() }
        }
    }
    val choices = remember(lenses) { lensChoices(lenses.orEmpty()) }
    val choice = choices.find { it.key == selected } ?: choices.find { it.preferred }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (choice == null) {
            Column(Modifier.align(Alignment.Center).safeDrawingPadding().padding(16.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text(if (lenses == null) "Ricerca degli obiettivi…" else "Nessuna fotocamera posteriore disponibile.", color = Color.White)
                if (lenses != null) OutlinedButton(onClick = { attempt++ }) { Text("Riprova", color = Color.White) }
            }
            CameraClose(onClose, Modifier.safeDrawingPadding().padding(8.dp))
        } else if (foreground && recognition.source == null) key(choice.key, wantRaw, optic, attempt, generation, videoMode) {
            val raw = !videoMode && wantRaw && choice.supportsRaw
            val mode = if (raw) PhotoMode.SINGLE else photoMode
            var speciesView by remember { mutableStateOf<SpeciesView?>(null) }
            var merging by remember { mutableStateOf(false) }
            var compensation by rememberSaveable { mutableIntStateOf(0) }
            var readiness by remember { mutableStateOf(ScopeReadiness.READY) }
            var preview by remember { mutableStateOf<DigiscopingPreview?>(null) }
            var eyeWait by remember { mutableStateOf<EyeWait?>(null) }
            var shutter by remember { mutableStateOf(ShutterState.READY) }
            var ready by remember { mutableStateOf(false) }
            var focus by remember { mutableStateOf(ScopeFocus.UNAVAILABLE) }
            var tracking by remember { mutableStateOf(false) }
            var failure by remember { mutableStateOf<String?>(null) }
            var note by remember { mutableStateOf<String?>(null) }
            var subjectNotice by remember { mutableStateOf<String?>(null) }
            var saved by remember { mutableStateOf(false) }

            FieldListening(identification, running = !videoMode && ready && animals && identification.species && failure == null)
            AndroidView(factory = { ctx ->
                DigiscopingPreview(ctx, choice, raw, optic, compensation, { event ->
                    when (event) {
                        CameraEvent.Ready -> ready = true
                        is CameraEvent.Tracking -> tracking = event.reliable
                        is CameraEvent.Focus -> focus = event.state
                        is CameraEvent.Metering -> readiness = event.state
                        CameraEvent.Merging -> merging = true
                        is CameraEvent.Saved -> {
                            merging = false
                            val series = event.series
                            val review = series.review
                            uris = review.map { it.uri.toString() }
                            wasRaw = raw
                            hasFusion = series.merged != null
                            best = if (series.ranked) series.recommended else -1
                            chosen = when {
                                hasFusion -> 0
                                best >= 0 -> best
                                series.requested == 2 -> review.lastIndex
                                else -> 0
                            }
                            exposureTimes = review.map { it.capturedAt }.toLongArray()
                            val point = position.near(exposureTimes[chosen])
                            latitude = point?.latitude; longitude = point?.longitude
                            kind = EncounterKind.SEEN
                            rankLabel = when {
                                series.requested == 2 && best < 0 -> "Seconda con occhio nitido nel mirino"
                                series.requested == 2 -> "Più nitido sull’occhio"
                                series.frames.size < series.requested -> "${series.frames.size} di ${series.requested} salvate"
                                series.requested == PhotoMode.FUSION.count && !hasFusion ->
                                    if (best >= 0) "Solo originali · più nitido" else "Solo originali"
                                best < 0 && series.requested > 1 -> "Scegli lo scatto"
                                best < 0 -> ""
                                series.subject -> "Più nitido nella zona di misura"
                                else -> "Più nitido al centro"
                            }
                            saved = true
                            note = when {
                                series.requested == 2 -> "Entrambe le foto salvate."
                                Build.VERSION.SDK_INT >= 29 -> "Foto salvata in Immagini/Faunavia."
                                else -> "Foto salvata nella cartella scelta."
                            }
                        }
                        CameraEvent.Missed -> { saved = false; note = "Nessuno scatto · riprova col volume" }
                        CameraEvent.SaveError -> { saved = false; note = "Salvataggio non riuscito. Controlla lo spazio e riprova." }
                        is CameraEvent.Failed -> { failure = event.message; ready = false }
                    }
                }, { state, eye -> shutter = state; eyeWait = eye }, { subjectNotice = it }, { speciesView = it },
                    video = recording.takeIf { videoMode }).also { preview = it; onPreview(it) }
            }, modifier = Modifier.fillMaxSize().testTag("digiscoping-preview"),
                update = {
                    it.setEyePriority(eyePriority)
                    it.setMovementHints(movements)
                    it.setAnimalHints(animals)
                    it.setIdentification(identification.detailed, animals && identification.species, identification.worldwide)
                }, onRelease = { it.dispose() })

            // A listed physical sensor may reject the preview/still combination. Remember only a working choice.
            LaunchedEffect(ready, selected) {
                if (ready && selected == choice.key && preferences.getString("lens", null) != selected) {
                    preferences.edit { putString("lens", choice.key) }
                }
            }
            LaunchedEffect(saved, uris) {
                if (saved) { delay(3000); saved = false; note = null }
            }
            LaunchedEffect(subjectNotice) {
                if (subjectNotice != null) { delay(1800); subjectNotice = null }
            }
            val needsFolder = Build.VERSION.SDK_INT < 29 && folder == null
            val arm = { fromVolume: Boolean ->
                note = null
                saved = false
                preview?.arm(folder?.toUri(), mode, fromVolume)
                Unit
            }
            val videoPress = {
                recording.press(preview, folder?.toUri(), audio, position.near(System.currentTimeMillis()))
            }
            val closeCamera = {
                if (!recording.busy) onClose()
                else if (recording.phase == VideoPhase.RECORDING) videoPress()
            }
            BackHandler(enabled = recording.busy, onBack = closeCamera)
            val volumeAction by rememberUpdatedState {
                if (ready && !needsFolder && failure == null) {
                    if (videoMode) videoPress() else arm(true)
                }
            }
            DisposableEffect(Unit) {
                onVolumeAction { volumeAction() }
                onDispose { onVolumeAction(null) }
            }
            CameraControls(
                video = recording.takeIf { videoMode }, audio = audio,
                onSwitch = {
                    if (!recording.busy && (shutter == ShutterState.READY || shutter == ShutterState.TIMED_OUT)) {
                        identification.stopListening()
                        recording.notice = null
                        videoMode = !videoMode
                    }
                },
                onAudio = {
                    if (audio) withAudio = false
                    else if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) withAudio = true
                    else microphone.launch(Manifest.permission.RECORD_AUDIO)
                },
                optic = optic, readiness = readiness, compensation = compensation,
                onOptic = {
                    optic = it
                    preferences.edit { putBoolean("scope", optic == ScopeOptic.SCOPE) }
                },
                onCompensation = { compensation = it; preview?.compensate(it) },
                eyeWait = eyeWait, movements = movements, onMovements = {
                    movements = !movements
                    preferences.edit { putBoolean("movements", movements) }
                },
                identification = identification, speciesView = speciesView,
                animals = animals, onAnimals = {
                    animals = !animals
                    if (!animals) identification.stopListening()
                    preferences.edit { putBoolean("animals", animals) }
                },
                eyePriority = eyePriority, onEyePriority = {
                    eyePriority = !eyePriority
                    preferences.edit { putBoolean("eyePriority", eyePriority) }
                },
                focus = focus, onFocus = { preview?.toggleFocus() }, mode = mode, merging = merging,
                onMode = { photoMode = photoMode.next() }, position = position,
                review = {
                    val uri = uris.getOrNull(chosen)
                    if (videoMode && lastClip != null && !recording.busy) {
                        val clipId = remember(lastClip.uri) { java.util.UUID.nameUUIDFromBytes(lastClip.uri.toString().toByteArray()).toString() }
                        VideoReview(lastClip, clipKind, destination.action, saveModel.saved == clipId, saveModel.busy,
                            saveModel.error.takeIf { saveModel.lastAttempt == clipId }, onAnalyze = onAnalyze,
                            onKind = { clipKind = it }, onSave = {
                                saveModel.save(app.fieldEncounters, clipId, destination, lastClip.capturedAt,
                                    lastClip.point, clipKind, video = lastClip)
                            })
                    } else if (!videoMode && uri != null && shutter != ShutterState.CAPTURING && shutter != ShutterState.WAITING) {
                        val id = remember(uri) { java.util.UUID.nameUUIDFromBytes(uri.toByteArray()).toString() }
                        CaptureReview(uris, chosen, best, hasFusion, rankLabel, kind, destination.action, saveModel.saved == id,
                            saveModel.busy, saveModel.error.takeIf { saveModel.lastAttempt == id }, onSelect = { chosen = it }, onKind = { kind = it },
                            onAnalyze = onAnalyze,
                            onView = {
                                try {
                                    context.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri.toUri(),
                                        if (wasRaw) "image/x-adobe-dng" else "image/jpeg")
                                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                                } catch (_: android.content.ActivityNotFoundException) { note = "Nessun visualizzatore disponibile." }
                            }, onSave = {
                                val point = latitude?.let { lat -> longitude?.let { lon -> GeoPoint(lat, lon) } }
                                saveModel.save(app.fieldEncounters, id, destination, exposureTimes[chosen], point, kind, uri = uri.toUri())
                            })
                    }
                },
                choices = choices, selected = choice, raw = raw, ready = ready, tracking = tracking, shutter = shutter,
                failure = failure, note = if (videoMode) recording.notice ?: subjectNotice else subjectNotice ?: note, needsFolder = needsFolder,
                onClose = closeCamera, onFormat = { wantRaw = !raw }, onLens = { selected = it.key },
                onFolder = { pickFolder.launch(null) }, onRetry = { attempt++ },
                onShutter = {
                    if (videoMode) videoPress()
                    else if (shutter == ShutterState.WAITING) preview?.stopWaiting()
                    else arm(false)
                }, onForce = { preview?.force() },
            )
        }
        RecognitionDialog(recognition, media)
    }
}
