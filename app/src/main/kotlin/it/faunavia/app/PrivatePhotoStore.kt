package it.faunavia.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import androidx.exifinterface.media.ExifInterface
import androidx.core.graphics.createBitmap
import androidx.core.graphics.scale
import android.net.Uri
import android.os.StatFs
import it.faunavia.domain.DiaryRepository
import it.faunavia.domain.MemoryVideo
import it.faunavia.domain.ObservationPhoto
import it.faunavia.domain.UnidentifiedRepository
import it.faunavia.local.FieldRecord
import java.io.DataInputStream
import java.io.EOFException
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

internal class PhotoFailure(message: String) : IOException(message)

/** Only freshly encoded pixels leave staging; original metadata and URIs are never stored in Room. */
internal class PrivatePhotoStore(
    context: Context,
    private val root: File = context.noBackupFilesDir,
    private val openInput: (Uri) -> InputStream = { uri ->
        context.contentResolver.openInputStream(uri) ?: throw PhotoFailure("Questa foto non è più accessibile.")
    },
    private val availableBytes: () -> Long = { StatFs(root.absolutePath).availableBytes },
) {
    companion object {
        const val MAX_INPUT_BYTES = 32L * 1024 * 1024
        private const val MAX_DNG_BYTES = 128L * 1024 * 1024
        const val MAX_PIXELS = 100_000_000L
        const val THUMB_EDGE = 320
        private const val OUTPUT_RESERVE_BYTES = 16L * 1024 * 1024
        private const val ORPHAN_GRACE_MILLIS = 24L * 60 * 60 * 1000
    }

    // Shared by every manager in this application, including the trip Diary surface.
    val mutex = Mutex()
    @Volatile var restoreGeneration = 0L

    fun file(relativePath: String): File {
        require(relativePath.startsWith("photos/") && ':' !in relativePath && '\\' !in relativePath)
        require(relativePath.split('/').none { it.isEmpty() || it == "." || it == ".." })
        val resolved = File(root, relativePath).canonicalFile
        require(resolved.path.startsWith(root.canonicalPath + File.separator))
        return resolved
    }

    fun import(uri: Uri, memoryId: String): ObservationPhoto {
        val id = UUID.randomUUID().toString()
        val directory = File(root, "photos")
        if (!directory.exists() && !directory.mkdirs()) throw PhotoFailure("Non riesco a creare lo spazio per le foto.")
        val freeBytes = availableBytes()
        if (freeBytes < MAX_INPUT_BYTES + OUTPUT_RESERVE_BYTES) throw PhotoFailure("Spazio insufficiente. Libera spazio e riprova; il ricordo è conservato.")
        val staging = File(directory, "$id.source.tmp")
        var decoded: Bitmap? = null
        var rotated: Bitmap? = null
        var flattened: Bitmap? = null
        try {
            // Recognize the TIFF container from bytes: Files can supply a generic MIME type for DNG.
            val tiff = openInput(uri).buffered().use { input ->
                input.mark(4)
                val header = try { DataInputStream(input).readInt() } catch (_: EOFException) { 0 }
                input.reset()
                val isTiff = header == 0x49492A00 || header == 0x4D4D002A
                val limit = if (isTiff) MAX_DNG_BYTES else MAX_INPUT_BYTES
                FileOutputStream(staging).use { output ->
                    val buffer = ByteArray(8192)
                    var total = 0L
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > limit) throw PhotoFailure(if (isTiff) "RAW troppo grande. Scegli un JPEG o un DNG fino a 128 MB."
                            else "Foto troppo grande: scegli un file fino a 32 MB.")
                        if (total > freeBytes - OUTPUT_RESERVE_BYTES) throw PhotoFailure("Spazio insufficiente per preparare la foto.")
                        output.write(buffer, 0, count)
                    }
                    output.fd.sync()
                }
                isTiff
            }
            val dng = tiff && hasDngVersion(staging)
            if (!dng && staging.length() > MAX_INPUT_BYTES) throw PhotoFailure("Foto troppo grande: scegli un file fino a 32 MB.")
            val exif = try { ExifInterface(staging.absolutePath) } catch (failure: IOException) {
                if (!dng) throw failure
                null
            }
            decoded = decodePhoto { options -> BitmapFactory.decodeFile(staging.absolutePath, options) }
                ?: if (dng) {
                    exif?.thumbnail?.let { jpeg -> decodePhoto { BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, it) } }
                        ?: throw PhotoFailure("Il DNG non contiene un’immagine leggibile sul telefono. Scegli una versione JPEG.")
                } else throw PhotoFailure("Immagine non leggibile o troppo grande. Scegli un’altra foto o una versione JPEG.")
            val orientation = exif?.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)?.coerceIn(1, 8)
                ?: ExifInterface.ORIENTATION_NORMAL
            rotated = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, orientationMatrix(orientation), true)
            if (rotated !== decoded) decoded.recycle()
            flattened = if (rotated.hasAlpha()) createBitmap(rotated.width, rotated.height).also {
                Canvas(it).apply { drawColor(Color.WHITE); drawBitmap(rotated, 0f, 0f, null) }
            } else rotated
            return writePhoto(id, memoryId, flattened)
        } catch (failure: Throwable) {
            when (failure) {
                is SecurityException -> throw PhotoFailure("Accesso alla foto scaduto. Selezionala di nuovo; il ricordo è conservato.")
                is PhotoFailure -> throw failure
                is OutOfMemoryError -> throw PhotoFailure("Foto troppo complessa per il dispositivo. Scegli una versione più piccola.")
                is IOException -> throw PhotoFailure("Non riesco a leggere o copiare la foto. Controlla il file e lo spazio disponibile.")
                else -> throw failure
            }
        } finally {
            listOfNotNull(flattened, rotated, decoded).distinct().forEach { it.recycle() }
            if (!removeFile(staging)) throw PhotoFailure("Non riesco a rimuovere la copia temporanea. Riprova dopo aver liberato spazio.")
        }
    }

    fun importFrame(memoryId: String, bitmap: Bitmap): ObservationPhoto {
        val directory = File(root, "photos")
        if (!directory.exists() && !directory.mkdirs()) throw PhotoFailure("Non riesco a creare lo spazio per le foto.")
        if (availableBytes() < MAX_INPUT_BYTES + OUTPUT_RESERVE_BYTES) throw PhotoFailure("Spazio insufficiente per il fotogramma.")
        return writePhoto(UUID.randomUUID().toString(), memoryId, bitmap)
    }

    private fun writePhoto(id: String, memoryId: String, bitmap: Bitmap): ObservationPhoto {
        val image = file("photos/$id.jpg")
        val thumbnail = file("photos/$id-thumb.jpg")
        try {
            encode(bitmap, image, 95)
            if (image.length() > MAX_INPUT_BYTES) throw PhotoFailure("La copia privata supera 32 MB. Scegli un’altra foto.")
            val factor = minOf(1.0, THUMB_EDGE.toDouble() / maxOf(bitmap.width, bitmap.height))
            val preview = bitmap.scale(maxOf(1, (bitmap.width * factor).toInt()), maxOf(1, (bitmap.height * factor).toInt()))
            try { encode(preview, thumbnail, 75) } finally { if (preview !== bitmap) preview.recycle() }
            return ObservationPhoto(id, memoryId, "photos/${image.name}", hash(image), image.length(), "image/jpeg",
                bitmap.width, bitmap.height, 1, "photos/${thumbnail.name}")
        } catch (failure: Throwable) {
            val cleaned = removeFile(image) and removeFile(thumbnail)
            if (!cleaned) failure.addSuppressed(IOException("Pulizia dei file parziali non completata."))
            throw failure
        }
    }

    // DNGVersion is required in the first TIFF directory (IFD0). ExifInterface can omit it
    // from its public attributes even when it has successfully read the image orientation.
    private fun hasDngVersion(source: File): Boolean = RandomAccessFile(source, "r").use { input ->
        val length = input.length()
        if (length < 8) return false
        val order = if (input.readByte().toInt() == 0x49) ByteOrder.LITTLE_ENDIAN else ByteOrder.BIG_ENDIAN
        fun readBuffer(size: Int): ByteBuffer {
            val bytes = ByteArray(size)
            input.readFully(bytes)
            return ByteBuffer.wrap(bytes).order(order)
        }
        input.seek(4)
        val directory = readBuffer(4).int.toLong()
        if (directory !in 8L..(length - 2)) return false
        input.seek(directory)
        val entries = readBuffer(2).short.toInt() and 0xffff
        val size = entries * 12
        if (size > length - input.filePointer) return false
        val tags = readBuffer(size)
        (0 until entries).any { index ->
            val offset = index * 12
            tags.getShort(offset) == 0xc612.toShort() && tags.getShort(offset + 2).toInt() == 1 &&
                tags.getInt(offset + 4) == 4 && tags.get(offset + 8).toInt() > 0
        }
    }

    private fun decodePhoto(decode: (BitmapFactory.Options) -> Bitmap?): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        decode(bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0 || bounds.outWidth.toLong() * bounds.outHeight > MAX_PIXELS) return null
        return decode(BitmapFactory.Options().apply { inPreferredConfig = Bitmap.Config.ARGB_8888 })
    }

    private fun encode(bitmap: Bitmap, destination: File, quality: Int) {
        FileOutputStream(destination).use { output ->
            if (!bitmap.compress(Bitmap.CompressFormat.JPEG, quality, output)) throw PhotoFailure("Non riesco a preparare la foto.")
            output.fd.sync()
        }
    }

    fun verifiedFile(photo: ObservationPhoto): File? {
        val original = file(photo.relativePath)
        if (!original.isFile || original.length() != photo.byteSize || hash(original) != photo.sha256) return null
        return original
    }

    fun load(photo: ObservationPhoto, thumbnail: Boolean): Bitmap? {
        val original = verifiedFile(photo) ?: return null
        val target = if (thumbnail) photo.thumbnailPath?.let(::file)?.takeIf { it.isFile } ?: original else original
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(target.absolutePath, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (thumbnail && (maxOf(bounds.outWidth, bounds.outHeight).toLong() + sample - 1) / sample > THUMB_EDGE) sample *= 2
        return BitmapFactory.decodeFile(target.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
    }

    fun delete(photo: ObservationPhoto): Boolean = try {
        removeFile(file(photo.relativePath)) and (photo.thumbnailPath?.let { removeFile(file(it)) } ?: true)
    } catch (_: Exception) {
        // Metadata may already be gone: return a visible cleanup warning rather than a false DB failure.
        false
    }

    /** Crash leftovers are removed only after a grace period, and only when no Room reference exists. */
    fun recover(referenced: List<ObservationPhoto>, nowMillis: Long = System.currentTimeMillis()): Boolean {
        val keep = referenced.flatMap { listOfNotNull(it.relativePath, it.thumbnailPath) }.toSet()
        var success = true
        val directory = File(root, "photos")
        directory.walkBottomUp().filter { it.isFile }.forEach { candidate ->
            val path = candidate.relativeTo(root).invariantSeparatorsPath
            if (path !in keep && nowMillis - candidate.lastModified() > ORPHAN_GRACE_MILLIS) {
                success = removeFile(candidate) and success
            }
        }
        directory.walkBottomUp().filter { it.isDirectory && it != directory }.forEach {
            if (it.listFiles()?.isEmpty() == true) success = it.delete() and success
        }
        return success
    }

    private fun removeFile(file: File): Boolean = !file.exists() || file.delete()

    private fun hash(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(8192)
            while (true) { val count = input.read(buffer); if (count < 0) break; digest.update(buffer, 0, count) }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun orientationMatrix(orientation: Int): Matrix = Matrix().apply {
        val values = when (orientation) {
            2 -> floatArrayOf(-1f, 0f, 0f, 0f, 1f, 0f, 0f, 0f, 1f)
            3 -> floatArrayOf(-1f, 0f, 0f, 0f, -1f, 0f, 0f, 0f, 1f)
            4 -> floatArrayOf(1f, 0f, 0f, 0f, -1f, 0f, 0f, 0f, 1f)
            5 -> floatArrayOf(0f, 1f, 0f, 1f, 0f, 0f, 0f, 0f, 1f)
            6 -> floatArrayOf(0f, -1f, 0f, 1f, 0f, 0f, 0f, 0f, 1f)
            7 -> floatArrayOf(0f, -1f, 0f, -1f, 0f, 0f, 0f, 0f, 1f)
            8 -> floatArrayOf(0f, 1f, 0f, -1f, 0f, 0f, 0f, 0f, 1f)
            else -> return@apply
        }
        setValues(values)
    }
}

/** Files first, metadata second. DB failures remove the new files; deletion reverses that order. */
internal class MemoryPhotos(
    val store: PrivatePhotoStore,
    private val diary: DiaryRepository,
    private val drafts: UnidentifiedRepository?,
    val videos: MemoryVideos? = null,
    val field: FieldEncounterStore? = null,
    private val history: (suspend (Double, Long) -> List<FieldRecord>)? = null,
) {
    /** Use the date and position of the memory, never today's GPS or the name assigned to this item. */
    suspend fun recordedContext(id: String): FieldContext {
        val saved = diary.get(id)
        val draft = if (saved == null) drafts?.get(id)?.input else null
        val point = saved?.location ?: draft?.location ?: return FieldContext()
        val at = saved?.observedAt ?: requireNotNull(draft).observedAt
        val zone = saved?.zoneId ?: requireNotNull(draft).zoneId
        val records = history?.invoke(point.latitude, at.epochSecond - 1).orEmpty()
        return fieldHistoryContext(point, at.atZone(zone).toLocalDate(), records)
    }

    suspend fun list(id: String): List<ObservationPhoto> =
        if (diary.get(id) != null) diary.photos(id) else drafts?.photos(id).orEmpty()

    suspend fun attach(id: String, uri: Uri): ObservationPhoto =
        attachPhoto(id, store.restoreGeneration) { store.import(uri, id) }

    suspend fun attachFrame(video: MemoryVideo, timeMs: Long, generation: Long): ObservationPhoto =
        attachPhoto(video.memoryId, generation) {
            val manager = videos
            if (manager == null || manager.get(video.memoryId) != video)
                throw PhotoFailure("Il video è cambiato. Riapri il ricordo.")
            val file = manager.store.file(video.relativePath)
            VideoInspection.validate(video, file)
            val bitmap = file.readFrame(video, timeMs, 4096)
            try { store.importFrame(video.memoryId, bitmap) } finally { bitmap.recycle() }
        }

    private suspend fun attachPhoto(id: String, generation: Long, prepare: suspend () -> ObservationPhoto): ObservationPhoto {
        return withContext(Dispatchers.IO + NonCancellable) {
            store.mutex.withLock {
                if (generation != store.restoreGeneration) throw PhotoFailure("I dati sono stati ripristinati. Apri il ricordo e seleziona di nuovo la foto.")
                val identified = diary.get(id) != null
                if (!identified && drafts?.get(id) == null) throw PhotoFailure("Salva prima il ricordo; poi aggiungi le foto.")
                val photo = prepare()
                try {
                    if (identified) diary.addPhoto(photo) else requireNotNull(drafts).addPhoto(photo)
                    photo
                } catch (failure: Throwable) {
                    if (!store.delete(photo)) failure.addSuppressed(IOException("File non collegato: pulizia da riprovare."))
                    throw failure
                }
            }
        }
    }

    suspend fun delete(id: String, photoId: String): Boolean {
        val generation = store.restoreGeneration
        return withContext(Dispatchers.IO + NonCancellable) {
            store.mutex.withLock {
                if (generation != store.restoreGeneration) throw PhotoFailure("I dati sono stati ripristinati. Apri di nuovo il ricordo.")
                val metadata = list(id).firstOrNull { it.id == photoId } ?: return@withLock true
                if (diary.get(id) != null) diary.deletePhoto(photoId) else requireNotNull(drafts).deletePhoto(photoId)
                store.delete(metadata)
            }
        }
    }

    suspend fun deleteMemory(id: String, identified: Boolean): Boolean {
        val generation = store.restoreGeneration
        return withContext(Dispatchers.IO + NonCancellable) {
            store.mutex.withLock {
                if (generation != store.restoreGeneration) throw PhotoFailure("I dati sono stati ripristinati. Apri di nuovo il ricordo.")
                val video = videos?.get(id)
                val audio = field?.audioFiles(id).orEmpty()
                val removed = if (identified) diary.delete(id) else requireNotNull(drafts).deleteWithPhotos(id)
                val photosCleaned = removed.map { store.delete(it) }.all { it }
                val videoCleaned = video?.let { requireNotNull(videos).store.delete(it) } ?: true
                val callsCleaned = audio.map { !it.exists() || it.delete() }.all { it }
                photosCleaned && videoCleaned && callsCleaned
            }
        }
    }

    suspend fun recover(): Boolean = withContext(Dispatchers.IO) {
        store.mutex.withLock {
            val referenced = diary.list().flatMap { diary.photos(it.id) } +
                drafts?.list().orEmpty().flatMap { requireNotNull(drafts).photos(it.input.id) }
            store.recover(referenced)
        }
    }
}
