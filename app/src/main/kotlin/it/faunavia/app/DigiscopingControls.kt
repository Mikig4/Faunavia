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
import androidx.compose.material3.MaterialTheme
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
    choices: List<LensChoice>, selected: LensChoice, raw: Boolean, ready: Boolean, tracking: Boolean, shutter: ShutterState,
    failure: String?, note: String?, needsFolder: Boolean,
    onClose: () -> Unit, onFormat: () -> Unit, onLens: (LensChoice) -> Unit, onFolder: () -> Unit, onRetry: () -> Unit,
    onShutter: () -> Unit, onForce: () -> Unit,
) {
    val adjustable = shutter == ShutterState.READY || shutter == ShutterState.TIMED_OUT
    val waiting = shutter == ShutterState.WAITING
    val timedOut = shutter == ShutterState.TIMED_OUT
    val stateLabel = when {
        waiting -> "In attesa di stabilità"
        timedOut -> "Stabilità insufficiente"
        shutter == ShutterState.CAPTURING -> "Scatto in corso"
        !ready -> "Apertura del mirino"
        tracking -> "Mirino stabilizzato"
        else -> "Cerco dettagli nell’oculare"
    }
    BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding().padding(8.dp)) {
        val landscape = maxWidth > maxHeight
        CameraClose(onClose, Modifier.align(Alignment.TopStart))
        val format = if (raw) "RAW" else "JPEG"
        Box(Modifier.align(Alignment.TopEnd).heightIn(min = 48.dp).widthIn(min = 52.dp).clip(CircleShape)
            .clickable(enabled = adjustable && selected.supportsRaw, role = Role.Button, onClick = onFormat)
            .semantics { contentDescription = when {
                raw -> "RAW attivo, passa a JPEG"
                selected.supportsRaw -> "JPEG, attiva RAW"
                else -> "JPEG, RAW non disponibile per questa scelta"
            } }.testTag("digiscoping-format"), contentAlignment = Alignment.Center) {
            Text(format, Modifier.background(if (raw) cameraAccent else cameraScrim, CircleShape)
                .padding(horizontal = 12.dp, vertical = 5.dp), color = if (raw) Color.Black else Color.White,
                style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
        }
        val shutterSize = 72.dp
        Column(Modifier.align(Alignment.BottomCenter)
            .padding(start = if (landscape) shutterSize else 0.dp, end = if (landscape) shutterSize else 0.dp,
                bottom = if (landscape) 0.dp else shutterSize + 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val message = when {
                failure != null -> failure
                needsFolder -> "Scegli dove salvare le foto."
                waiting || timedOut || shutter == ShutterState.CAPTURING -> stateLabel
                else -> note
            }
            if (message != null) {
                Column(Modifier.widthIn(max = 300.dp).background(cameraScrim, RoundedCornerShape(14.dp))
                    .padding(horizontal = 12.dp, vertical = 5.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(message, Modifier.testTag("digiscoping-status").semantics { liveRegion = LiveRegionMode.Polite },
                        color = Color.White, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
                    val action = when {
                        failure != null -> "Riprova" to onRetry
                        needsFolder -> "Scegli cartella" to onFolder
                        timedOut -> "Scatta subito" to onForce
                        else -> null
                    }
                    if (action != null) Box(Modifier.heightIn(min = 48.dp).clickable(role = Role.Button, onClick = action.second)
                        .padding(horizontal = 12.dp), contentAlignment = Alignment.Center) {
                        Text(action.first, color = cameraAccent, style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
            LensStrip(choices, selected, adjustable, onLens)
        }
        val enabled = ready && !needsFolder && failure == null && shutter != ShutterState.CAPTURING
        val actionName = when {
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
                if (!waiting) drawCircle(color, size.minDimension / 2 - 5.dp.toPx())
            }
            if (waiting) Spacer(Modifier.size(23.dp).background(cameraAccent, RoundedCornerShape(5.dp)))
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
