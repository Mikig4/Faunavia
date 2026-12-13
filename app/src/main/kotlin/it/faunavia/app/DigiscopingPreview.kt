package it.faunavia.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.SurfaceTexture
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.net.Uri
import android.os.SystemClock
import android.util.Size
import android.view.Gravity
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.Surface
import android.view.TextureView
import android.widget.FrameLayout
import androidx.core.graphics.createBitmap
import androidx.core.graphics.withTranslation
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt

/** Display transforms are applied after measuring the original camera frames. */
@SuppressLint("ViewConstructor") // Created exclusively by AndroidView with the selected lens and its callbacks.
internal class DigiscopingPreview(
    context: Context,
    private val choice: LensChoice,
    private val raw: Boolean,
    private val optic: ScopeOptic,
    private var compensation: Int,
    private val onEvent: (CameraEvent) -> Unit,
    private val onShutter: (ShutterState) -> Unit,
    private val onNotice: (String) -> Unit,
) : FrameLayout(context), TextureView.SurfaceTextureListener, SensorEventListener {
    private val main = android.os.Handler(android.os.Looper.getMainLooper())
    private val lens = choice.lens
    private val viewport = FrameLayout(context)
    private val texture = TextureView(context)
    private val stillSize = requireNotNull(if (raw) lens.raw else lens.jpeg)
    private val preferredSize = lens.preview(stillSize)
    private val baseline = lens.preview(stillSize, conservative = true)
    private var bufferSize = preferredSize
    private var renderer: FusionRenderer? = null
    private var generation = 0
    private val gate = SteadyShutter(optic)
    private var eyepiece = EyepieceMeter()
    private var spot: FramePoint? = null
    private var lastMetered = 0L
    private var alignmentHintShown = false
    private var camera: DigiscopingCamera? = null
    private var ready = false
    private var firstFrame = false
    private var disposed = false
    private var folder: Uri? = null
    private var burst = false
    private var processing = false
    private var lastTimestamp = 0L
    private var lastArrival = 0L
    private var previous: IntArray? = null
    private var detector: BinocularTracker? = null
    private var sampleBitmap: Bitmap? = null
    private var colors = IntArray(0)
    private var correction = PreviewCorrection(choice.ratio)
    private var tracking = false
    private var changedFrames = 0
    private var subject: DigiscopingSubject? = null
    private val sensors = context.getSystemService(SensorManager::class.java)
    private var gyroAt = 0L
    private var gyroX = 0f
    private var gyroY = 0f
    private val marker = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val markerRadius = 16f * resources.displayMetrics.density
    private var tap: FloatArray? = null
    private val gestures = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onSingleTapUp(e: MotionEvent): Boolean {
            tap = floatArrayOf(e.x, e.y)
            return true
        }
    })
    private val lostCheck = object : Runnable {
        override fun run() {
            val target = subject ?: return
            val remaining = target.expiresAt - SystemClock.uptimeMillis()
            if (remaining > 0) postDelayed(this, minOf(DigiscopingSubject.LOSS_MS, remaining))
            else clearSubject("Soggetto perso. Tocca per riagganciare.")
        }
    }
    private val deadline = Runnable { gate.tick(SystemClock.uptimeMillis()); onShutter(gate.state) }
    private val startupTimeout = Runnable {
        if (!disposed && !(ready && firstFrame)) {
            val surface = texture.surfaceTexture ?: return@Runnable
            when {
                bufferSize != baseline -> restart(surface, baseline, renderer != null)
                renderer != null -> directPreview(surface)
                else -> {
                    releaseCamera()
                    onEvent(CameraEvent.Failed("Il mirino non riceve immagini. Riprova o scegli un altro obiettivo."))
                }
            }
        }
    }

    init {
        keepScreenOn = true
        isClickable = true
        contentDescription = freeDescription
        addView(viewport, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        viewport.addView(texture, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        texture.scaleX = correction.scale
        texture.scaleY = correction.scale
        texture.surfaceTextureListener = this
    }

    private val displayDegrees: Int get() = (display?.rotation ?: Surface.ROTATION_0) * 90

    override fun onTouchEvent(event: MotionEvent): Boolean {
        val handled = gestures.onTouchEvent(event)
        return if (tap != null) performClick() else handled
    }

    override fun performClick(): Boolean {
        super.performClick()
        val p = tap ?: floatArrayOf(width / 2f, height / 2f)
        tap = null
        if (!ready || !firstFrame || disposed || gate.state == ShutterState.CAPTURING) return true
        p[0] -= viewport.left
        p[1] -= viewport.top
        if (p[0] !in 0f..viewport.width.toFloat() || p[1] !in 0f..viewport.height.toFloat()) return true
        val existing = selectedPoint()
        if (existing != null) {
            val shown = markerPosition(existing)
            if (abs(p[0] - shown[0]) <= markerRadius && abs(p[1] - shown[1]) <= markerRadius) {
                clearSubject("Inquadratura libera.")
                return true
            }
        }
        p[0] -= texture.left
        p[1] -= texture.top
        val inverse = Matrix()
        if (!texture.matrix.invert(inverse)) return true
        inverse.mapPoints(p)
        val w = analysisSize(texture.width, 256)
        val h = analysisSize(texture.height, 256)
        val bitmap = texture.getBitmap(w, h) ?: return true
        val pixels = IntArray(w * h)
        try { bitmap.getPixels(pixels, 0, w, 0, 0, w, h) } finally { bitmap.recycle() }
        luminance(pixels)
        val x = (p[0] * w / texture.width).roundToInt()
        val y = (p[1] * h / texture.height).roundToInt()
        clearSubject(null)
        if (!illuminatedTap(pixels, w, h, x, y)) {
            meter(eyepiece.point, tap = false)
            onNotice("Tocca dentro il cerchio illuminato.")
            return true
        }
        val point = FramePoint(x.toFloat() / w, y.toFloat() / h)
        spot = point
        meter(point, tap = true)
        subject = DigiscopingSubject.select(pixels, w, h, x, y, correction.offset, SystemClock.uptimeMillis())
        if (subject == null) {
            contentDescription = "Zona di misura selezionata"
            onNotice("Punto selezionato. Per seguirlo, tocca un dettaglio nitido.")
        } else {
            renderer?.subjectSize = Size(w, h)
            contentDescription = "Ricerca del soggetto selezionato"
            postDelayed(lostCheck, DigiscopingSubject.LOSS_MS)
        }
        invalidate()
        return true
    }

    private fun analysisSize(axis: Int, longest: Int) =
        (axis * longest.toFloat() / maxOf(texture.width, texture.height, 1)).roundToInt().coerceAtLeast(48)

    private fun luminance(pixels: IntArray) {
        for (i in pixels.indices) {
            val c = pixels[i]
            pixels[i] = (77 * (c shr 16 and 255) + 150 * (c shr 8 and 255) + 29 * (c and 255)) shr 8
        }
    }

    private fun selectedPoint(): FramePoint? = subject?.let {
        FramePoint(it.position.x / it.width, it.position.y / it.height)
    } ?: spot

    private fun meter(point: FramePoint, tap: Boolean) {
        lastMetered = SystemClock.uptimeMillis()
        camera?.meter(point.rotated(-lens.sensorRotation), tap)
    }

    private fun markerPosition(target: FramePoint): FloatArray {
        val point = floatArrayOf(target.x * texture.width, target.y * texture.height)
        texture.matrix.mapPoints(point)
        point[0] += texture.left
        point[1] += texture.top
        return point
    }

    override fun dispatchDraw(canvas: Canvas) {
        super.dispatchDraw(canvas)
        val target = selectedPoint() ?: return
        val (x, y) = markerPosition(target)
        val r = markerRadius
        canvas.withTranslation(viewport.left.toFloat(), viewport.top.toFloat()) {
            clipRect(0, 0, viewport.width, viewport.height)
            marker.color = Color.BLACK
            marker.strokeWidth = 3f * resources.displayMetrics.density
            drawRoundRect(x - r, y - r, x + r, y + r, 4f, 4f, marker)
            marker.color = if (subject?.confirmed == true) Color.rgb(224, 238, 175) else Color.WHITE
            marker.strokeWidth = resources.displayMetrics.density * 1.5f
            drawRoundRect(x - r, y - r, x + r, y + r, 4f, 4f, marker)
        }
    }

    private fun clearSubject(notice: String?) {
        removeCallbacks(lostCheck)
        subject = null
        spot = null
        renderer?.subjectSize = null
        previous = null
        if (gate.state == ShutterState.WAITING || gate.state == ShutterState.TIMED_OUT) stopWaiting()
        contentDescription = freeDescription
        invalidate()
        if (notice != null) {
            meter(eyepiece.point, tap = false)
            onNotice(notice)
        }
    }

    override fun onSensorChanged(event: SensorEvent) {
        val (x, y, z) = event.values
        if (x * x + y * y + z * z > 0.12f * 0.12f) {
            renderer?.movingUntil = SystemClock.elapsedRealtimeNanos() + 70_000_000L
        }
        val blend = if (event.timestamp - gyroAt in 1..150_000_000L) 0.30f else 1f
        gyroX += blend * (event.values[0] - gyroX)
        gyroY += blend * (event.values[1] - gyroY)
        gyroAt = event.timestamp
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit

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
        startStream(surface, preferredSize, enhanced = true)
    }

    private fun startStream(surface: SurfaceTexture, size: Size, enhanced: Boolean) {
        bufferSize = size
        requestLayout()
        lateinit var controller: DigiscopingCamera
        controller = DigiscopingCamera(context, lens, raw, choice.zoom, size.width.toFloat() / size.height, optic, compensation, unsupported = {
            if (camera === controller) {
                if (size != baseline) restart(surface, baseline, enhanced)
                else if (enhanced) directPreview(surface)
                else {
                    releaseCamera()
                    onEvent(CameraEvent.Failed("Combinazione di obiettivo e formato non disponibile."))
                }
            }
        }) { event ->
            when (event) {
                CameraEvent.Ready -> { ready = true; if (firstFrame) onEvent(event) }
                is CameraEvent.Focus, is CameraEvent.Metering -> onEvent(event)
                is CameraEvent.Saved, CameraEvent.SaveError -> {
                    subject?.let {
                        it.resumeAfterCapture(SystemClock.uptimeMillis())
                        contentDescription = "Ricerca del soggetto selezionato"
                        postDelayed(lostCheck, DigiscopingSubject.LOSS_MS)
                        invalidate()
                    }
                    gate.reset()
                    onShutter(gate.state)
                    onEvent(event)
                }
                is CameraEvent.Failed -> { removeCallbacks(startupTimeout); ready = false; stopWaiting(); onEvent(event) }
                is CameraEvent.Tracking -> Unit
            }
        }
        camera = controller
        sensors.getDefaultSensor(Sensor.TYPE_GYROSCOPE)?.let { sensors.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME) }
        if (enhanced) {
            val rotate = lens.sensorRotation % 180 != 0
            surface.setDefaultBufferSize(if (rotate) size.height else size.width, if (rotate) size.width else size.height)
            val pipeline = FusionRenderer(Surface(surface), size, rotate, onInput = { input ->
                main.post { if (camera === controller) controller.open(input) else input.release() }
            }, onFailure = {
                main.post { if (camera === controller) directPreview(surface) }
            })
            renderer = pipeline
            pipeline.start()
        } else {
            surface.setDefaultBufferSize(size.width, size.height)
            controller.open(Surface(surface))
        }
        postDelayed(startupTimeout, 10000)
    }

    private fun directPreview(surface: SurfaceTexture) {
        onNotice("Fusione non disponibile. Mirino diretto attivo.")
        restart(surface, bufferSize, enhanced = false)
    }

    private fun restart(surface: SurfaceTexture, size: Size, enhanced: Boolean) {
        val pipeline = renderer
        renderer = null
        releaseCamera()
        val ticket = generation
        val resume = {
            if (!disposed && generation == ticket && texture.surfaceTexture === surface) startStream(surface, size, enhanced)
        }
        if (pipeline == null) resume() else pipeline.close { main.post { resume() } }
    }

    override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) = Unit

    override fun onSurfaceTextureUpdated(surface: SurfaceTexture) {
        val active = camera ?: return
        if (!firstFrame) { firstFrame = true; if (ready) onEvent(CameraEvent.Ready) }
        val pipeline = renderer
        val measurement = pipeline?.latest
        if (pipeline != null && measurement == null) return
        val arrival = measurement?.arrival ?: SystemClock.uptimeMillis()
        val stamp = measurement?.stamp ?: surface.timestamp
        if (!ready || processing || stamp <= lastTimestamp || disposed || gate.state == ShutterState.CAPTURING) return
        if (measurement == null && arrival - lastArrival < 25) return
        val dt = (stamp - lastTimestamp) / 1_000_000
        val gap = arrival - lastArrival
        lastTimestamp = stamp
        lastArrival = arrival
        val selected = subject
        val near = selected?.position
        val w = selected?.width ?: measurement?.width ?: analysisSize(texture.width, 144)
        val h = selected?.height ?: measurement?.height ?: analysisSize(texture.height, 144)
        val old: IntArray?
        val pixels: IntArray?
        if (measurement == null) {
            var bitmap = sampleBitmap
            if (bitmap == null || bitmap.width != w || bitmap.height != h) {
                bitmap = createBitmap(w, h)
                sampleBitmap = bitmap
                detector = BinocularTracker(w, h)
                colors = IntArray(w * h)
                previous = null
            }
            texture.getBitmap(bitmap).getPixels(colors, 0, w, 0, 0, w, h)
            old = previous
            pixels = colors
        } else {
            old = null
            pixels = measurement.subjectLuma
            if (selected != null && (pixels == null || measurement.width != w || measurement.height != h)) return
        }
        val continuous = dt in 1..120 && gap <= 120
        fun applyMotion(delta: ImageShift?, match: ImageShift?, field: FramePoint?) {
            if (active !== camera || disposed) return
            processing = false
            if (selected !== subject) return
            if (measurement == null && pixels != null) {
                previous = pixels
                colors = old ?: IntArray(pixels.size)
            }
            val now = SystemClock.uptimeMillis()
            val fresh = now - arrival <= 100
            val turnSpeed = if (SystemClock.elapsedRealtimeNanos() - gyroAt in 0..150_000_000L) hypot(gyroX, gyroY) else 0f
            val shift = if (selected == null) {
                if (spot == null && fresh && gate.state == ShutterState.READY && eyepiece.update(field)) {
                    meter(eyepiece.point, tap = false)
                    if (!alignmentHintShown && eyepiece.point != frameCenter) {
                        alignmentHintShown = true
                        onNotice("Centra il cerchio spostando il telefono sull’oculare.")
                    }
                }
                val scene = delta.takeIf { fresh }
                movePreview(correction.free(scene, dt, w, h, turning = turnSpeed > 0.12f))
                scene
            } else {
                val wasConfirmed = selected.confirmed
                val motion = selected.observe(match, arrival, continuous, now - arrival)
                if (selected.confirmed) {
                    if (selected.leavingFrame(now, correction.margin, turning = turnSpeed > 0.20f)) {
                        clearSubject("Inquadratura libera.")
                        return
                    }
                    movePreview(correction.hold(selected.desiredOffset))
                    val last = spot
                    val point = selectedPoint()
                    if (last != null && point != null && now - lastMetered >= 350 &&
                        hypot(last.x - point.x, last.y - point.y) >= .055f && gate.state != ShutterState.CAPTURING) {
                        spot = point
                        meter(point, tap = false)
                    }
                } else {
                    movePreview(correction.free(null, dt, w, h, turning = true))
                }
                if (selected.confirmed != wasConfirmed) {
                    contentDescription = if (selected.confirmed) "Soggetto agganciato" else "Ricerca del soggetto selezionato"
                }
                invalidate()
                motion
            }
            val found = shift != null
            changedFrames = if (found != tracking) changedFrames + 1 else 0
            if (changedFrames >= 3) {
                tracking = found
                changedFrames = 0
                onEvent(CameraEvent.Tracking(found))
            }
            if (gate.state == ShutterState.WAITING) {
                gate.tick(now)
                val consecutive = selected != null || measurement == null || abs(dt - measurement.dt) <= 1
                gate.sample(arrival, shift.takeIf { continuous && consecutive }, dt, active.exposureMs, active.readiness)
                if (gate.state != ShutterState.WAITING) {
                    onShutter(gate.state)
                    if (gate.state == ShutterState.CAPTURING) takePhoto()
                }
            }
        }
        if (measurement != null && selected == null) {
            applyMotion(measurement.scene, null, measurement.eyepiece)
            return
        }
        val tracker = detector
        processing = true
        DigiscopingCamera.worker.post {
            if (measurement == null && pixels != null) luminance(pixels)
            val match = if (selected != null && near != null && pixels != null) selected.locate(pixels, near) else null
            val scene = if (selected == null && old != null && pixels != null && continuous) tracker?.motion(old, pixels) else null
            val field = if (selected == null && pixels != null) eyepieceCenter(pixels, w, h) else null
            main.post { applyMotion(scene, match, field) }
        }
    }

    private fun movePreview(offset: ImageShift) {
        val x = offset.x * texture.width * correction.scale
        val y = offset.y * texture.height * correction.scale
        val (dx, dy) = when (displayDegrees) {
            90 -> y to -x
            180 -> -x to -y
            270 -> -y to x
            else -> x to y
        }
        texture.translationX = dx
        texture.translationY = dy
    }

    fun toggleFocus() { camera?.toggleFocus() }

    fun compensate(steps: Int) {
        if (steps == compensation) return
        compensation = steps
        camera?.compensate(steps)
    }

    fun arm(destination: Uri?, burstMode: Boolean = false) {
        if (!ready || !firstFrame || gate.state == ShutterState.CAPTURING) return
        folder = destination
        burst = burstMode
        camera?.prepareShutter()
        gate.arm(SystemClock.uptimeMillis(), subject = subject != null)
        onShutter(gate.state)
        removeCallbacks(deadline)
        postDelayed(deadline, gate.timeoutMs)
    }

    fun force() {
        if (gate.state != ShutterState.TIMED_OUT) return
        if (subject?.confirmed == false) { clearSubject("Soggetto perso. Tocca per riagganciare."); return }
        gate.force()
        onShutter(gate.state)
        takePhoto()
    }

    private fun takePhoto() {
        removeCallbacks(deadline)
        removeCallbacks(lostCheck)
        val point = selectedPoint() ?: eyepiece.point.takeUnless { it == frameCenter }
        val area = point?.rotated(-lens.sensorRotation)
            ?.toStill(bufferSize.width.toFloat() / bufferSize.height, stillSize.width.toFloat() / stillSize.height)
        camera?.capture((lens.sensorRotation - displayDegrees + 360) % 360, folder, burst, area)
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
        generation++
        renderer?.close()
        renderer = null
        removeCallbacks(deadline)
        removeCallbacks(startupTimeout)
        sensors.unregisterListener(this)
        gyroAt = 0
        clearSubject(null)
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
        correction = PreviewCorrection(choice.ratio)
        eyepiece = EyepieceMeter()
        texture.translationX = 0f
        texture.translationY = 0f
        gate.reset()
    }

    fun dispose() { disposed = true; keepScreenOn = false; releaseCamera() }

    private companion object {
        const val freeDescription = "Tocca il soggetto per regolare fuoco e luce"
    }
}
