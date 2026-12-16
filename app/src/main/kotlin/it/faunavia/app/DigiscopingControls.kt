package it.faunavia.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

private val cameraScrim = Color.Black.copy(alpha = 0.78f)
private val cameraAccent = Color(0xFFE0EEAF)
private val recordRed = Color(0xFFFF504E)

@Composable
internal fun CameraClose(onClose: () -> Unit, modifier: Modifier = Modifier) {
    Box(modifier.size(48.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onClose)
        .semantics { contentDescription = "Chiudi fotocamera" }, contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(34.dp).background(cameraScrim, CircleShape).padding(10.dp)) {
            drawLine(Color.White, Offset.Zero, Offset(size.width, size.height), 2.dp.toPx(), StrokeCap.Round)
            drawLine(Color.White, Offset(size.width, 0f), Offset(0f, size.height), 2.dp.toPx(), StrokeCap.Round)
        }
    }
}

@Composable
internal fun CameraControls(
    video: VideoCaptureModel?, audio: Boolean, onSwitch: () -> Unit, onAudio: () -> Unit,
    choices: List<LensChoice>, selected: LensChoice, raw: Boolean, ready: Boolean, tracking: Boolean, shutter: ShutterState,
    failure: String?, note: String?, needsFolder: Boolean,
    optic: ScopeOptic, readiness: ScopeReadiness, compensation: Int, onOptic: (ScopeOptic) -> Unit, onCompensation: (Int) -> Unit,
    eyeWait: EyeWait?, movements: Boolean, onMovements: () -> Unit,
    identification: IdentificationSettings, speciesView: SpeciesView?,
    eyePriority: Boolean, onEyePriority: () -> Unit, animals: Boolean, onAnimals: () -> Unit,
    focus: ScopeFocus, onFocus: () -> Unit, mode: PhotoMode, merging: Boolean,
    onMode: () -> Unit, position: ObserverPosition,
    review: @Composable () -> Unit,
    onClose: () -> Unit, onFormat: () -> Unit, onLens: (LensChoice) -> Unit, onFolder: () -> Unit, onRetry: () -> Unit,
    onShutter: () -> Unit, onForce: () -> Unit,
) {
    val recording = video?.phase == VideoPhase.RECORDING
    val busy = video?.busy == true
    val adjustable = !busy && (shutter == ShutterState.READY || shutter == ShutterState.TIMED_OUT)
    val waiting = shutter == ShutterState.WAITING
    val timedOut = shutter == ShutterState.TIMED_OUT
    val stateLabel = when {
        recording -> if (audio) "Registrazione con audio" else "Registrazione senza audio"
        video?.phase == VideoPhase.STARTING -> "Avvio video…"
        video?.phase == VideoPhase.SAVING -> "Salvataggio video…"
        waiting && eyeWait != null -> "Seconda foto · ${eyeWait.label}"
        timedOut && readiness == ScopeReadiness.FOCUS -> "Fuoco incerto. Regola l’ottica o ritocca il soggetto."
        timedOut && readiness == ScopeReadiness.EXPOSURE -> "Luce ancora in regolazione"
        timedOut -> "Stabilità insufficiente"
        waiting && readiness == ScopeReadiness.FOCUS -> "Attendo la messa a fuoco…"
        waiting && readiness == ScopeReadiness.EXPOSURE -> "Regolo la luce…"
        waiting -> "In attesa di stabilità"
        shutter == ShutterState.CAPTURING -> if (merging) "Fusione in corso…" else "Scatto in corso"
        !ready -> "Apertura del mirino"
        tracking -> "Mirino stabilizzato"
        else -> "Cerco dettagli nell’oculare"
    }
    BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding().padding(8.dp)) {
        val landscape = maxWidth > maxHeight
        if (!busy) CameraClose(onClose, Modifier.align(Alignment.TopStart))
        if (animals && identification.species && ready) {
            SpeciesIndicator(speciesView, identification, position, shutter == ShutterState.READY,
                Modifier.align(Alignment.TopCenter).padding(top = 52.dp, start = 4.dp, end = 4.dp))
        }
        Row(Modifier.align(Alignment.TopCenter).padding(horizontal = 54.dp)
            .horizontalScroll(rememberScrollState()).background(cameraScrim, CircleShape),
            verticalAlignment = Alignment.CenterVertically) {
            val label = when (focus) {
                ScopeFocus.UNAVAILABLE -> "AF n/d"
                ScopeFocus.AUTO -> "Blocca AF"
                ScopeFocus.SEEKING -> "Cerco fuoco…"
                ScopeFocus.LOCKED -> "AF bloccato"
                ScopeFocus.MISSED -> "Riprova AF"
            }
            if (video?.phase == VideoPhase.RECORDING) VideoTimer(video.startedAt)
            CameraChip(label, (adjustable || recording) && ready && focus != ScopeFocus.UNAVAILABLE, onFocus)
            if (!raw && video == null) CameraChip(mode.label, adjustable, onMode)
            if (!busy) CameraChip(position.label, !position.granted, position.request)
        }
        val format = when {
            video != null -> if (audio) "Mic sì" else "Mic no"
            raw -> "RAW"
            else -> "JPEG"
        }
        val highlighted = raw || video != null && audio
        Box(Modifier.align(Alignment.TopEnd).heightIn(min = 48.dp).widthIn(min = 52.dp).clip(CircleShape)
            .clickable(enabled = adjustable && (video != null || selected.supportsRaw), role = Role.Button,
                onClick = if (video != null) onAudio else onFormat)
            .semantics { contentDescription = when {
                busy -> if (audio) "Audio attivo" else "Audio disattivato"
                video != null && audio -> "Audio attivo, disattiva microfono"
                video != null -> "Video senza audio, attiva microfono"
                raw -> "RAW attivo, passa a JPEG"
                selected.supportsRaw -> "JPEG, attiva RAW"
                else -> "JPEG, RAW non disponibile per questa scelta"
            } }.testTag(if (video == null) "digiscoping-format" else "video-audio"), contentAlignment = Alignment.Center) {
            Text(format, Modifier.background(if (highlighted) cameraAccent else cameraScrim, CircleShape)
                .padding(horizontal = 9.dp, vertical = 5.dp), color = if (highlighted) Color.Black else Color.White,
                style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
        }
        val shutterSize = 72.dp
        Column(Modifier.align(Alignment.BottomCenter)
            .padding(start = if (landscape) shutterSize else 0.dp, end = if (landscape) shutterSize else 0.dp,
                bottom = if (landscape) 0.dp else shutterSize + 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val message = when {
                failure != null -> failure
                needsFolder -> if (video == null) "Scegli dove salvare le foto." else "Scegli dove salvare i video."
                busy && !recording -> stateLabel
                waiting || timedOut || shutter == ShutterState.CAPTURING -> stateLabel
                note != null -> note
                focus == ScopeFocus.MISSED -> "Regola la ghiera e tocca un dettaglio con più contrasto."
                else -> null
            }
            if (message != null) {
                Column(Modifier.widthIn(max = 300.dp).background(cameraScrim, RoundedCornerShape(14.dp))
                    .padding(horizontal = 12.dp, vertical = 5.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(message, Modifier.testTag("digiscoping-status").semantics { liveRegion = LiveRegionMode.Polite },
                        color = Color.White, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
                    val action = when {
                        failure != null -> "Riprova" to onRetry
                        needsFolder -> "Scegli cartella" to onFolder
                        timedOut && eyeWait == null -> "Scatta subito" to onForce
                        else -> null
                    }
                    if (action != null) Box(Modifier.heightIn(min = 48.dp).clickable(role = Role.Button, onClick = action.second)
                        .padding(horizontal = 12.dp), contentAlignment = Alignment.Center) {
                        Text(action.first, color = cameraAccent, style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
            review()
            if (!busy) LensStrip(choices, selected, adjustable, onLens)
        }
        if (!busy) OpticMenu(optic, selected.lens, compensation, adjustable && ready, eyePriority, onEyePriority, animals, onAnimals, movements, onMovements,
            video != null,
            identification, onOptic, onCompensation,
            Modifier.align(if (landscape) Alignment.CenterStart else Alignment.BottomStart)
                .widthIn(max = if (landscape) 104.dp else ((maxWidth - shutterSize) / 2 - 4.dp).coerceAtLeast(0.dp)))
        if (!busy) {
            Box(Modifier.align(Alignment.BottomEnd).widthIn(max = ((maxWidth - shutterSize) / 2 - 4.dp).coerceAtLeast(0.dp))
                .heightIn(min = 52.dp).clip(CircleShape).clickable(enabled = adjustable, role = Role.Button, onClick = onSwitch)
                .testTag("capture-switch"), contentAlignment = Alignment.Center) {
                Row(Modifier.background(cameraScrim, CircleShape).padding(horizontal = 14.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Spacer(Modifier.size(10.dp).background(if (video == null) recordRed else Color.White, CircleShape))
                    Text(if (video == null) "Video" else "Foto", color = Color.White, style = MaterialTheme.typography.labelLarge)
                }
            }
        }
        val enabled = ready && !needsFolder && failure == null && shutter != ShutterState.CAPTURING && (!busy || recording)
        val actionName = when {
            recording -> "Ferma video"
            video != null -> "Registra video"
            waiting && eyeWait != null -> "Annulla solo la seconda foto"
            waiting -> "Annulla attesa"
            timedOut -> "Riprova lo scatto assistito"
            else -> "Scatta quando è ferma"
        }
        Box(Modifier.align(if (landscape) Alignment.CenterEnd else Alignment.BottomCenter)
            .padding(end = if (landscape) 8.dp else 0.dp, bottom = if (landscape) 0.dp else 4.dp)
            .size(shutterSize).clip(CircleShape).background(cameraScrim)
            .clickable(enabled = enabled, role = Role.Button, onClick = onShutter)
            .semantics { contentDescription = actionName; stateDescription = stateLabel }.testTag("digiscoping-shutter"),
            contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize().padding(3.dp)) {
                val color = if (enabled) Color.White else Color.Gray
                val stroke = 2.dp.toPx()
                drawCircle(if (tracking || waiting) cameraAccent else color, size.minDimension / 2 - stroke / 2, style = Stroke(stroke))
                if (!waiting && !recording) drawCircle(if (enabled && video != null) recordRed else color,
                    size.minDimension / 2 - 5.dp.toPx())
            }
            if (recording) Spacer(Modifier.size(26.dp).background(recordRed, RoundedCornerShape(5.dp)))
            if (waiting) Spacer(Modifier.size(23.dp).background(cameraAccent, RoundedCornerShape(5.dp)))
        }
    }
}

@Composable
private fun OpticMenu(optic: ScopeOptic, lens: DigiscopingLens, steps: Int, enabled: Boolean,
    eyePriority: Boolean, onEyePriority: () -> Unit, animals: Boolean, onAnimals: () -> Unit,
    movements: Boolean, onMovements: () -> Unit, video: Boolean, identification: IdentificationSettings,
    onOptic: (ScopeOptic) -> Unit, onCompensation: (Int) -> Unit, modifier: Modifier) {
    var open by remember { mutableStateOf(false) }
    val range = lens.compensation
    val adjustable = range != null && range.lower < range.upper && lens.evStep.isFinite() && lens.evStep > 0f
    val light = if (steps == 0) "Luce auto" else String.format(java.util.Locale.ITALIAN, "%+.2f EV", steps * lens.evStep)
    Box(modifier) {
        Column(Modifier.clip(RoundedCornerShape(14.dp)).background(cameraScrim)
            .clickable(enabled = enabled, role = Role.Button) { open = true }.testTag("digiscoping-optic")
            .heightIn(min = 52.dp).padding(horizontal = 6.dp, vertical = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Text(optic.label, color = cameraAccent, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
            Text("$light ▾", color = Color.White, style = MaterialTheme.typography.labelSmall)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            ScopeOptic.entries.forEach { option ->
                DropdownMenuItem(text = {
                    Column {
                        Text(option.label, fontWeight = FontWeight.Bold)
                        Text(if (option == ScopeOptic.SCOPE) "Tocca per fissare il fuoco. Rifinisci con la ghiera."
                            else "Centra il soggetto oppure tocca un dettaglio per seguirlo.",
                            style = MaterialTheme.typography.bodySmall)
                    }
                }, onClick = { open = false; onOptic(option) },
                    modifier = Modifier.widthIn(max = 276.dp).semantics { selected = optic == option })
            }
            DropdownMenuItem(
                text = {
                    Column {
                        Text("Priorità occhio")
                        Text(if (video) "Indica l’occhio nel mirino" else "Volume subito · in ×1 o RAW\nseconda se nitida e stabile",
                            style = MaterialTheme.typography.bodySmall)
                    }
                },
                trailingIcon = { androidx.compose.material3.Switch(checked = eyePriority, onCheckedChange = null) },
                onClick = onEyePriority,
                modifier = Modifier.semantics { selected = eyePriority }.testTag("digiscoping-eye"),
            )
            DropdownMenuItem(
                text = {
                    Column {
                        Text("Segnala movimenti")
                        Text("Cerchio ambra · memoria di 2,5 s", style = MaterialTheme.typography.bodySmall)
                    }
                },
                trailingIcon = { androidx.compose.material3.Switch(checked = movements, onCheckedChange = null) },
                onClick = onMovements,
                modifier = Modifier.semantics { selected = movements }.testTag("digiscoping-movements"),
            )
            DropdownMenuItem(
                text = {
                    Column {
                        Text("Cerca animali")
                        Text("Angoli ambra · possibile sagoma\nanche da ferma", style = MaterialTheme.typography.bodySmall)
                    }
                },
                trailingIcon = { androidx.compose.material3.Switch(checked = animals, onCheckedChange = null) },
                onClick = onAnimals,
                modifier = Modifier.semantics { selected = animals }.testTag("digiscoping-animals"),
            )
            if (animals) IdentificationOptions(identification, close = { open = false }, allowListening = !video)
            if (adjustable) {
                Text("Luminosità · $light", Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.labelLarge)
                Row(Modifier.padding(horizontal = 8.dp), horizontalArrangement = Arrangement.SpaceEvenly) {
                    TextButton(onClick = { onCompensation(steps - 1) }, enabled = steps > range.lower) { Text("Più scura") }
                    TextButton(onClick = { onCompensation(0) }, enabled = steps != 0) { Text("Auto") }
                    TextButton(onClick = { onCompensation(steps + 1) }, enabled = steps < range.upper) { Text("Più chiara") }
                }
            }
        }
    }
}

@Composable
private fun LensStrip(choices: List<LensChoice>, selected: LensChoice, enabled: Boolean, onLens: (LensChoice) -> Unit) {
    Row(Modifier.clip(CircleShape).background(cameraScrim).horizontalScroll(rememberScrollState()).selectableGroup()
        .testTag("digiscoping-lenses"), verticalAlignment = Alignment.CenterVertically) {
        for (choice in choices) key(choice.key) {
            val active = choice.key == selected.key
            val bringIntoView = remember { BringIntoViewRequester() }
            LaunchedEffect(active) { if (active) bringIntoView.bringIntoView() }
            Box(Modifier.bringIntoViewRequester(bringIntoView).heightIn(min = 48.dp).widthIn(min = 48.dp)
                .selectable(selected = active, enabled = enabled, role = Role.RadioButton, onClick = { onLens(choice) })
                .semantics { contentDescription = choice.description }.testTag("lens-${choice.key}")
                .padding(horizontal = 3.dp), contentAlignment = Alignment.Center) {
                Text(choice.label, Modifier.background(if (active) cameraAccent else Color.Transparent, CircleShape)
                    .padding(horizontal = 10.dp, vertical = 4.dp), color = if (active) Color.Black else Color.White,
                    style = MaterialTheme.typography.labelLarge, fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
                    maxLines = 1)
            }
        }
    }
}

@Composable
private fun CameraChip(label: String, enabled: Boolean, onClick: () -> Unit) {
    Box(Modifier.heightIn(min = 44.dp).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
        .padding(horizontal = 9.dp), contentAlignment = Alignment.Center) {
        Text(label, color = if (enabled) cameraAccent else Color.LightGray, style = MaterialTheme.typography.labelMedium)
    }
}

@Composable
internal fun CaptureReview(uris: List<String>, chosen: Int, best: Int, hasFusion: Boolean, rankLabel: String,
    kind: it.faunavia.local.EncounterKind, action: String, saved: Boolean, busy: Boolean, error: String?,
    onSelect: (Int) -> Unit, onKind: (it.faunavia.local.EncounterKind) -> Unit, onView: () -> Unit, onSave: () -> Unit,
    canAttach: Boolean = true, onAnalyze: (() -> Unit)? = null) {
    Column(Modifier.background(cameraScrim, RoundedCornerShape(14.dp)).padding(horizontal = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        if (rankLabel.isNotEmpty()) Text(if (best >= 0) "$rankLabel · ${best + 1}" else rankLabel,
            color = Color.White, style = MaterialTheme.typography.labelSmall)
        Row(Modifier.horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
            if (uris.size > 1) uris.indices.forEach { index ->
                val label = when {
                    !hasFusion -> (index + 1).toString()
                    index == 0 -> "Fusione"
                    else -> index.toString()
                }
                CameraChip(if (index == chosen) "● $label" else label, !busy) { onSelect(index) }
            }
            CameraChip("Apri", !busy, onView)
            if (saved && onAnalyze != null) CameraChip("Analizza", !busy, onAnalyze)
            var showKinds by remember { mutableStateOf(false) }
            if (canAttach) Box {
                CameraChip(kind.label, !busy && !saved) { showKinds = true }
                androidx.compose.material3.DropdownMenu(showKinds, onDismissRequest = { showKinds = false }) {
                    it.faunavia.local.EncounterKind.entries.forEach { item ->
                        androidx.compose.material3.DropdownMenuItem(text = { Text(item.label) },
                            onClick = { onKind(item); showKinds = false })
                    }
                }
            }
            if (canAttach) CameraChip(if (saved) "Salvato ✓" else if (busy) "Salvataggio…" else action, !busy && !saved, onSave)
        }
        error?.let { Text(it, color = Color.White, style = MaterialTheme.typography.labelSmall) }
    }
}

@Composable
private fun VideoTimer(startedAt: Long) {
    val elapsed by produceState(0L, startedAt) {
        while (true) {
            value = android.os.SystemClock.elapsedRealtime() - startedAt
            kotlinx.coroutines.delay(1000 - value.coerceAtLeast(0) % 1000)
        }
    }
    Row(Modifier.padding(start = 12.dp, end = 4.dp).testTag("video-timer"), verticalAlignment = Alignment.CenterVertically) {
        Spacer(Modifier.size(9.dp).background(recordRed, CircleShape))
        Text(recordingTime(elapsed), Modifier.padding(start = 6.dp), color = Color.White,
            style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
    }
}

@Composable
internal fun VideoReview(clip: RecordedClip, kind: it.faunavia.local.EncounterKind, action: String, saved: Boolean,
    busy: Boolean, error: String?, onAnalyze: (() -> Unit)?, onKind: (it.faunavia.local.EncounterKind) -> Unit, onSave: () -> Unit) {
    var playing by remember(clip.uri) { mutableStateOf(false) }
    val canAttach = clip.bytes <= it.faunavia.domain.MAX_MEMORY_VIDEO_BYTES
    val label = if (canAttach) "Video · ${recordingTime(clip.durationMs)}" else "Oltre 100 MB · ritaglia da Foto e video"
    Box(Modifier.testTag("video-review")) {
        CaptureReview(listOf(clip.uri.toString()), 0, -1, false, label, kind, action, saved, busy, error,
            onSelect = {}, onKind = onKind, onView = { playing = true }, onSave = onSave, canAttach = canAttach, onAnalyze = onAnalyze)
    }
    if (playing) androidx.compose.ui.window.Dialog(onDismissRequest = { playing = false }) {
        androidx.compose.material3.Card {
            Column(Modifier.padding(12.dp)) {
                VideoPreview(clip.uri, it.faunavia.domain.VideoTrim(0, clip.durationMs))
                TextButton(onClick = { playing = false }) { Text("Chiudi video") }
            }
        }
    }
}
