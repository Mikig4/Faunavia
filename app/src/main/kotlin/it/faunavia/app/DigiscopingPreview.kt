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
    private val onShutter: (ShutterState, EyeWait?) -> Unit,
    private val onNotice: (String) -> Unit,
    private val onSpecies: (SpeciesView?) -> Unit = {},
    private val video: VideoCaptureModel? = null,
) : FrameLayout(context), TextureView.SurfaceTextureListener, SensorEventListener {
    private val main = android.os.Handler(android.os.Looper.getMainLooper())
    private val lens = choice.lens
    private val viewport = FrameLayout(context)
    private val texture = TextureView(context)
    private val stillSize = requireNotNull(if (raw) lens.raw else lens.jpeg)
    private val videoSizes = if (video == null) emptyList() else lens.videoSizes
    private val preferredSize = videoSizes.firstOrNull() ?: lens.preview(stillSize)
    private val baseline = videoSizes.lastOrNull() ?: lens.preview(stillSize, conservative = true)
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
    private var mode = PhotoMode.SINGLE
    private var merging = false
    private var automatic = DigiscopingAutoTarget()
    private var eyeWorker: BirdEyeWorker? = null
    private var detail: DigiscopingAutoTarget.Reading? = null
    private val eyeGate = EyeGate()
    private var visibleEye: DigiscopingAutoTarget.Reading? = null
    private val receipts = CaptureReceipts()
    private var opportunity: SecondShot? = null
    private var scout: AnimalScout? = null
    private var animal: AnimalHint? = null
    private var scanning = false
    private var eyeUnavailable = false
    private var movement: MovementCue? = null
    private var hint: MovementHint? = null
    private var detailed = true
    private var classifier: SpeciesWorker? = null
    private val identity = SpeciesTrack()
    private var identityRegion: AnimalHint? = null
    private var identityEpoch = 0L
    private var lastAnimalAt = -1L
    private val expireSpecies = Runnable { onSpecies(null) }
    private var armedTarget: Long? = null
    private var metered = frameCenter
    private val motion = ShutterMotion()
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
    private val deadline = Runnable {
        gate.tick(SystemClock.uptimeMillis())
        publishShutter()
    }

    private fun publishShutter() {
        if (gate.state == ShutterState.TIMED_OUT && opportunity != null) {
            stopWaiting()
            return
        }
        onShutter(gate.state, eyeGate.wait)
    }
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
        metered = point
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
        val manual = selectedPoint()
        val eyePoint = visibleEye?.point
        val showHints = manual == null && eyePoint == null && gate.state == ShutterState.READY
        val outline = animal?.takeIf { showHints }
        val cue = hint?.takeIf { showHints }
        val target = eyePoint ?: manual ?: outline?.point ?: cue?.point ?: detail?.point ?: return
        val (x, y) = markerPosition(target)
        val r = if (manual != null && eyePoint == null) markerRadius else markerRadius * .60f
        canvas.withTranslation(viewport.left.toFloat(), viewport.top.toFloat()) {
            clipRect(0, 0, viewport.width, viewport.height)
            if (outline != null) {
                val p = outline.point
                val a = markerPosition(FramePoint(p.x - outline.width / 2, p.y - outline.height / 2))
                val b = markerPosition(FramePoint(p.x + outline.width / 2, p.y + outline.height / 2))
                val rx = maxOf(r, abs(a[0] - b[0]) / 2)
                val ry = maxOf(r, abs(a[1] - b[1]) / 2)
                val length = minOf(r, minOf(rx, ry) * .55f)
                marker.color = Color.rgb(255, 195, 76)
                marker.strokeWidth = resources.displayMetrics.density * 2f
                for (i in 0..3) {
                    val dx = if (i < 2) 1 else -1
                    val dy = if (i % 2 == 0) 1 else -1
                    val cx = x + dx * rx
                    val cy = y + dy * ry
                    drawLine(cx, cy, cx - dx * length, cy, marker)
                    drawLine(cx, cy, cx, cy - dy * length, marker)
                }
                return@withTranslation
            }
            if (cue != null) {
                val now = SystemClock.uptimeMillis()
                marker.color = Color.argb((255 * cue.alpha(now)).roundToInt(), 255, 195, 76)
                marker.strokeWidth = resources.displayMetrics.density * 2f
                val sweep = if (cue.fresh(now)) 42f else 20f
                for (i in 0..3) drawArc(x - r, y - r, x + r, y + r, i * 90f + 45f - sweep / 2, sweep, false, marker)
                return@withTranslation
            }
            if (manual == null || eyePoint != null) {
                val eye = eyePoint != null
                marker.color = when {
                    !eye -> Color.argb(190, 224, 238, 175)
                    eyeGate.sharp -> Color.rgb(93, 255, 117)
                    else -> Color.rgb(79, 235, 231)
                }
                marker.strokeWidth = resources.displayMetrics.density * 1.5f
                if (eye) drawRoundRect(x - r, y - r, x + r, y + r, 4f, 4f, marker)
                else drawCircle(x, y, r, marker)
                return@withTranslation
            }
            marker.color = Color.BLACK
            marker.strokeWidth = 3f * resources.displayMetrics.density
            drawRoundRect(x - r, y - r, x + r, y + r, 4f, 4f, marker)
            marker.color = if (subject?.confirmed == true) Color.rgb(224, 238, 175) else Color.WHITE
            marker.strokeWidth = resources.displayMetrics.density * 1.5f
            drawRoundRect(x - r, y - r, x + r, y + r, 4f, 4f, marker)
        }
    }

    fun setIdentification(highResolution: Boolean, enabled: Boolean, worldwide: Boolean) {
        if (disposed) return
        if (detailed != highResolution) {
            detailed = highResolution
            renderer?.requestTile = null
            scout?.let { DigiscopingCamera.worker.post { it.reset() } }
            clearIdentity()
        }
        if (enabled == (classifier != null) && (!enabled || classifier?.worldwide == worldwide)) return
        renderer?.requestTile = null
        scout?.let { DigiscopingCamera.worker.post { it.reset() } }
        clearIdentity()
        classifier?.close()
        classifier = null
        if (enabled) {
            val assets = context.applicationContext.assets
            lateinit var worker: SpeciesWorker
            worker = SpeciesWorker(worldwide = worldwide, create = {
                if (worldwide) OfflineSpecies(assets) {
                    main.post {
                        if (!disposed && classifier === worker) onNotice("Controllo europeo non disponibile. Resta attiva la fauna mondiale.")
                    }
                } else OnDeviceSpecies(assets)
            }, unavailable = {
                main.post {
                    if (!disposed && classifier === worker) {
                        clearIdentity()
                        onNotice(if (worldwide) "Modello mondiale non disponibile. Prova Uccelli europei."
                            else "Specie non disponibili. Restano le sagome.")
                    }
                }
            })
            classifier = worker
        }
    }

    private fun clearIdentity() {
        identityEpoch++
        lastAnimalAt = -1
        identityRegion = null
        removeCallbacks(expireSpecies)
        classifier?.reset()
        if (identity.view != null) {
            identity.reset()
            onSpecies(null)
        }
    }

    private fun identify(animalNow: AnimalHint?, crop: AnimalCrop?, at: Long) {
        val worker = classifier ?: return
        if (animalNow == null || (!worker.worldwide && !animalNow.bird)) {
            if (lastAnimalAt >= 0L) clearIdentity()
            return
        }
        if (identityRegion?.let { !sameSubject(it, animalNow) } == true) clearIdentity()
        identityRegion = animalNow
        lastAnimalAt = at
        if (crop == null || !sameSubject(crop.hint, animalNow)) return
        val epoch = identityEpoch
        worker.offer(crop) { reading ->
            main.post {
                val now = SystemClock.uptimeMillis()
                if (!disposed && classifier === worker && gate.state == ShutterState.READY &&
                    now - lastAnimalAt in 0..160 && epoch == identityEpoch &&
                    selectedPoint()?.let { identityRegion?.covers(it) } != false &&
                    identity.accept(reading, identityRegion, now)) {
                    if (reading.hint.source != RegionSource.DETECTOR &&
                        (reading.guesses.firstOrNull()?.score ?: 0f) >= .45f &&
                        identity.view?.previous?.guesses?.firstOrNull()?.scientific != reading.guesses.firstOrNull()?.scientific) {
                        scout?.let { DigiscopingCamera.worker.post { it.confirmInspection(reading.at) } }
                    }
                    onSpecies(identity.view)
                    removeCallbacks(expireSpecies)
                    postDelayed(expireSpecies, 3000)
                }
            }
        }
    }

    fun setAnimalHints(enabled: Boolean) {
        if (disposed || enabled == (scout != null)) return
        clearIdentity()
        renderer?.requestTile = null
        scout?.close()
        scout = null
        animal = null
        if (enabled) {
            val assets = context.applicationContext.assets
            lateinit var worker: AnimalScout
            worker = AnimalScout(create = { OnDeviceAnimals(assets) }, unavailable = {
                main.post {
                    if (!disposed && scout === worker) {
                        animal = null
                        invalidate()
                        onNotice("Ricerca delle sagome non disponibile.")
                    }
                }
            })
            scout = worker
        }
        invalidate()
    }

    fun setMovementHints(enabled: Boolean) {
        if (disposed || enabled == (movement != null)) return
        movement = if (enabled) MovementCue() else null
        hint = null
        invalidate()
    }

    fun setEyePriority(enabled: Boolean) {
        if (disposed || enabled == (eyeWorker != null)) return
        if (gate.state == ShutterState.WAITING || gate.state == ShutterState.TIMED_OUT) stopWaiting()
        eyeUnavailable = false
        eyeWorker?.close()
        eyeWorker = null
        if (enabled) {
            val assets = context.applicationContext.assets
            lateinit var worker: BirdEyeWorker
            worker = BirdEyeWorker(create = { OnDeviceBirdEyes(assets) }, unavailable = {
                main.post {
                    if (!disposed && eyeWorker === worker) {
                        eyeUnavailable = true
                        if (eyeGate.wait != null) stopWaiting()
                        onNotice("Occhio non disponibile. Il volume scatta subito.")
                    }
                }
            })
            eyeWorker = worker
        }
        forgetDetail()
        invalidate()
    }

    private fun forgetDetail() {
        automatic = DigiscopingAutoTarget()
        detail = null
        renderer?.eyeHint = null
        visibleEye = null
        hint = null
        eyeGate.reset()
        animal = null
        if (subject == null && spot == null) contentDescription = freeDescription
        armedTarget = null
        motion.reset()
    }

    private fun clearSubject(notice: String?) {
        removeCallbacks(lostCheck)
        clearIdentity()
        renderer?.requestTile = null
        renderer?.requestColor = false
        scout?.let { DigiscopingCamera.worker.post { it.reset() } }
        subject = null
        spot = null
        forgetDetail()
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
        if (video != null && videoSizes.isEmpty()) {
            onEvent(CameraEvent.Failed("Questo obiettivo non offre video compatibili. Scegline un altro."))
            return
        }
        startStream(surface, preferredSize, enhanced = true)
    }

    private fun startStream(surface: SurfaceTexture, size: Size, enhanced: Boolean) {
        bufferSize = size
        requestLayout()
        lateinit var controller: DigiscopingCamera
        controller = DigiscopingCamera(context, lens, raw, choice.zoom, size.width.toFloat() / size.height, optic, compensation, video, size, unsupported = {
            if (camera === controller) {
                if (size != baseline) restart(surface, baseline, enhanced)
                else if (enhanced) directPreview(surface)
                else {
                    releaseCamera()
                    onEvent(CameraEvent.Failed(if (video == null) "Combinazione di obiettivo e formato non disponibile."
                        else "Video non disponibile. Controlla lo spazio o scegli un altro obiettivo."))
                }
            }
        }) { event ->
            when (event) {
                CameraEvent.Ready -> { ready = true; if (firstFrame) onEvent(event) }
                is CameraEvent.Focus, is CameraEvent.Metering -> onEvent(event)
                CameraEvent.Merging -> {
                    merging = true
                    onEvent(event)
                }
                is CameraEvent.Saved, CameraEvent.SaveError, CameraEvent.Missed -> {
                    merging = false
                    val result = receipts.finish(event)
                    if (opportunity == null && !receipts.pending) finishCapture()
                    if (result != null) onEvent(result)
                    else if (event == CameraEvent.SaveError) onNotice("Prima foto salvata. Seconda non salvata.")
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
        if (!ready || processing || stamp <= lastTimestamp || disposed || (gate.state == ShutterState.CAPTURING && !merging)) return
        if (measurement == null && arrival - lastArrival < 25) return
        val dt = (stamp - lastTimestamp) / 1_000_000
        val gap = arrival - lastArrival
        lastTimestamp = stamp
        lastArrival = arrival
        val selected = subject
        val finder = automatic
        val automaticEnabled = selected == null && spot == null
        val manualPoint = selectedPoint()
        val inspectSelection = manualPoint != null && classifier != null && gate.state == ShutterState.READY
        val center = manualPoint ?: eyepiece.point
        val cues = movement
        val animals = scout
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
            if (selected == null && maxOf(w, h) != 144) return
        }
        val continuous = dt in 1..120 && gap <= 120
        fun turning() = SystemClock.elapsedRealtimeNanos() - gyroAt in 0..150_000_000L && hypot(gyroX, gyroY) > .12f
        fun applyMotion(
            delta: ImageShift?, match: ImageShift?, field: FramePoint?, reading: DigiscopingAutoTarget.Reading?,
            quality: Float = Float.NaN, cue: MovementHint? = null, candidate: AnimalHint? = null,
            crop: AnimalCrop? = null, inspection: AnimalHint? = null,
        ) {
            if (active !== camera || disposed) return
            processing = false
            if (selected !== subject || finder !== automatic) return
            if (measurement == null && pixels != null) {
                previous = pixels
                colors = old ?: IntArray(pixels.size)
            }
            val now = SystemClock.uptimeMillis()
            val fresh = now - arrival <= 100
            val isTurning = turning()
            val shift = if (selected == null) {
                val previous = detail
                detail = reading.takeIf { automaticEnabled && fresh && !isTurning }
                if (previous?.id != detail?.id) motion.reset()
                if (previous?.point != detail?.point || previous?.eye != detail?.eye) invalidate()
                if (automaticEnabled && previous?.eye != detail?.eye) {
                    contentDescription = if (detail?.eye == true) "Occhio individuato" else freeDescription
                }
                val point = detail?.point
                if (automaticEnabled && fresh && gate.state != ShutterState.CAPTURING) {
                    if (eyepiece.update(field) && !alignmentHintShown && eyepiece.point != frameCenter) {
                        alignmentHintShown = true
                        onNotice("Centra il cerchio spostando il telefono sull’oculare.")
                    }
                    val target = point ?: eyepiece.point
                    val threshold = if (detail?.eye == true) .03f else .055f
                    if ((detail == null || point != null) && now - lastMetered >= 350 &&
                        hypot(metered.x - target.x, metered.y - target.y) >= threshold) {
                        meter(target, tap = false)
                    }
                }
                val scene = delta.takeIf { fresh && !isTurning }
                // Follow deliberate pans even if a detailed subject was temporarily still visible.
                movePreview(correction.free(detail?.shift ?: scene, dt, w, h, turning = isTurning))
                if (detail != null) detail?.shift else scene
            } else {
                val wasConfirmed = selected.confirmed
                val motion = selected.observe(match, arrival, continuous, now - arrival)
                if (selected.confirmed) {
                    if (selected.leavingFrame(now, correction.margin, turning = isTurning)) {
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
            val consecutive = selected != null || detail != null || measurement == null || abs(dt - measurement.dt) <= 1
            val usable = shift.takeIf { continuous && consecutive }
            motion.observe(arrival, usable, dt)
            val found = shift != null
            changedFrames = if (found != tracking) changedFrames + 1 else 0
            if (changedFrames >= 3) {
                tracking = found
                changedFrames = 0
                onEvent(CameraEvent.Tracking(found))
            }
            val wasSharp = eyeGate.sharp
            val previousEye = visibleEye
            val previousCue = hint
            val previousAnimal = animal
            val before = eyeGate.wait
            if (gate.state == ShutterState.WAITING) {
                gate.tick(now)
                if (gate.state == ShutterState.TIMED_OUT) { publishShutter(); return }
            }
            val valid = continuous && fresh && !isTurning && selected?.confirmed != false
            visibleEye = reading?.takeIf { valid && it.eye && it.point != null }
            pipeline?.eyeHint = visibleEye?.point
            hint = cue?.takeIf { valid && movement === cues && visibleEye == null }
            val searching = valid && scout === animals && gate.state == ShutterState.READY
            // Private identification history must not prolong an on-screen box or drive AF or the shutter.
            // A tap restricts classification, but never substitutes its crop for the focus point.
            animal = candidate?.takeIf { searching && automaticEnabled }
            val aimed = selectedPoint()
            val area = (candidate ?: inspection)?.takeIf { searching && (aimed == null || it.covers(aimed)) }
            identify(area, crop, arrival)
            // Global motion belongs to the two consecutive GL samples, even if the worker skipped one.
            val scene = delta?.takeIf { valid && measurement != null && measurement.dt in 1..120 }
            // Compare speeds even when GL rendered more frames than the subject tracker processed.
            val factor = 144f / maxOf(w, h) * dt / (measurement?.dt ?: dt).coerceAtLeast(1)
            val follow = opportunity
            if (follow != null && !follow.follows(arrival, displayDegrees, isTurning,
                    delta?.takeIf { continuous }?.let { ImageShift(it.x * factor, it.y * factor) }, dt, visibleEye)) {
                stopWaiting()
                return
            }
            val eyeReady = if (gate.state == ShutterState.CAPTURING) false else eyeGate.observe(
                visibleEye, arrival, quality, scene?.let { ImageShift(it.x * factor, it.y * factor) },
                dt, active.exposureMs, active.readiness,
            ) { id, score, stable ->
                val settled = stable && active.readiness == ScopeReadiness.READY
                active.canCapture && follow != null && follow.settled(score, settled) {
                    active.refineEye(id, stamp, score, settled)
                }
            }
            if (eyeGate.wait == EyeWait.LOST) active.resetEyeFocus()
            if (previousAnimal != animal || hint != null || previousCue != null || previousEye?.point != visibleEye?.point || wasSharp != eyeGate.sharp) invalidate()
            if (gate.state == ShutterState.WAITING) {
                val strict = eyeGate.wait != null
                if (!strict && armedTarget == null && detail?.point != null) armedTarget = detail?.id
                val sameDetail = armedTarget == null || armedTarget == detail?.id
                val exposure = if (selected?.confirmed == true || detail?.point != null) {
                    active.plannedExposureMs(motion.speed(now)) ?: active.exposureMs
                } else null
                val sample = if (strict) visibleEye?.shift else usable.takeIf { sameDetail }
                gate.sample(arrival, sample, dt, active.exposureMs, active.readiness, exposure, eyeReady)
                if (gate.state != ShutterState.WAITING || before != eyeGate.wait) {
                    publishShutter()
                    if (gate.state == ShutterState.CAPTURING) takePhoto(opportunity, second = strict)
                }
            }
        }
        if (measurement != null && selected == null && ((!automaticEnabled && !inspectSelection && eyeWorker == null) || pixels == null || turning())) {
            applyMotion(measurement.scene, null, measurement.eyepiece, null)
            if (automaticEnabled && eyeGate.pinned == null) automatic = DigiscopingAutoTarget()
            if (scanning) DigiscopingCamera.worker.post { animals?.reset(); cues?.reset() }
            pipeline.requestTile = null
            pipeline.requestColor = false
            scanning = false
            return
        }
        val tracker = detector
        val rotating = turning()
        val degrees = displayDegrees
        val eyes = eyeWorker
        val confirmId = eyeGate.pinned
        val allowRetarget = gate.state == ShutterState.READY || gate.state == ShutterState.TIMED_OUT ||
            (eyeGate.wait != null && confirmId == null)
        val seekMovement = automaticEnabled && gate.state == ShutterState.READY
        val seekAnimals = visibleEye == null || classifier != null
        val scanHigh = detailed
        val inspect = classifier?.worldwide == true
        scanning = (seekMovement || inspectSelection) && !rotating
        processing = true
        DigiscopingCamera.worker.post {
            val search = seekMovement && !rotating
            val color = if (measurement == null) {
                if ((search || inspectSelection && !rotating) && seekAnimals && animals?.wantsColor(arrival) == true) pixels?.copyOf() else null
            } else measurement.argb
            if (measurement == null && pixels != null) luminance(pixels)
            val match = if (selected != null && near != null && pixels != null) selected.locate(pixels, near) else null
            val scene = if (measurement != null) measurement.scene
                else if (selected == null && old != null && pixels != null && continuous) tracker?.motion(old, pixels) else null
            val field = if (measurement != null) measurement.eyepiece
                else if (selected == null && pixels != null) eyepieceCenter(pixels, w, h) else null
            val reading = if (automaticEnabled || eyes != null) finder.update(
                pixels, w, h, manualPoint ?: field ?: center, scene, arrival, dt, continuous, rotating,
                eyes, degrees, allowRetarget, confirmId, eyeOnly = !automaticEnabled,
            )?.takeIf {
                val point = it.point
                manualPoint == null || point == null || hypot(point.x - center.x, point.y - center.y) <= .09f
            } else null
            val point = reading?.point
            val quality = if (reading?.eye == true && point != null) measurement?.eyePatch?.score(point) else null
            val adjacent = continuous && (measurement == null || abs(dt - measurement.dt) <= 1)
            val cue = if (cues != null && search && pixels != null) {
                cues.remember(pixels, w, h, scene.takeIf { adjacent }, arrival, degrees)
            } else { cues?.reset(); null }
            var crop: AnimalCrop? = null
            var inspection: AnimalHint? = null
            val focus = manualPoint?.takeIf { inspectSelection && !rotating && (selected == null || match != null) }
            val candidate = if (animals != null && (search || focus != null) && seekAnimals && pixels != null) {
                val hit = animals.update(pixels, w, h, scene.takeIf { adjacent }, arrival, degrees, color,
                    measurement?.tile?.takeIf { scanHigh }, inspect, focus)
                crop = animals.takeCrop()
                val priority = reading?.takeIf { it.eye }?.point ?: cue?.point
                pipeline?.requestTile = if (scanHigh) animals.nextTile(arrival + 45, priority, focus) else null
                pipeline?.requestColor = animals.wantsColor(arrival + 45)
                inspection = animals.inspectionHint()
                hit
            } else {
                animals?.reset()
                pipeline?.requestTile = null
                pipeline?.requestColor = false
                null
            }
            main.post { applyMotion(scene, match, field, reading, quality ?: Float.NaN, cue, candidate, crop, inspection) }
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

    fun startVideo(folder: Uri?, audio: Boolean, point: it.faunavia.domain.GeoPoint?): Boolean =
        ready && firstFrame && !disposed &&
            camera?.startVideo(folder, audio, (lens.sensorRotation - displayDegrees + 360) % 360, point) == true

    fun stopVideo() { camera?.stopVideo() }

    fun arm(destination: Uri?, photoMode: PhotoMode = PhotoMode.SINGLE, fromVolume: Boolean = false) {
        if (!ready || !firstFrame || disposed || video != null) return
        val active = camera ?: return
        if (!fromVolume && (gate.state == ShutterState.CAPTURING || receipts.pending)) return
        val now = SystemClock.uptimeMillis()
        clearIdentity()
        renderer?.requestTile = null
        renderer?.requestColor = false
        folder = destination
        mode = photoMode
        if (fromVolume) {
            // A new press supersedes the optional shot. Never queue a manual shot for a later scene.
            if (opportunity != null) {
                opportunity = null
                removeCallbacks(deadline)
                active.resetEyeFocus()
            }
            eyeGate.reset()
            if (!active.canCapture) {
                if (gate.state == ShutterState.WAITING) stopWaiting()
                onNotice("Fotocamera occupata. Premi di nuovo.")
                return
            }
            val fresh = now - lastArrival in 0..100
            val eye = visibleEye?.takeIf { fresh }
            val anchor = eye?.point ?: selectedPoint() ?: animal?.takeIf { fresh && it.bird }?.point
                ?: detail?.point?.takeIf { fresh }
            val pair = if (mode == PhotoMode.SINGLE && eyeWorker != null && !eyeUnavailable && renderer != null) {
                SecondShot(now, displayDegrees, anchor ?: eyepiece.point, if (anchor == null) .22f else .14f, eye?.id)
            } else null
            gate.immediate()
            if (!takePhoto(pair)) return
            if (pair != null) {
                opportunity = pair
                eyeGate.arm(eye?.id, now)
                gate.arm(now, sharpEye = true)
                postDelayed(deadline, (pair.until - SystemClock.uptimeMillis()).coerceAtLeast(0))
            }
            invalidate()
            publishShutter()
            return
        }
        eyeGate.reset()
        invalidate()
        armedTarget = detail?.takeIf { it.point != null }?.id
        active.prepareShutter()
        gate.arm(now, subject = subject != null || armedTarget != null)
        publishShutter()
        removeCallbacks(deadline)
        postDelayed(deadline, gate.timeoutMs)
    }

    fun force() {
        if (gate.state != ShutterState.TIMED_OUT || opportunity != null) return
        if (subject?.confirmed == false) { clearSubject("Soggetto perso. Tocca per riagganciare."); return }
        gate.force()
        publishShutter()
        takePhoto()
    }

    private fun takePhoto(pair: SecondShot? = null, second: Boolean = false): Boolean {
        removeCallbacks(deadline)
        val now = SystemClock.uptimeMillis()
        val eyePoint = visibleEye?.point?.takeIf { pair != null && now - lastArrival in 0..100 }
        val point = eyePoint ?: selectedPoint() ?: detail?.point ?: eyepiece.point.takeUnless { it == frameCenter }
        val area = point?.rotated(-lens.sensorRotation)
            ?.toStill(bufferSize.width.toFloat() / bufferSize.height, stillSize.width.toFloat() / stillSize.height)
        val accepted = camera?.capture((lens.sensorRotation - displayDegrees + 360) % 360, folder, mode, area,
            motion.speed(now), verifiedAt = lastArrival.takeIf { second }, until = pair?.until?.takeIf { second },
            rankSingle = eyePoint != null) == true
        if (!accepted) {
            stopWaiting()
            if (!second) onNotice("Fotocamera occupata. Premi di nuovo.")
            return false
        }
        receipts.accepted(pair, second)
        if (second) opportunity = null
        if (pair == null || second) {
            removeCallbacks(lostCheck)
            renderer?.eyeHint = null
        }
        return true
    }

    private fun finishCapture() {
        removeCallbacks(lostCheck)
        forgetDetail()
        subject?.let {
            it.resumeAfterCapture(SystemClock.uptimeMillis())
            contentDescription = "Ricerca del soggetto selezionato"
            postDelayed(lostCheck, DigiscopingSubject.LOSS_MS)
        }
        gate.reset()
        invalidate()
        publishShutter()
    }

    fun stopWaiting() {
        removeCallbacks(deadline)
        camera?.resetEyeFocus()
        opportunity = null
        eyeGate.reset()
        invalidate()
        if (receipts.pending) gate.immediate() else gate.reset()
        publishShutter()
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
        receipts.clear()
        opportunity = null
        clearSubject(null)
        camera?.close()
        camera = null
        ready = false
        firstFrame = false
        merging = false
        metered = frameCenter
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

    fun dispose() {
        disposed = true
        keepScreenOn = false
        eyeWorker?.close()
        eyeWorker = null
        scout?.close()
        scout = null
        classifier?.close()
        classifier = null
        releaseCamera()
    }

    private companion object {
        const val freeDescription = "Tocca il soggetto per regolare fuoco e luce"
    }
}
