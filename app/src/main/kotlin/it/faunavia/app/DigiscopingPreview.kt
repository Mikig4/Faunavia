package it.faunavia.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.SurfaceTexture
import android.net.Uri
import android.os.SystemClock
import android.view.Gravity
import android.view.Surface
import android.view.TextureView
import android.widget.FrameLayout
import androidx.core.graphics.createBitmap
import kotlin.math.min
import kotlin.math.roundToInt

/** Sample the underlying TextureView. View-level translation/rotation is applied only by its parent compositor. */
@SuppressLint("ViewConstructor") // Created exclusively by AndroidView with the selected lens and its callbacks.
internal class DigiscopingPreview(
    context: Context,
    private val lens: DigiscopingLens,
    private val raw: Boolean,
    private val zoom: Float,
    private val onEvent: (CameraEvent) -> Unit,
    private val onShutter: (ShutterState) -> Unit,
) : FrameLayout(context), TextureView.SurfaceTextureListener {
    private val viewport = FrameLayout(context)
    private val texture = TextureView(context)
    private val bufferSize = lens.preview(requireNotNull(if (raw) lens.raw else lens.jpeg))
    private val gate = SteadyShutter()
    private var camera: DigiscopingCamera? = null
    private var ready = false
    private var firstFrame = false
    private var disposed = false
    private var folder: Uri? = null
    private var processing = false
    private var lastTimestamp = 0L
    private var lastArrival = 0L
    private var previous: IntArray? = null
    private var detector: BinocularTracker? = null
    private var sampleBitmap: Bitmap? = null
    private var colors = IntArray(0)
    private var correction = PreviewCorrection()
    private var tracking = false
    private var changedFrames = 0
    private val deadline = Runnable { gate.tick(SystemClock.uptimeMillis()); onShutter(gate.state) }
    private val startupTimeout = Runnable {
        if (!disposed && !(ready && firstFrame)) {
            releaseCamera()
            onEvent(CameraEvent.Failed("Il mirino non riceve immagini. Riprova o scegli un altro obiettivo."))
        }
    }

    init {
        addView(viewport, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        viewport.addView(texture, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        texture.scaleX = STABILIZED_SCALE
        texture.scaleY = STABILIZED_SCALE
        texture.surfaceTextureListener = this
    }

    private val displayDegrees: Int get() = (display?.rotation ?: Surface.ROTATION_0) * 90

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val width = MeasureSpec.getSize(widthMeasureSpec)
        val height = MeasureSpec.getSize(heightMeasureSpec)
        val sensorQuarterTurn = lens.sensorRotation % 180 != 0
        val baseWidth = if (sensorQuarterTurn) bufferSize.height else bufferSize.width
        val baseHeight = if (sensorQuarterTurn) bufferSize.width else bufferSize.height
        val sideways = displayDegrees % 180 != 0
        val w = if (sideways) baseHeight else baseWidth
        val h = if (sideways) baseWidth else baseHeight
        val scale = min(width.toFloat() / w, height.toFloat() / h)
        // AndroidView may measure only once. Size both children before FrameLayout measures them.
        viewport.layoutParams.width = (w * scale).roundToInt()
        viewport.layoutParams.height = (h * scale).roundToInt()
        texture.layoutParams.width = (baseWidth * scale).roundToInt()
        texture.layoutParams.height = (baseHeight * scale).roundToInt()
        texture.rotation = -displayDegrees.toFloat()
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) {
        if (disposed) return
        val controller = DigiscopingCamera(context, lens, raw, zoom) { event ->
            when (event) {
                CameraEvent.Ready -> { ready = true; if (firstFrame) onEvent(event) }
                CameraEvent.Saved, CameraEvent.SaveError -> { gate.reset(); onShutter(gate.state); onEvent(event) }
                is CameraEvent.Failed -> { removeCallbacks(startupTimeout); ready = false; stopWaiting(); onEvent(event) }
                is CameraEvent.Tracking -> Unit
            }
        }
        camera = controller
        surface.setDefaultBufferSize(controller.previewSize.width, controller.previewSize.height)
        controller.open(Surface(surface))
        postDelayed(startupTimeout, 10000)
    }

    override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) = Unit

    override fun onSurfaceTextureUpdated(surface: SurfaceTexture) {
        val active = camera ?: return
        if (!firstFrame) { firstFrame = true; if (ready) onEvent(CameraEvent.Ready) }
        val arrival = SystemClock.uptimeMillis()
        val stamp = surface.timestamp
        if (!ready || processing || stamp <= lastTimestamp || arrival - lastArrival < 25 || disposed) return
        val dt = (stamp - lastTimestamp) / 1_000_000
        val gap = arrival - lastArrival
        lastTimestamp = stamp
        lastArrival = arrival
        val w = if (texture.width >= texture.height) 144 else (144f * texture.width / texture.height).roundToInt().coerceAtLeast(48)
        val h = if (texture.height >= texture.width) 144 else (144f * texture.height / texture.width).roundToInt().coerceAtLeast(48)
        var bitmap = sampleBitmap
        if (bitmap == null || bitmap.width != w || bitmap.height != h) {
            bitmap = createBitmap(w, h)
            sampleBitmap = bitmap
            detector = BinocularTracker(w, h)
            colors = IntArray(w * h)
            previous = null
        }
        val sampled = texture.getBitmap(bitmap)
        sampled.getPixels(colors, 0, w, 0, 0, w, h)
        val old = previous
        val tracker = requireNotNull(detector)
        val pixels = colors
        processing = true
        DigiscopingCamera.worker.post {
            for (i in pixels.indices) {
                val color = pixels[i]
                pixels[i] = (77 * (color shr 16 and 255) + 150 * (color shr 8 and 255) + 29 * (color and 255)) shr 8
            }
            val delta = if (old != null && dt in 1..120 && gap <= 120) tracker.motion(old, pixels) else null
            post applyMotion@{
                if (active !== camera || disposed) return@applyMotion
                processing = false
                previous = pixels
                colors = old ?: IntArray(pixels.size)
                val now = SystemClock.uptimeMillis()
                val fresh = now - arrival <= 100
                val shift = if (fresh) delta else null
                val found = shift != null
                changedFrames = if (found != tracking) changedFrames + 1 else 0
                if (changedFrames >= 3) {
                    tracking = found
                    changedFrames = 0
                    onEvent(CameraEvent.Tracking(found))
                }
                val offset = correction.update(shift, dt, w, h)
                movePreview(offset, w, h)
                if (gate.state == ShutterState.WAITING) {
                    gate.tick(now)
                    gate.sample(arrival, shift, dt, active.exposureMs)
                    if (gate.state != ShutterState.WAITING) {
                        onShutter(gate.state)
                        if (gate.state == ShutterState.CAPTURING) takePhoto()
                    }
                }
            }
        }
    }

    private fun movePreview(offset: ImageShift, w: Int, h: Int) {
        val x = offset.x * texture.width * STABILIZED_SCALE / w
        val y = offset.y * texture.height * STABILIZED_SCALE / h
        val (dx, dy) = when (displayDegrees) {
            90 -> y to -x
            180 -> -x to -y
            270 -> -y to x
            else -> x to y
        }
        texture.translationX = dx
        texture.translationY = dy
    }

    fun arm(destination: Uri?) {
        if (!ready || !firstFrame || gate.state == ShutterState.CAPTURING) return
        folder = destination
        gate.arm(SystemClock.uptimeMillis())
        onShutter(gate.state)
        removeCallbacks(deadline)
        postDelayed(deadline, 2000)
    }

    fun force() {
        if (gate.state != ShutterState.TIMED_OUT) return
        gate.force()
        onShutter(gate.state)
        takePhoto()
    }

    private fun takePhoto() {
        removeCallbacks(deadline)
        camera?.capture((lens.sensorRotation - displayDegrees + 360) % 360, folder)
    }

    fun stopWaiting() {
        removeCallbacks(deadline)
        gate.reset()
        onShutter(gate.state)
    }

    override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
        releaseCamera()
        return true
    }

    private fun releaseCamera() {
        removeCallbacks(deadline)
        removeCallbacks(startupTimeout)
        camera?.close()
        camera = null
        ready = false
        firstFrame = false
        tracking = false
        changedFrames = 0
        processing = false
        previous = null
        lastTimestamp = 0
        lastArrival = 0
        sampleBitmap = null
        correction = PreviewCorrection()
        texture.translationX = 0f
        texture.translationY = 0f
        gate.reset()
    }

    fun dispose() { disposed = true; releaseCamera() }
}
