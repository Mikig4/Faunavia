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
                        onPreview = { live = it },
                        onVolumeAction = { volumeShutter = it; heldVolumeKey = null }, onClose = ::finish)
                    else Column(Modifier.safeDrawingPadding().padding(20.dp),
                        verticalArrangement = Arrangement.Center) {
                        Text("Digiscoping", style = MaterialTheme.typography.headlineSmall)
                        Text("Consenti l’accesso alla fotocamera per aprire il mirino e scattare attraverso il binocolo.")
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
        if (event.repeatCount == 0 && heldVolumeKey == null) heldVolumeKey = keyCode
        return true
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (!isVolumeShutterKey(keyCode)) return super.onKeyUp(keyCode, event)
        if (heldVolumeKey == keyCode) {
            heldVolumeKey = null
            if (!event.isCanceled) volumeShutter?.invoke()
        }
        return true
    }
}

@Composable
internal fun DigiscopingButton(enabled: Boolean = true, asRow: Boolean = false,
    destination: FieldDestination = FieldDestination(null, null, null), onReturn: () -> Unit = {}, onOpened: () -> Unit = {}) {
    val context = LocalContext.current
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { onReturn() }
    val open = {
        val intent = Intent(context, DigiscopingActivity::class.java).apply {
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
    onVolumeAction: ((() -> Unit)?) -> Unit, onClose: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as FaunaviaApplication
    val position = rememberObserverPosition()
    val saveModel = viewModel<EncounterSaveModel>()
    val preferences = remember { context.getSharedPreferences("digiscoping", Context.MODE_PRIVATE) }
    var optic by rememberSaveable { mutableStateOf(
        if (preferences.getBoolean("scope", false)) ScopeOptic.SCOPE else ScopeOptic.BINOCULARS) }
    var burst by rememberSaveable { mutableStateOf(false) }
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
        } else if (foreground) key(choice.key, wantRaw, optic, attempt, generation) {
            val raw = wantRaw && choice.supportsRaw
            var compensation by rememberSaveable { mutableIntStateOf(0) }
            var readiness by remember { mutableStateOf(ScopeReadiness.READY) }
            var preview by remember { mutableStateOf<DigiscopingPreview?>(null) }
            var shutter by remember { mutableStateOf(ShutterState.READY) }
            var ready by remember { mutableStateOf(false) }
            var focus by remember { mutableStateOf(ScopeFocus.UNAVAILABLE) }
            var tracking by remember { mutableStateOf(false) }
            var failure by remember { mutableStateOf<String?>(null) }
            var note by remember { mutableStateOf<String?>(null) }
            var subjectNotice by remember { mutableStateOf<String?>(null) }
            var saved by remember { mutableStateOf(false) }

            AndroidView(factory = { ctx ->
                DigiscopingPreview(ctx, choice, raw, optic, compensation, { event ->
                    when (event) {
                        CameraEvent.Ready -> ready = true
                        is CameraEvent.Tracking -> tracking = event.reliable
                        is CameraEvent.Focus -> focus = event.state
                        is CameraEvent.Metering -> readiness = event.state
                        is CameraEvent.Saved -> {
                            val series = event.series
                            uris = series.frames.map { it.uri.toString() }
                            wasRaw = raw
                            best = if (series.frames.size > 1 && series.frames.all { it.sharpness != null }) series.recommended else -1
                            chosen = best.coerceAtLeast(0)
                            exposureTimes = series.frames.map { it.capturedAt }.toLongArray()
                            val point = position.near(exposureTimes[chosen])
                            latitude = point?.latitude; longitude = point?.longitude
                            kind = EncounterKind.SEEN
                            rankLabel = when {
                                series.frames.size < series.requested -> "${series.frames.size} di ${series.requested} salvate"
                                best < 0 && series.requested > 1 -> "Scegli lo scatto"
                                best < 0 -> ""
                                series.subject -> "Più nitido nella zona di misura"
                                else -> "Più nitido al centro"
                            }
                            saved = true
                            note = if (Build.VERSION.SDK_INT >= 29) "Foto salvata in Immagini/Faunavia." else "Foto salvata nella cartella scelta."
                        }
                        CameraEvent.SaveError -> { saved = false; note = "Salvataggio non riuscito. Controlla lo spazio e riprova." }
                        is CameraEvent.Failed -> { failure = event.message; ready = false }
                    }
                }, { shutter = it }, { subjectNotice = it }).also { preview = it; onPreview(it) }
            }, modifier = Modifier.fillMaxSize().testTag("digiscoping-preview"), onRelease = { it.dispose() })

            // A listed physical sensor may reject the preview/still combination. Remember only a working choice.
            LaunchedEffect(ready, selected) {
                if (ready && selected == choice.key && preferences.getString("lens", null) != selected) {
                    preferences.edit { putString("lens", choice.key) }
                }
            }
            LaunchedEffect(saved) {
                if (saved) { delay(3000); saved = false; note = null }
            }
            LaunchedEffect(subjectNotice) {
                if (subjectNotice != null) { delay(1800); subjectNotice = null }
            }
            val needsFolder = Build.VERSION.SDK_INT < 29 && folder == null
            val arm = {
                note = null
                saved = false
                preview?.arm(folder?.toUri(), burst && !raw)
                Unit
            }
            val volumeAction by rememberUpdatedState {
                if (ready && !needsFolder && failure == null) {
                    when (shutter) {
                        ShutterState.READY -> arm()
                        ShutterState.TIMED_OUT -> preview?.force()
                        else -> Unit
                    }
                }
            }
            DisposableEffect(Unit) {
                onVolumeAction { volumeAction() }
                onDispose { onVolumeAction(null) }
            }
            CameraControls(
                optic = optic, readiness = readiness, compensation = compensation,
                onOptic = {
                    optic = it
                    preferences.edit { putBoolean("scope", optic == ScopeOptic.SCOPE) }
                },
                onCompensation = { compensation = it; preview?.compensate(it) },
                focus = focus, onFocus = { preview?.toggleFocus() }, burst = burst && !raw,
                onBurst = { burst = !burst }, position = position,
                review = {
                    val uri = uris.getOrNull(chosen)
                    if (uri != null && shutter != ShutterState.CAPTURING && shutter != ShutterState.WAITING) {
                        val id = remember(uri) { java.util.UUID.nameUUIDFromBytes(uri.toByteArray()).toString() }
                        CaptureReview(uris, chosen, best, rankLabel, kind, destination.action, saveModel.saved == id,
                            saveModel.busy, saveModel.error, onSelect = { chosen = it }, onKind = { kind = it },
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
                failure = failure, note = subjectNotice ?: note, needsFolder = needsFolder,
                onClose = onClose, onFormat = { wantRaw = !raw }, onLens = { selected = it.key },
                onFolder = { pickFolder.launch(null) }, onRetry = { attempt++ },
                onShutter = {
                    if (shutter == ShutterState.WAITING) preview?.stopWaiting()
                    else arm()
                }, onForce = { preview?.force() },
            )
        }
    }
}
