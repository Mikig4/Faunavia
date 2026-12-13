package it.faunavia.app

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
            if (guess.score !in .32f..1f) continue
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
        return hits.values.asSequence().filter { it.repeated || it.guess.score >= .55f }
            .sortedWith(compareByDescending<Hit> { it.last }.thenByDescending { it.repeated }.thenByDescending { it.guess.score })
            .take(3).map { CallHint(it.guess, it.repeated, ((end - it.last) / CallBuffer.RATE).toInt()) }.toList()
    }
}

// One model at a time even when the dialog is rapidly closed and reopened.
private val callDispatcher = Dispatchers.Default.limitedParallelism(1)

@Composable
internal fun FieldCallMonitor(buffer: CallBuffer) {
    val context = LocalContext.current.applicationContext
    val view = LocalView.current
    var vibrate by rememberSaveable { mutableStateOf(false) }
    var hints by remember(buffer) { mutableStateOf<List<CallHint>>(emptyList()) }
    var message by remember(buffer) { mutableStateOf("Ascolto i primi 3 secondi…") }
    LaunchedEffect(buffer) {
        try {
            withContext(callDispatcher) {
                val history = CallHistory()
                FieldCallClassifier(context.assets).use { classifier ->
                    var end = 0L
                    while (isActive) {
                        val window = buffer.latest(FieldCallClassifier.SAMPLES, end)
                        if (window == null) { delay(180); continue }
                        end = window.end
                        val result = history.update(end, classifier.classify(window.pcm))
                        ensureActive()
                        withContext(Dispatchers.Main) {
                            hints = result
                            message = "Nessun richiamo riconosciuto"
                            if (vibrate && history.alert) view.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                        }
                    }
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            message = "Identificazione non disponibile. Puoi salvare l’audio."
        } catch (_: LinkageError) {
            message = "Identificazione non disponibile su questo telefono."
        }
    }
    LevelHistory(buffer)
    Column(Modifier.fillMaxWidth().testTag("call-monitor"), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (hints.isEmpty()) Text(message, style = MaterialTheme.typography.bodyMedium)
        else {
            Text("Specie possibili · da verificare", style = MaterialTheme.typography.labelLarge)
            hints.forEach { hint ->
                val age = if (hint.ageSeconds == 0) "ora" else "${hint.ageSeconds} s fa"
                val label = if (hint.repeated) "ripetuto · $age" else age
                Text("${hint.species.name} · $label", style = MaterialTheme.typography.titleSmall,
                    color = if (hint.ageSeconds == 0) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
                Text(hint.species.scientific, style = MaterialTheme.typography.bodySmall)
            }
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("Vibra per richiami ripetuti", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
            Switch(checked = vibrate, onCheckedChange = { vibrate = it }, modifier = Modifier.testTag("call-vibration"))
        }
        Text(androidx.compose.ui.res.stringResource(R.string.birdnet_credit), style = MaterialTheme.typography.labelSmall)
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
