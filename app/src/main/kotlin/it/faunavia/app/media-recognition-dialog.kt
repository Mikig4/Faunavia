package it.faunavia.app

import android.graphics.Bitmap
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import it.faunavia.domain.MemoryVideo
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
internal fun RecognitionDialog(model: MediaRecognitionModel, manager: MemoryPhotos) {
    val source = model.source ?: return
    val assets = LocalContext.current.applicationContext.assets
    val activity = LocalActivity.current
    DisposableEffect(model, activity) {
        onDispose { if (activity?.isChangingConfigurations != true) model.dismiss() }
    }
    val video = (source as? RecognitionSource.Movie)?.video
    val report = model.report
    val analyzing = report == null && model.error == null
    Dialog(onDismissRequest = model::dismiss) {
        Card(Modifier.fillMaxWidth().heightIn(max = 680.dp).testTag("recognition-dialog")) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(if (video == null) "Animali nella foto" else "Animali nel video",
                    style = MaterialTheme.typography.titleLarge)
                if (analyzing) {
                    val status by model.progress.collectAsState()
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(status)
                    Text("Analisi sul telefono, anche senza rete.", style = MaterialTheme.typography.bodySmall)
                }
                if (report != null) {
                    LazyColumn(Modifier.weight(1f, fill = false), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        item {
                            var menu by remember { mutableStateOf(false) }
                            Box {
                                TextButton(onClick = { menu = true }, enabled = model.saving == null,
                                    modifier = Modifier.testTag("media-habitat")) {
                                    Text("Ambiente del ricordo · ${report.habitat.label} ▾")
                                }
                                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                                    FieldHabitat.entries.forEach { option ->
                                        DropdownMenuItem(text = { Text(option.label) }, onClick = {
                                            menu = false
                                            model.selectHabitat(option)
                                        })
                                    }
                                }
                            }
                            if (report.sightings.isEmpty()) {
                                Text(if (video == null) "Nessuna specie proposta. Prova con un’immagine più nitida o ravvicinata."
                                    else "Nessuna specie proposta. Prova a ritagliare il video attorno all’avvistamento.")
                            } else {
                                Text("Ipotesi da verificare. Il nome nel Diario resta invariato.")
                            }
                            if (report.notice.isNotBlank()) Text(report.notice, style = MaterialTheme.typography.bodySmall)
                        }
                        itemsIndexed(report.sightings) { index, sighting ->
                            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                HorizontalDivider()
                                val kind = when {
                                    sighting.bestMs == null -> "Solo audio"
                                    sighting.heard -> "Stessa specie anche in audio"
                                    video == null -> "Foto"
                                    else -> "Video"
                                }
                                Text("${index + 1} · $kind", color = MaterialTheme.colorScheme.primary,
                                    style = MaterialTheme.typography.labelLarge)
                                Text(sighting.name, style = MaterialTheme.typography.titleMedium)
                                if (sighting.background) Text("Possibile richiamo in sottofondo", style = MaterialTheme.typography.bodySmall)
                                if (sighting.name != sighting.scientific)
                                    Text(sighting.scientific, style = MaterialTheme.typography.bodySmall)
                                if (video != null) Text("${videoTime(sighting.startMs)} – ${videoTime(sighting.endMs)}",
                                    style = MaterialTheme.typography.bodySmall)
                                val at = sighting.bestMs
                                if (at != null) {
                                    val evidence = buildList {
                                        addAll(sighting.contextLabels)
                                        if (video != null) add("${sighting.frames} fotogrammi")
                                        if (sighting.area?.source == RegionSource.CENTRE) add("area centrale")
                                        if (sighting.review == BirdReview.SPECIALIST) add("solo modello europeo")
                                        else sighting.review.label?.let { add(it) }
                                    }
                                    if (evidence.isNotEmpty()) Text(evidence.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                                    SightingPreview(report.file, video, at, sighting)
                                    if (video != null) {
                                        Text("Fotogramma scelto · ${videoTime(at)}", style = MaterialTheme.typography.bodySmall)
                                        if (at in model.saved) Text("Foto salvata nel ricordo")
                                        else OutlinedButton(onClick = { model.saveFrame(manager, at) },
                                            enabled = model.saving == null, modifier = Modifier.testTag("save-frame-$index")) {
                                            Text(if (model.saving == at) "Salvataggio…" else "Salva fotogramma nel ricordo")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                model.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    if (!analyzing) TextButton(onClick = { model.start(assets, manager, source) }, enabled = model.saving == null) {
                        Text(if (report == null) "Riprova" else "Rianalizza")
                    }
                    TextButton(onClick = model::dismiss, enabled = model.saving == null) {
                        Text(if (analyzing) "Annulla" else "Chiudi")
                    }
                }
            }
        }
    }
}

private val previewDispatcher = Dispatchers.IO.limitedParallelism(1)

@Composable
private fun SightingPreview(file: File, video: MemoryVideo?, at: Long, sighting: MediaSighting) {
    var failed by remember(file, at) { mutableStateOf(false) }
    val preview by produceState<Bitmap?>(null, file, at) {
        try {
            value = withContext(previewDispatcher) {
                if (video == null) readPhotoForAnalysis(file, 640) else file.readFrame(video, at, 640)
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            failed = true
        } catch (_: OutOfMemoryError) {
            failed = true
        }
    }
    if (failed) Text("Anteprima non disponibile.", style = MaterialTheme.typography.bodySmall)
    else {
        val bitmap = preview
        if (bitmap == null) Spacer(Modifier.height(168.dp))
        else Image(bitmap.asImageBitmap(), "Zona esaminata per ${sighting.name}",
            Modifier.fillMaxWidth().height(168.dp).drawWithContent {
                drawContent()
                val box = sighting.area ?: return@drawWithContent
                val scale = minOf(size.width / bitmap.width, size.height / bitmap.height)
                val width = bitmap.width * scale
                val height = bitmap.height * scale
                val origin = Offset((size.width - width) / 2 + width * (box.point.x - box.width / 2),
                    (size.height - height) / 2 + height * (box.point.y - box.height / 2))
                val extent = Size(width * box.width, height * box.height)
                drawRect(Color.Black, origin, extent, style = Stroke(3.dp.toPx()))
                drawRect(Color.White, origin, extent, style = Stroke(1.5.dp.toPx()))
            })
    }
}
