package it.faunavia.app

import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.AudioDeviceInfo
import android.os.SystemClock
import android.view.HapticFeedbackConstants
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

internal data class CallHint(val species: CallGuess, val repeated: Boolean, val ageSeconds: Int)

/** A single sound can appear in three overlapping windows. Only disjoint windows count as a repeat. */
internal class CallHistory {
    private data class Hit(var first: Long, var last: Long, var guess: CallGuess, var repeated: Boolean)
    private val hits = mutableMapOf<String, Hit>()
    private var lastEnd = 0L
    private var alertedAt = -60L * CallBuffer.RATE
    private val alerted = mutableSetOf<String>()
    var alert = false
        private set

    fun update(end: Long, guesses: List<CallGuess>): List<CallHint> {
        alert = false
        if (end <= lastEnd) return emptyList()
        lastEnd = end
        hits.entries.removeAll { end - it.value.last >= 7L * CallBuffer.RATE }
        alerted.retainAll(hits.keys)
        for (guess in guesses) {
            if (!guess.distinct && guess.score !in .32f..1f) continue
            val hit = hits.getOrPut(guess.scientific) { Hit(end, end, guess, false) }
            if (end - hit.first >= FieldCallClassifier.SAMPLES) hit.repeated = true
            hit.guess = guess
            hit.last = end
            if (hit.repeated && guess.score >= .55f && end - alertedAt >= 8L * CallBuffer.RATE &&
                alerted.add(guess.scientific)) {
                alert = true
                alertedAt = end
            }
        }
        return hits.values.asSequence().filter { it.repeated || it.guess.distinct }
            .sortedWith(compareByDescending<Hit> { it.last }.thenByDescending { it.repeated }.thenByDescending { it.guess.score })
            .take(3).map { CallHint(it.guess, it.repeated, ((end - it.last) / CallBuffer.RATE).toInt()) }.toList()
    }
}

// One model at a time even when the dialog is rapidly closed and reopened.
internal val callDispatcher = Dispatchers.Default.limitedParallelism(1)

@Composable
internal fun FieldCallMonitor(buffer: CallBuffer, input: CallInput?, onCalls: (List<RecentCall>) -> Unit) {
    val publish by rememberUpdatedState(onCalls)
    val context = LocalContext.current.applicationContext
    val view = LocalView.current
    var vibrate by rememberSaveable { mutableStateOf(false) }
    var hints by remember(buffer) { mutableStateOf<List<CallHint>>(emptyList()) }
    var message by remember(buffer) { mutableStateOf("Ascolto i primi 3 secondi…") }
    var sweep by remember(buffer) { mutableStateOf<CallSweep?>(null) }
    LaunchedEffect(input) { sweep?.stop("Ingresso audio cambiato. Ripeti la ricerca.") }
    LaunchedEffect(buffer) {
        try {
            withContext(callDispatcher) {
                val history = CallHistory()
                FieldCallClassifier(context.assets).use { classifier ->
                    val overlap = CallOverlap(classifier::classify)
                    var end = 0L
                    while (isActive) {
                        val window = buffer.latest(FieldCallClassifier.SAMPLES, end)
                        if (window == null) { delay(180); continue }
                        end = window.end
                        val capturedAt = window.endMs ?: SystemClock.elapsedRealtime()
                        val guesses = overlap.analyze(window.pcm, capturedAt)
                        val result = history.update(end, guesses)
                        val scan = sweep
                        val contrast = scan?.let { callContrast(it.target.scientific, guesses, window.pcm) }
                        ensureActive()
                        withContext(Dispatchers.Main) {
                            hints = result
                            publish(timedCalls(result, capturedAt))
                            message = "Nessun richiamo riconosciuto"
                            if (scan != null && scan === sweep)
                                scan.listen(end, window.endMs, contrast, SystemClock.elapsedRealtime())
                            // Vibration produces a loud local transient during a measurement.
                            if (sweep == null && vibrate && history.alert)
                                view.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                        }
                    }
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            sweep = null
            hints = emptyList()
            message = "Identificazione non disponibile. Puoi salvare l’audio."
        } catch (_: LinkageError) {
            sweep = null
            hints = emptyList()
            message = "Identificazione non disponibile su questo telefono."
        }
    }
    LevelHistory(buffer)
    Column(Modifier.fillMaxWidth().testTag("call-monitor"), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        val source = when (input?.type) {
            AudioDeviceInfo.TYPE_BUILTIN_MIC -> "Microfono interno"
            AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_USB_DEVICE, AudioDeviceInfo.TYPE_USB_ACCESSORY -> "Microfono USB"
            AudioDeviceInfo.TYPE_WIRED_HEADSET -> "Microfono auricolari"
            AudioDeviceInfo.TYPE_BLUETOOTH_SCO -> "Microfono Bluetooth"
            else -> "Ingresso Android"
        }
        Text("$source · mono", Modifier.testTag("call-input"), style = MaterialTheme.typography.labelSmall)
        CallSearch(hints, message, sweep, onPick = { target ->
            sweep = target?.let { CallSweep(it, SystemClock.elapsedRealtime()) }
        })
        if (sweep == null) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("Vibra per richiami ripetuti", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                Switch(checked = vibrate, onCheckedChange = { vibrate = it }, modifier = Modifier.testTag("call-vibration"))
            }
        }
        Text(androidx.compose.ui.res.stringResource(R.string.birdnet_credit), style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
internal fun CallSearch(hints: List<CallHint>, message: String, sweep: CallSweep?, onPick: (CallGuess?) -> Unit) {
    if (sweep != null) {
        CallGuidance(sweep, onPick)
        return
    }
    if (hints.isEmpty()) {
        Text(message, style = MaterialTheme.typography.bodyMedium)
        return
    }
    Text("Specie possibili · da verificare", style = MaterialTheme.typography.labelLarge)
    Text("Punta il dorso verso il canto e premi Cerca per confrontare tre direzioni.",
        style = MaterialTheme.typography.bodySmall)
    hints.forEach { hint ->
        val age = if (hint.ageSeconds == 0) "ora" else "${hint.ageSeconds} s fa"
        val label = when {
            hint.species.background -> "possibile sottofondo · $age"
            hint.repeated -> "ripetuto · $age"
            else -> age
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("${hint.species.name} · $label", style = MaterialTheme.typography.titleSmall,
                    color = if (hint.ageSeconds == 0) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
                Text(hint.species.scientific, style = MaterialTheme.typography.bodySmall)
            }
            TextButton(onClick = { onPick(hint.species) }) { Text("Cerca") }
        }
    }
}

@Composable
private fun CallGuidance(scan: CallSweep, onPick: (CallGuess?) -> Unit) {
    val context = LocalContext.current
    val view = LocalView.current
    var guidance by remember(scan) { mutableStateOf("Tieni il telefono verticale, dorso verso il canto.") }
    var stopped by remember(scan) { mutableStateOf(false) }
    if (!stopped) DisposableEffect(scan, context, view) {
        val previous = view.keepScreenOn
        view.keepScreenOn = true
        val manager = context.getSystemService(SensorManager::class.java)
        val sensor = manager?.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR)
        val listener = object : SensorEventListener {
            private val rotation = FloatArray(9)
            override fun onSensorChanged(event: SensorEvent) {
                SensorManager.getRotationMatrixFromVector(rotation, event.values)
                scan.pose(event.timestamp / 1_000_000, callHeading(rotation))
            }
            override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) = Unit
        }
        if (manager == null || sensor == null || !manager.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_UI)) {
            scan.stop("Sensore di rotazione non disponibile.")
        }
        onDispose {
            manager?.unregisterListener(listener)
            view.keepScreenOn = previous
        }
    }
    LaunchedEffect(scan) {
        while (isActive) {
            guidance = scan.guidance(SystemClock.elapsedRealtime())
            stopped = scan.stopped != null
            if (stopped) break
            delay(120)
        }
    }
    Text("Cerca ${scan.target.name} · sperimentale", style = MaterialTheme.typography.titleSmall)
    Text(guidance, Modifier.testTag("call-guidance"), color = MaterialTheme.colorScheme.primary)
    if (!stopped) Text("Tre settori, andata e ritorno. Tieni il telefono verticale. Se usi un microfono esterno, ruotalo insieme al telefono.",
        style = MaterialTheme.typography.bodySmall)
    Row {
        TextButton(onClick = { onPick(scan.target) }) { Text("Ricomincia") }
        TextButton(onClick = { onPick(null) }) { Text("Fine ricerca") }
    }
}

@Composable
private fun LevelHistory(buffer: CallBuffer) {
    val bars = remember(buffer) { FloatArray(44) }
    var next by remember(buffer) { mutableIntStateOf(0) }
    LaunchedEffect(buffer) {
        while (isActive) {
            bars[next] = buffer.level
            next = (next + 1) % bars.size
            delay(140)
        }
    }
    val color = MaterialTheme.colorScheme.primary
    Canvas(Modifier.fillMaxWidth().height(28.dp)) {
        val step = size.width / bars.size
        for (i in bars.indices) {
            val x = (i + .5f) * step
            val half = .5f * (size.height - step) * bars[(next + i) % bars.size]
            drawLine(color, Offset(x, center.y - half), Offset(x, center.y + half), step * .5f, StrokeCap.Round)
        }
    }
}
