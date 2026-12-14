package it.faunavia.app

import android.content.ContentResolver
import android.content.ContentValues
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import java.io.IOException
import java.io.OutputStream
import java.util.UUID

internal fun saveDigiscopingPhoto(resolver: ContentResolver, folder: Uri?, raw: Boolean, write: (OutputStream) -> Unit): Uri {
    return publishCapture(resolver, folder, if (raw) "dng" else "jpg", if (raw) "image/x-adobe-dng" else "image/jpeg", write)
}

internal fun saveDigiscopingVideo(resolver: ContentResolver, folder: Uri?, file: java.io.File): Uri =
    publishCapture(resolver, folder, "mp4", "video/mp4") { output ->
        file.inputStream().use { input ->
            if (input.copyTo(output, 256 * 1024) != file.length()) throw IOException("Video incompleto")
        }
    }

private fun publishCapture(resolver: ContentResolver, folder: Uri?, extension: String, mime: String, write: (OutputStream) -> Unit): Uri {
    val name = "Faunavia_${UUID.randomUUID()}.$extension"
    val uri = if (Build.VERSION.SDK_INT >= 29) {
        val video = mime == "video/mp4"
        val directory = if (video) Environment.DIRECTORY_MOVIES else Environment.DIRECTORY_PICTURES
        val collection = if (video) MediaStore.Video.Media.EXTERNAL_CONTENT_URI else MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "$directory/Faunavia")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        resolver.insert(collection, values)
    } else {
        requireNotNull(folder)
        val parent = DocumentsContract.buildDocumentUriUsingTree(folder, DocumentsContract.getTreeDocumentId(folder))
        DocumentsContract.createDocument(resolver, parent, mime, name)
    } ?: throw IOException("Creazione del file non riuscita")
    try {
        (resolver.openOutputStream(uri) ?: throw IOException("Destinazione non disponibile")).use(write)
        if (Build.VERSION.SDK_INT >= 29) {
            val published = resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
            if (published != 1) throw IOException("Pubblicazione del file non riuscita")
        }
        return uri
    } catch (failure: Exception) {
        try {
            if (Build.VERSION.SDK_INT >= 29) resolver.delete(uri, null, null) else DocumentsContract.deleteDocument(resolver, uri)
        } catch (cleanup: Exception) { failure.addSuppressed(cleanup) }
        throw failure
    }
}
