package it.faunavia.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.ui.unit.IntSize
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import androidx.core.content.edit
import it.faunavia.exploration.FAUNAVIA_HTTP_USER_AGENT
import it.faunavia.exploration.SpeciesMetadataCache
import it.faunavia.exploration.safeCommonsMedia
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import okhttp3.Cache
import okhttp3.CacheControl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

/** Normalized presentation cache; never writes an implicitly selected taxonomy record into Room. */
internal class SharedPreferencesSpeciesMetadataCache(context: Context) : SpeciesMetadataCache {
    private val preferences = context.getSharedPreferences("species-presentation-v1", Context.MODE_PRIVATE)
    @Synchronized override fun read(key: String): String? = preferences.getString(key, null)
    @Synchronized override fun save(key: String, normalized: String) {
        val all = preferences.all
        val oldest = if (key !in all && all.size >= 256) all.minByOrNull {
            runCatching { JSONObject(it.value as String).getString("cachedAt") }.getOrDefault("")
        }?.key else null
        preferences.edit { oldest?.let(::remove); putString(key, normalized) }
    }
}

internal interface SpeciesMapImageLoader {
    fun load(url: String): Bitmap
    suspend fun loadPhoto(url: String, viewport: IntSize): Bitmap = load(url)
}

internal class CommonsMapImageLoader(private val context: Context) : SpeciesMapImageLoader {
    private val client = OkHttpClient.Builder().cache(Cache(File(context.cacheDir, "species-map-images"), 32L * 1024 * 1024))
        .connectTimeout(5, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).followRedirects(false).build()

    private fun response(url: String): okhttp3.Response {
        require(safeCommonsMedia(url)) { "Map media origin is not permitted" }
        val request = Request.Builder().url(url).header("User-Agent", FAUNAVIA_HTTP_USER_AGENT).build()
        return try { client.newCall(request).execute() } catch (_: IOException) {
            client.newCall(request.newBuilder().cacheControl(CacheControl.FORCE_CACHE).build()).execute()
        }
    }

    override suspend fun loadPhoto(url: String, viewport: IntSize): Bitmap {
        val temp = File.createTempFile("species-photo-", ".media", context.cacheDir)
        try {
            response(url).use { result ->
                val body = result.body ?: throw IOException("Missing photograph")
                if (!result.isSuccessful || body.contentType()?.type != "image" || body.contentLength() > PrivatePhotoStore.MAX_INPUT_BYTES)
                    throw IOException("Photograph unavailable")
                body.byteStream().use { input -> temp.outputStream().use { output ->
                    val buffer = ByteArray(16_384)
                    var total = 0L
                    while (true) {
                        currentCoroutineContext().ensureActive()
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > PrivatePhotoStore.MAX_INPUT_BYTES) throw IOException("Photograph too large")
                        output.write(buffer, 0, count)
                    }
                } }
            }
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(temp.path, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0 ||
                bounds.outWidth.toLong() * bounds.outHeight > PrivatePhotoStore.MAX_PIXELS) throw IOException("Invalid photograph")
            return renderPhoto(temp, viewport)
        } finally { temp.delete() }
    }

    override fun load(url: String): Bitmap {
        val bytes = response(url).use {
            if (!it.isSuccessful) throw IOException("Map image unavailable")
            val body = it.body ?: throw IOException("Missing map image")
            if (body.contentLength() > 4L * 1024 * 1024) throw IOException("Map image too large")
            if (body.contentType()?.type != "image") throw IOException("Unexpected map media")
            body.byteStream().use { input ->
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(8_192)
                var count = input.read(buffer)
                while (count >= 0) {
                    if (output.size() + count > 4 * 1024 * 1024) throw IOException("Map image too large")
                    output.write(buffer, 0, count)
                    count = input.read(buffer)
                }
                output.toByteArray()
            }
        }
        val dimensions = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, dimensions)
        if (dimensions.outWidth !in 1..8_192 || dimensions.outHeight !in 1..8_192) throw IOException("Invalid map dimensions")
        val options = BitmapFactory.Options()
        while (maxOf(dimensions.outWidth, dimensions.outHeight) / options.inSampleSize.coerceAtLeast(1) > 1_600) {
            options.inSampleSize = options.inSampleSize.coerceAtLeast(1) * 2
        }
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options) ?: throw IOException("Invalid map image")
    }
}
