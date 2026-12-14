package it.faunavia.app

import android.content.Context
import android.content.Intent
import android.os.SystemClock
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

internal fun timedCalls(hints: List<CallHint>, endMs: Long): List<RecentCall> =
    hints.take(3).map { RecentCall(it.species, it.repeated, endMs - it.ageSeconds * 1000L) }

/** Only the explicit hand-off from Ascolta may carry recent hypotheses. Never pass PCM or a file. */
internal fun Intent.putRecentCalls(calls: List<RecentCall>, now: Long) {
    calls.filter { it.useful(now) }.take(3).forEachIndexed { index, call ->
        val key = "fieldCall$index"
        putExtra(key, call.guess.scientific)
        putExtra("$key.name", call.guess.name)
        putExtra("$key.score", call.guess.score)
        putExtra("$key.repeated", call.repeated)
        putExtra("$key.at", call.at)
    }
}

internal fun Intent.recentCalls(now: Long): List<RecentCall> = (0..2).mapNotNull { index ->
    val key = "fieldCall$index"
    val scientific = getStringExtra(key)?.takeIf { it.length in 3..120 && ' ' in it } ?: return@mapNotNull null
    val name = getStringExtra("$key.name")?.takeIf { it.length in 1..120 } ?: return@mapNotNull null
    val guess = CallGuess(scientific, name, getFloatExtra("$key.score", 0f))
    RecentCall(guess, getBooleanExtra("$key.repeated", false), getLongExtra("$key.at", -1L))
        .takeIf { it.at >= 0L && it.useful(now) }
}

/** Opt-in, foreground only. One fresh 3 s window at a time, no backlog and no saved recording. */
internal suspend fun listenInViewfinder(
    context: Context, onCalls: (List<RecentCall>) -> Unit,
) = withContext(callDispatcher) {
    val failed = AtomicBoolean()
    FieldListener { failed.set(true) }.use { microphone ->
        FieldCallClassifier(context.assets).use { model ->
            val history = CallHistory()
            var end = 0L
            while (currentCoroutineContext().isActive) {
                check(!failed.get())
                val window = microphone.buffer.latest(FieldCallClassifier.SAMPLES, end + FieldCallClassifier.SAMPLES - CallBuffer.RATE)
                if (window == null) {
                    delay(240)
                    continue
                }
                end = window.end
                val at = window.endMs ?: SystemClock.elapsedRealtime()
                currentCoroutineContext().ensureActive()
                val guesses = model.classify(window.pcm)
                val calls = timedCalls(history.update(end, guesses), at)
                withContext(kotlinx.coroutines.Dispatchers.Main) { onCalls(calls) }
                delay(2400)
            }
        }
    }
}
