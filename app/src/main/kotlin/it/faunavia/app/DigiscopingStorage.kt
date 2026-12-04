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

internal fun saveDigiscopingPhoto(resolver: ContentResolver, folder: Uri?, raw: Boolean, write: (OutputStream) -> Unit): String {
    val extension = if (raw) "dng" else "jpg"
    val mime = if (raw) "image/x-adobe-dng" else "image/jpeg"
    val name = "Faunavia_${UUID.randomUUID()}.$extension"
    val uri = if (Build.VERSION.SDK_INT >= 29) {
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "${Environment.DIRECTORY_PICTURES}/Faunavia")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
    } else {
        requireNotNull(folder)
        val parent = DocumentsContract.buildDocumentUriUsingTree(folder, DocumentsContract.getTreeDocumentId(folder))
        DocumentsContract.createDocument(resolver, parent, mime, name)
    } ?: throw IOException("Creazione della foto non riuscita")
    try {
        (resolver.openOutputStream(uri) ?: throw IOException("Destinazione non disponibile")).use(write)
        if (Build.VERSION.SDK_INT >= 29) {
            val published = resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
            if (published != 1) throw IOException("Pubblicazione della foto non riuscita")
        }
        return name
    } catch (failure: Exception) {
        try {
            if (Build.VERSION.SDK_INT >= 29) resolver.delete(uri, null, null) else DocumentsContract.deleteDocument(resolver, uri)
        } catch (cleanup: Exception) { failure.addSuppressed(cleanup) }
        throw failure
    }
}
