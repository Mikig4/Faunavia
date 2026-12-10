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
import androidx.core.net.toUri
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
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
                    if (allowed) DigiscopingScreen(foreground, generation, onPreview = { live = it },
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
internal fun DigiscopingButton(enabled: Boolean = true, onOpened: () -> Unit = {}) {
    val context = LocalContext.current
    OutlinedButton(onClick = {
        context.startActivity(Intent(context, DigiscopingActivity::class.java))
        onOpened()
    }, enabled = enabled, modifier = Modifier.testTag("digiscoping")) { Text("Digiscoping") }
}

@Composable
private fun DigiscopingScreen(foreground: Boolean, generation: Int, onPreview: (DigiscopingPreview) -> Unit,
    onVolumeAction: ((() -> Unit)?) -> Unit, onClose: () -> Unit) {
    val context = LocalContext.current
    var attempt by remember { mutableIntStateOf(0) }
    var selected by rememberSaveable { mutableStateOf("") }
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
    val choice = choices.find { it.key == selected }
        ?: choices.find { it.lens === lenses?.firstOrNull() && it.zoom == 1f }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (choice == null) {
            Column(Modifier.align(Alignment.Center).safeDrawingPadding().padding(16.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text(if (lenses == null) "Ricerca degli obiettivi…" else "Nessuna fotocamera posteriore disponibile.", color = Color.White)
                if (lenses != null) OutlinedButton(onClick = { attempt++ }) { Text("Riprova", color = Color.White) }
            }
            CameraClose(onClose, Modifier.safeDrawingPadding().padding(8.dp))
        } else if (foreground) key(choice.key, wantRaw, attempt, generation) {
            val raw = wantRaw && choice.supportsRaw
            var preview by remember { mutableStateOf<DigiscopingPreview?>(null) }
            var shutter by remember { mutableStateOf(ShutterState.READY) }
            var ready by remember { mutableStateOf(false) }
            var tracking by remember { mutableStateOf(false) }
            var failure by remember { mutableStateOf<String?>(null) }
            var note by remember { mutableStateOf<String?>(null) }
            var subjectNotice by remember { mutableStateOf<String?>(null) }
            var saved by remember { mutableStateOf(false) }

            AndroidView(factory = { ctx ->
                DigiscopingPreview(ctx, choice, raw, { event ->
                    when (event) {
                        CameraEvent.Ready -> ready = true
                        is CameraEvent.Tracking -> tracking = event.reliable
                        CameraEvent.Saved -> {
                            saved = true
                            note = if (Build.VERSION.SDK_INT >= 29) "Foto salvata in Immagini/Faunavia." else "Foto salvata nella cartella scelta."
                        }
                        CameraEvent.SaveError -> { saved = false; note = "Salvataggio non riuscito. Controlla lo spazio e riprova." }
                        is CameraEvent.Failed -> { failure = event.message; ready = false }
                    }
                }, { shutter = it }, { subjectNotice = it }).also { preview = it; onPreview(it) }
            }, modifier = Modifier.fillMaxSize().testTag("digiscoping-preview"), onRelease = { it.dispose() })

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
                preview?.arm(folder?.toUri())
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
