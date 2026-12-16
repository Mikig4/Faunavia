package it.faunavia.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.edit
import java.time.LocalDate
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.abs

internal class IdentificationSettings(context: Context, initialCalls: List<RecentCall>) {
    private val preferences = context.getSharedPreferences("digiscoping", Context.MODE_PRIVATE)
    var detailed by mutableStateOf(preferences.getBoolean("detailed", true))
        private set
    var species by mutableStateOf(preferences.getBoolean("species", true))
        private set
    var worldwide by mutableStateOf(preferences.getBoolean("worldwide", true))
        private set
    var habitat by mutableStateOf(FieldHabitat.ANY)
    var microphone by mutableStateOf(false)
    var listening by mutableStateOf(false)
    var warning by mutableStateOf<String?>(null)
    var calls by mutableStateOf(initialCalls)
    var requestAudio: () -> Unit = {}

    fun toggleDetail() {
        detailed = !detailed
        preferences.edit { putBoolean("detailed", detailed) }
    }
    fun toggleSpecies() {
        species = !species
        preferences.edit { putBoolean("species", species) }
        if (!species) stopListening()
    }
    fun toggleCoverage() {
        worldwide = !worldwide
        preferences.edit { putBoolean("worldwide", worldwide) }
    }
    fun stopListening() {
        microphone = false
        listening = false
        calls = emptyList()
        warning = null
    }
}

@Composable
internal fun rememberIdentification(initial: List<RecentCall>): IdentificationSettings {
    val context = LocalContext.current
    val settings = remember { IdentificationSettings(context.applicationContext, initial) }
    val grant = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        settings.microphone = allowed
        settings.warning = if (allowed) null else "Microfono negato. Resta attiva la ricerca visiva."
    }
    SideEffect {
        settings.requestAudio = {
            settings.warning = null
            if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                settings.microphone = true
            } else grant.launch(Manifest.permission.RECORD_AUDIO)
        }
    }
    return settings
}

@Composable
internal fun FieldListening(settings: IdentificationSettings, running: Boolean) {
    val context = LocalContext.current.applicationContext
    val enabled = running && settings.microphone
    // Open only on explicit request. Unmounting the preview cancels and closes the recorder on IO.
    LaunchedEffect(enabled) {
        if (!enabled) return@LaunchedEffect
        try {
            settings.listening = true
            listenInViewfinder(context) { calls ->
                settings.calls = (calls + settings.calls).filter { it.useful(SystemClock.elapsedRealtime()) }
                    .distinctBy { it.guess.scientific }.take(3)
            }
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (_: Exception) {
            settings.stopListening()
            settings.warning = "Audio non disponibile. Resta attiva la ricerca visiva."
        } catch (_: LinkageError) {
            settings.stopListening()
            settings.warning = "Riconoscimento audio non disponibile."
        }
    }
    DisposableEffect(enabled) {
        onDispose { settings.listening = false }
    }
}

/** Location is optional. Reuse an approximate cell until the observer moves or the week changes. */
@Composable
internal fun rememberFieldContext(position: ObserverPosition, habitat: FieldHabitat): FieldContext {
    val app = LocalContext.current.applicationContext as FaunaviaApplication
    val fix = position.last?.takeIf { position.granted && it.hasAccuracy() && it.accuracy in 0f..5000f }
    val location = if (fix != null) position.near(System.currentTimeMillis()) else null
    val today = LocalDate.now()
    val week = fieldWeek(today)
    val altitude = fix?.takeIf {
        location != null && it.accuracy <= 200f && it.hasAltitude() && it.hasVerticalAccuracy() &&
            it.verticalAccuracyMeters in 0f..40f && it.altitude.isFinite()
    }?.altitude
    // Keep an anchor, so a stationary GPS drifting across a grid line cannot reload the model.
    var anchor by remember(week, location == null) { mutableStateOf(location) }
    LaunchedEffect(location) {
        val old = anchor
        if (location != null && (old == null || abs(old.latitude - location.latitude) >= .01 ||
                abs(old.longitude - location.longitude) >= .01)) anchor = location
    }
    val geo = remember(anchor, today) { mutableStateOf(FieldContext()) }
    LaunchedEffect(anchor, today) {
        val point = anchor ?: return@LaunchedEffect
        geo.value = withContext(Dispatchers.IO) {
            val range = try { fieldRange(app.assets, point, week) } catch (_: Exception) { emptyMap() }
                catch (_: LinkageError) { emptyMap() }
            val records = try {
                app.repositories.fieldHistory(point.latitude, System.currentTimeMillis() / 1000)
            } catch (cancel: CancellationException) { throw cancel }
                catch (_: Exception) { emptyList() }
            fieldHistoryContext(point, today, records).copy(range = range)
        }
    }
    var table by remember { mutableStateOf<FieldHabitats?>(null) }
    val wildlife by produceState<WildlifeProfiles?>(null, app) {
        value = withContext(Dispatchers.IO) { runCatching { WildlifeProfiles(app.assets) }.getOrNull() }
    }
    LaunchedEffect(habitat) {
        if (habitat != FieldHabitat.ANY && table == null) {
            table = withContext(Dispatchers.IO) { runCatching { FieldHabitats(app.assets) }.getOrNull() }
        }
    }
    return remember(geo.value, habitat, table, wildlife, altitude) {
        val known = table
        geo.value.copy(
            wildlife = geo.value.wildlife.copy(table = wildlife, habitat = habitat, metres = altitude),
            supportsHabitat = { known?.supports(habitat, it) == true },
        )
    }
}
