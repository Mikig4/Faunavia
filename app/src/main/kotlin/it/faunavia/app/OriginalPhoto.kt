package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapRegionDecoder
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.os.Build
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.IntSize
import androidx.core.graphics.createBitmap
import java.io.File
import kotlin.math.ceil
import kotlin.math.floor
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext

/** Render from native JPEG pixels. Only the viewport and one source tile occupy memory. */
@Suppress("DEPRECATION")
internal suspend fun renderPhoto(file: File, view: IntSize, detail: Boolean = false, pan: Offset = Offset.Zero): Bitmap {
    val reader = if (Build.VERSION.SDK_INT >= 31) BitmapRegionDecoder.newInstance(file.path)
        else BitmapRegionDecoder.newInstance(file.path, false)
    requireNotNull(reader)
    try {
        val w = reader.width
        val h = reader.height
        val scale = if (detail) 1f else minOf(view.width.toFloat() / w, view.height.toFloat() / h)
        val dx = (view.width - w * scale) / 2f
        val dy = (view.height - h * scale) / 2f
        val left = dx + pan.x.coerceIn(-maxOf(0f, -dx), maxOf(0f, -dx))
        val top = dy + pan.y.coerceIn(-maxOf(0f, -dy), maxOf(0f, -dy))
        val output = createBitmap(view.width, view.height)
        val canvas = Canvas(output)
        val paint = Paint(Paint.FILTER_BITMAP_FLAG)
        val startX = floor(maxOf(0f, -left / scale)).toInt()
        val startY = floor(maxOf(0f, -top / scale)).toInt()
        val endX = minOf(w, ceil((view.width - left) / scale).toInt())
        val endY = minOf(h, ceil((view.height - top) / scale).toInt())
        val options = BitmapFactory.Options().apply { inSampleSize = 1 }
        for (y in startY until endY step 1024) for (x in startX until endX step 1024) {
            currentCoroutineContext().ensureActive()
            val rect = Rect(x, y, minOf(x + 1024, endX), minOf(y + 1024, endY))
            val tile = requireNotNull(reader.decodeRegion(rect, options))
            try {
                canvas.drawBitmap(tile, null, RectF(left + rect.left * scale, top + rect.top * scale,
                    left + rect.right * scale, top + rect.bottom * scale), paint)
            } finally { tile.recycle() }
        }
        return output
    } finally { reader.recycle() }
}

@Composable
internal fun OriginalPhoto(file: File, description: String, imageTag: String, unavailableTag: String,
    modifier: Modifier, detail: Boolean = false, dimensions: IntSize = IntSize.Zero, onOpen: (() -> Unit)? = null) {
    var size by remember { mutableStateOf(IntSize.Zero) }
    var pan by remember(file, detail, size) { mutableStateOf(Offset.Zero) }
    var bitmap by remember(file) { mutableStateOf<Bitmap?>(null) }
    var failed by remember(file) { mutableStateOf(false) }
    LaunchedEffect(file, size, detail, pan) {
        if (size.width == 0 || size.height == 0) return@LaunchedEffect
        try {
            bitmap = withContext(Dispatchers.IO) { renderPhoto(file, size, detail, pan) }
            failed = false
        } catch (cancelled: CancellationException) { throw cancelled }
        catch (_: Exception) { bitmap = null; failed = true }
    }
    val gestures = if (detail) Modifier.pointerInput(size, dimensions) {
        val rangeX = maxOf(0f, (dimensions.width - size.width) / 2f)
        val rangeY = maxOf(0f, (dimensions.height - size.height) / 2f)
        detectDragGestures { change, delta ->
            change.consume()
            pan = Offset((pan.x + delta.x).coerceIn(-rangeX, rangeX), (pan.y + delta.y).coerceIn(-rangeY, rangeY))
        }
    } else Modifier
    Box(modifier.onSizeChanged { size = it }.then(gestures), contentAlignment = Alignment.Center) {
        val frame = bitmap
        if (frame != null) Image(frame.asImageBitmap(), description,
            Modifier.fillMaxSize().then(if (onOpen == null) Modifier else Modifier.clickable(onClick = onOpen)).testTag(imageTag), contentScale = ContentScale.FillBounds)
        else Text(if (failed) "Foto non leggibile" else "Caricamento…", Modifier.testTag(unavailableTag))
    }
}
