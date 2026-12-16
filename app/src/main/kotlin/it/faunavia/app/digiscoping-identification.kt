package it.faunavia.app

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

@Composable
internal fun IdentificationOptions(settings: IdentificationSettings, close: () -> Unit, allowListening: Boolean = true) {
    var open by remember { mutableStateOf(false) }
    DropdownMenuItem(text = { Text("Ricerca e specie") },
        trailingIcon = { Text(if (open) "−" else "+") },
        onClick = { open = !open }, modifier = Modifier.testTag("identification-options"))
    if (!open) return
    SearchSwitch("Scansione HD", "Esamina i dettagli quando ti fermi", "search-detail",
        settings.detailed, settings::toggleDetail)
    val scope = if (settings.worldwide) "Fauna mondiale" else "Uccelli europei"
    SearchSwitch("Suggerisci specie", "$scope · offline", "search-birds",
        settings.species, settings::toggleSpecies)
    if (settings.species) {
        DropdownMenuItem(text = {
            Column {
                Text("Modello · $scope")
                Text(if (settings.worldwide) "Secondo controllo per gli uccelli incerti. Tocca per i soli uccelli europei."
                    else "Tocca per la fauna mondiale con controllo europeo",
                    style = MaterialTheme.typography.bodySmall)
            }
        }, onClick = settings::toggleCoverage, modifier = Modifier.testTag("search-coverage"))
        if (allowListening) SearchSwitch("Ascolta nel mirino", "Microfono per questa sessione · nessun file", "search-listen",
            settings.microphone) {
            if (settings.microphone) settings.stopListening() else {
                close()
                settings.requestAudio()
            }
        }
        DropdownMenuItem(text = {
            Column {
                Text("Ambiente · ${settings.habitat.label}")
                Text("Per le specie con dati disponibili · tocca per cambiare", style = MaterialTheme.typography.bodySmall)
            }
        }, onClick = {
            settings.habitat = FieldHabitat.entries[(settings.habitat.ordinal + 1) % FieldHabitat.entries.size]
        }, modifier = Modifier.testTag("search-habitat"))
        if (settings.worldwide) {
            Text("Tocca un animale per cercarlo da vicino. Tocca di nuovo il riquadro per esplorare tutta la scena.",
                Modifier.padding(horizontal = 16.dp, vertical = 4.dp).widthIn(max = 255.dp),
                style = MaterialTheme.typography.bodySmall)
        }
        Text("Modelli visivi · Birder, iNaturalist 2021 e IOC 15.2\nHabitat · BIRDBASE, Şekercioğlu et al. (2025), CC BY 4.0\n" + stringResource(R.string.birdnet_credit),
            Modifier.padding(horizontal = 16.dp, vertical = 4.dp).widthIn(max = 255.dp),
            style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
private fun SearchSwitch(label: String, description: String, tag: String, checked: Boolean, onClick: () -> Unit) {
    DropdownMenuItem(text = {
        Column(Modifier.widthIn(max = 184.dp)) {
            Text(label)
            Text(description, style = MaterialTheme.typography.bodySmall)
        }
    }, trailingIcon = { Switch(checked = checked, onCheckedChange = null) }, onClick = onClick,
        modifier = Modifier.semantics { selected = checked }.testTag(tag))
}

@Composable
internal fun SpeciesIndicator(view: SpeciesView?, settings: IdentificationSettings, position: ObserverPosition,
    ready: Boolean, modifier: Modifier = Modifier) {
    val context = rememberFieldContext(position, settings.habitat)
    val raw = settings.calls
    var now by remember(raw) { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(raw) {
        while (raw.any { it.useful(now) }) {
            delay(1000)
            now = SystemClock.elapsedRealtime()
        }
    }
    val calls = remember(raw, now) { raw.filter { it.useful(now) } }
    val suggestions = remember(view, ready, calls, context, now) {
        view?.takeIf { ready }?.let { identifySpecies(it, calls, context, now) }.orEmpty()
    }
    val heard = if (ready) calls.firstOrNull()?.guess?.name else null
    val error = settings.warning
    val listening = settings.listening
    val best = suggestions.firstOrNull()
    val title = when {
        best?.familyOnly == true -> "Possibile cervide · specie incerta"
        best != null -> "Possibile ${best.guess.name}" + if (best.heard) " · anche dal canto" else ""
        error != null -> error
        heard != null -> "Possibile richiamo · $heard"
        listening -> "In ascolto"
        else -> return
    }
    var expanded by remember(best?.guess?.scientific, heard) { mutableStateOf(false) }
    val details = best != null || heard != null
    Column(modifier.widthIn(max = 330.dp).clip(RoundedCornerShape(14.dp))
        .background(Color.Black.copy(alpha = .77f))
        .clickable(enabled = details || error != null, role = Role.Button) {
            if (error != null && !details) settings.warning = null else expanded = !expanded
        }.testTag("possible-bird").padding(horizontal = 12.dp, vertical = 7.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (listening) Text("MIC  ", color = Color(0xFFE0EEAF), style = MaterialTheme.typography.labelSmall)
            Text(title, Modifier.weight(1f, fill = false), color = Color.White, maxLines = 1,
                overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge)
            if (details) Text(if (expanded) "  ▴" else "  ▾", color = Color.White)
        }
        if (expanded) {
            if (best != null) {
                val guess = best.guess
                val caption = if (best.familyOnly) suggestions.joinToString(" o ") { it.guess.name }
                    else if (guess.scientific == guess.name) guess.groupName()
                    else "${guess.groupName()} · ${guess.scientific}"
                Text(caption, color = Color.White, style = MaterialTheme.typography.bodySmall)
                if (best.familyOnly) suggestions.forEach { option ->
                    Text("${option.guess.name} · ${option.evidence()}", color = Color(0xFFE0EEAF),
                        style = MaterialTheme.typography.labelMedium)
                } else Text(best.evidence(), color = Color(0xFFE0EEAF), style = MaterialTheme.typography.labelMedium)
                if (!best.familyOnly && suggestions.size > 1) Text("Alternative · " + suggestions.drop(1).joinToString { it.guess.name },
                    color = Color.White, style = MaterialTheme.typography.bodySmall)
            }
            if (heard != null) Text("Richiami recenti · " + calls.joinToString {
                it.guess.name + if (it.guess.background) " (sottofondo)" else ""
            },
                color = Color.White, style = MaterialTheme.typography.bodySmall)
            if (error != null) Text(error, color = Color.White, style = MaterialTheme.typography.bodySmall)
            Text(if (heard == null) "Ipotesi da verificare" else "Il canto può provenire da un altro individuo.",
                color = Color.LightGray, style = MaterialTheme.typography.labelSmall)
        }
    }
}

private fun VisualGuess.groupName(): String = when (taxon) {
    "Mammalia" -> "Mammifero"
    "Aves" -> "Uccello"
    "Amphibia" -> "Anfibio"
    "Reptilia" -> "Rettile"
    "Insecta" -> "Insetto"
    "Arachnida" -> "Aracnide"
    "Actinopterygii", "Elasmobranchii" -> "Pesce"
    "Malacostraca", "Hexanauplia" -> "Crostaceo"
    "Bivalvia", "Gastropoda", "Cephalopoda", "Polyplacophora" -> "Mollusco"
    else -> taxon
}
