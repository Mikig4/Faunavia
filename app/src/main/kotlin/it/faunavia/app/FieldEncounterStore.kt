package it.faunavia.app

import android.net.Uri
import it.faunavia.domain.GeoPoint
import it.faunavia.domain.UnidentifiedInput
import it.faunavia.local.EncounterKind
import it.faunavia.local.FieldEncounter
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.time.Instant
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

internal data class FieldDestination(val tripId: String?, val outingId: String?, val memoryId: String?) {
    val action get() = when {
        memoryId != null -> "Salva nel ricordo"
        tripId != null -> "Salva nel viaggio"
        else -> "Salva nel diario"
    }
}

internal fun audioFile(root: File, path: String): File {
    require(path.matches(Regex("audio/[a-f0-9-]{36}[.]wav")))
    return File(root, path).canonicalFile.also { require(it.parentFile == File(root.canonicalFile, "audio")) }
}

internal data class FieldSummary(val kind: EncounterKind, val calls: Int)

internal class FieldEncounterStore(private val app: FaunaviaApplication) {
    private val db = app.repositories
    private val photos = app.privatePhotos

    suspend fun save(id: String, destination: FieldDestination, at: Instant, position: GeoPoint?, kind: EncounterKind,
        uri: Uri? = null, wav: ByteArray? = null, video: RecordedClip? = null): RecognitionSource? {
        require(video == null || uri == null && wav == null)
        val generation = photos.restoreGeneration
        return withContext(Dispatchers.IO + NonCancellable) {
            photos.mutex.withLock {
                check(generation == photos.restoreGeneration)
                if (db.encounter(id) != null) return@withLock null
                val owner = destination.memoryId ?: id
                if (video != null && db.videos.get(owner) != null) {
                    throw VideoFailure("Il ricordo ha già un video. Per cambiarlo usa Sostituisci video in Foto e video.")
                }
                val identified = destination.memoryId != null && db.diary.get(owner) != null
                val draft = if (destination.memoryId == null) UnidentifiedInput(owner, at, ZoneId.systemDefault(),
                    position, tripId = destination.tripId, outingId = destination.outingId) else null
                val path = wav?.let { "audio/${UUID.randomUUID()}.wav" }
                val file = path?.let { audioFile(app.noBackupFilesDir, it) }
                val photo = uri?.let { photos.import(it, owner) }
                val privateClip = video?.let { app.privateVideos.importRecording(owner, it) }
                try {
                    val hash = if (file != null) {
                        file.parentFile!!.mkdirs()
                        FileOutputStream(file).use { it.write(wav); it.fd.sync() }
                        CallBuffer.validate(file)
                        MessageDigest.getInstance("SHA-256").digest(wav).joinToString("") { "%02x".format(it) }
                    } else null
                    val entry = FieldEncounter(id, owner.takeUnless { identified }, owner.takeIf { identified }, kind.name,
                        at.toString(), position?.latitude, position?.longitude, path, hash)
                    db.saveEncounter(entry, draft, photo, privateClip)
                } catch (failure: Throwable) {
                    photo?.let(photos::delete)
                    privateClip?.let(app.privateVideos::delete)
                    file?.delete()
                    throw failure
                }
                // Only expose the exact private attachment after its transaction has committed.
                when {
                    privateClip != null -> RecognitionSource.Movie(privateClip)
                    photo != null -> RecognitionSource.Photo(photo)
                    else -> null
                }
            }
        }
    }

    suspend fun summaries() = db.fieldEntries().groupBy { it.draftId ?: it.observationId }.mapValues { (_, items) ->
        val recent = items.maxBy { Instant.parse(it.capturedAt) }
        FieldSummary(EncounterKind.valueOf(recent.kind), items.count { it.audioPath != null })
    }

    suspend fun audioFiles(memoryId: String): List<File> = db.encounters(memoryId).mapNotNull { item ->
        item.audioPath?.let { audioFile(app.noBackupFilesDir, it) }
    }

    suspend fun cleanAudio() = withContext(Dispatchers.IO) {
        photos.mutex.withLock {
            val paths = db.audioPaths()
            File(app.noBackupFilesDir, "audio").listFiles().orEmpty().filter {
                it.isFile && "audio/${it.name}" !in paths
            }.all { it.delete() }
        }
    }
}
