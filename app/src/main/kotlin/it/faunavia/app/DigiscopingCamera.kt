package it.faunavia.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.ImageFormat
import android.hardware.camera2.*
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.Image
import android.media.ImageReader
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.SystemClock
import android.util.Size
import android.view.Surface
import androidx.exifinterface.media.ExifInterface
import it.faunavia.domain.GeoPoint
import java.io.IOException
import java.util.concurrent.Executors

/** The camera thread owns device, session and metadata. Completed singles transfer to the photo writer. */
internal class DigiscopingCamera(
    context: Context,
    private val lens: DigiscopingLens,
    private val raw: Boolean,
    zoom: Float,
    previewAspect: Float,
    private val optic: ScopeOptic,
    compensation: Int,
    private val video: VideoCaptureModel?,
    bufferSize: Size,
    private val unsupported: () -> Unit,
    private val event: (CameraEvent) -> Unit,
) {
    private val manager = context.getSystemService(CameraManager::class.java)
    private val resolver = context.contentResolver
    private val main = Handler(Looper.getMainLooper())
    private val still = requireNotNull(if (raw) lens.raw else lens.jpeg)
    private val recorder = video?.let {
        DigiscopingRecorder(context.applicationContext, bufferSize, it, ::finishVideo)
    }
    private val exposure = MotionExposure(lens)
    fun plannedExposureMs(motion: Float) = exposure.plannedExposureMs(motion)

    @Volatile var exposureMs = 16f
        private set
    @Volatile private var closed = false
    @Volatile private var configured = false
    private var failed = false
    private val saves = StillCaptureQueue<CameraEvent>(writer, { main.post(it) }, CameraEvent.SaveError) {
        if (!closed) event(it)
    }
    val canCapture: Boolean get() = recorder == null && configured && !closed && saves.canCapture
    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var reader: ImageReader? = null
    private var previewSurface: Surface? = null
    private var focus = ScopeFocus.UNAVAILABLE
    private val controls = ScopeRequests(lens, zoom, previewAspect, video != null).also { it.compensation = compensation }
    private var focusAttempt = 0
    private var revision = 0
    private var manualLock = false
    private class EyeRun(val id: Long, val search: EyeFocusSweep) {
        @Volatile var ready = false
    }
    @Volatile private var requestedEye: EyeRun? = null // UI owns the request identity.
    private var activeEye: EyeRun? = null // All search and lens changes belong to the camera thread.
    @Volatile private var eyeStillRejected = false
    @Volatile var readiness = ScopeReadiness.READY
        private set
    private val previewCallback = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(s: CameraCaptureSession, request: CaptureRequest, result: TotalCaptureResult) {
            if (closed || failed || s !== session || request.tag != revision) return
            // Use the physical exposure when reported. This fallback is for preview only, never for DNG.
            val measured = lensResult(result)
            exposure.observe(measured)
            val sensor = measured ?: result
            sensor.get(CaptureResult.SENSOR_EXPOSURE_TIME)?.let { exposureMs = it / 1_000_000f }
            val af = sensor.get(CaptureResult.CONTROL_AF_STATE) ?: result.get(CaptureResult.CONTROL_AF_STATE)
            val ae = sensor.get(CaptureResult.CONTROL_AE_STATE) ?: result.get(CaptureResult.CONTROL_AE_STATE)
            if (focus == ScopeFocus.SEEKING) {
                when (af) {
                    CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED -> setFocus(ScopeFocus.LOCKED)
                    CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED -> { unlockFocus(missed = true); return }
                }
            } else if (focus == ScopeFocus.LOCKED && af != null && af != CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED) {
                unlockFocus(missed = true)
                return
            } else if (focus == ScopeFocus.MISSED && af == CaptureResult.CONTROL_AF_STATE_PASSIVE_FOCUSED) {
                setFocus(ScopeFocus.AUTO)
            }
            setReadiness(scopeReadiness(af, ae, focus == ScopeFocus.SEEKING || focus == ScopeFocus.MISSED))
            if (measured != null) observeEyeLens(measured)
        }

        override fun onCaptureFailed(s: CameraCaptureSession, request: CaptureRequest, failure: CaptureFailure) {
            if (!closed && !failed && s === session && request.tag == revision && shot == null &&
                controls.eyeDistance != null) endEyeFocus()
        }
    }

    private class Shot(
        val orientation: Int, val folder: Uri?, val count: Int, val area: FramePoint?, val at: Long,
        val verifiedAt: Long?, val until: Long?, val rankSingle: Boolean,
    ) {
        var rejected = 0
        var received = 0
        val exposureTimes = mutableMapOf<Long, Long>()
        val frames = mutableListOf<ScopeFrame>()
        var image: Image? = null
        var result: CaptureResult? = null
    }
    private var shot: Shot? = null

    private fun report(value: CameraEvent) { main.post { if (!closed) event(value) } }

    @SuppressLint("MissingPermission") // The activity requests CAMERA and checks the grant on resume.
    fun open(surface: Surface) {
        worker.post {
            previewSurface = surface
            if (closed) { releaseResources(); return@post }
            try {
                manager.openCamera(lens.deviceId, object : CameraDevice.StateCallback() {
                    override fun onOpened(camera: CameraDevice) {
                        if (closed || failed) { camera.close(); return }
                        device = camera
                        try { configure(camera, surface) }
                        catch (_: Exception) { configurationFailed() }
                    }
                    override fun onDisconnected(camera: CameraDevice) {
                        camera.close()
                        fail("Fotocamera scollegata o in uso da un’altra app.")
                    }
                    override fun onError(camera: CameraDevice, error: Int) {
                        camera.close()
                        fail("Fotocamera non disponibile. Riprova o scegli un altro obiettivo.")
                    }
                }, worker)
            } catch (_: Exception) { fail("Impossibile accedere alla fotocamera. Controlla il permesso e riprova.") }
        }
    }

    private fun photoOutput(): Surface {
        val images = ImageReader.newInstance(still.width, still.height,
            if (raw) ImageFormat.RAW_SENSOR else ImageFormat.JPEG, StillCaptureQueue.CAPACITY)
        reader = images
        images.setOnImageAvailableListener({ source ->
            if (closed || failed) return@setOnImageAvailableListener
            try {
                val image = source.acquireNextImage() ?: return@setOnImageAvailableListener
                val request = shot
                if (request == null) image.close() else {
                    request.image?.close()
                    request.image = image
                    writeIfComplete(request)
                }
            } catch (_: Exception) { fail("Lettura della foto non riuscita. Riprova.") }
        }, worker)
        return images.surface
    }

    @Suppress("DEPRECATION")
    private fun configure(camera: CameraDevice, surface: Surface) {
        val outputs = listOf(surface, recorder?.configure() ?: photoOutput())
        val callbacks = object : CameraCaptureSession.StateCallback() {
            override fun onConfigured(configured: CameraCaptureSession) {
                if (closed || failed) { configured.close(); return }
                session = configured
                try {
                    repeatPreview()
                    setFocus(if (controls.defaultMode == null) ScopeFocus.UNAVAILABLE else ScopeFocus.AUTO)
                    this@DigiscopingCamera.configured = true
                    report(CameraEvent.Ready)
                } catch (_: Exception) { configurationFailed() }
            }
            override fun onConfigureFailed(s: CameraCaptureSession) {
                configurationFailed()
            }
        }
        if (Build.VERSION.SDK_INT >= 28) {
            val configurations = outputs.map { output ->
                OutputConfiguration(output).apply { lens.physicalId?.let(::setPhysicalCameraId) }
            }
            camera.createCaptureSession(SessionConfiguration(SessionConfiguration.SESSION_REGULAR, configurations,
                { command -> worker.post(command) }, callbacks))
        } else camera.createCaptureSession(outputs, callbacks, worker)
    }

    private fun configurationFailed() {
        if (failed || closed) return
        failed = true
        releaseResources()
        main.post { if (!closed) unsupported() }
    }

    private fun setReadiness(value: ScopeReadiness) {
        if (value == readiness) return
        readiness = value
        report(CameraEvent.Metering(value))
    }

    private fun previewRequest(trigger: Int): CaptureRequest =
        controls.focusBuilder(requireNotNull(device),
            if (recorder != null) CameraDevice.TEMPLATE_RECORD else CameraDevice.TEMPLATE_PREVIEW).apply {
            addTarget(requireNotNull(previewSurface))
            recorder?.target?.let { addTarget(it) }
            controls.applyTo(this)
            setTag(revision)
            if (controls.mode != null) set(CaptureRequest.CONTROL_AF_TRIGGER, trigger)
            controls.applyEyeDistance(this)
        }.build()

    private fun repeatPreview() {
        val request = previewRequest(CaptureRequest.CONTROL_AF_TRIGGER_IDLE)
        requireNotNull(session).setRepeatingRequest(request, previewCallback, worker)
    }

    fun startVideo(folder: Uri?, audio: Boolean, rotation: Int, point: GeoPoint?): Boolean {
        val model = video ?: return false
        val stream = recorder ?: return false
        if (!configured || closed) return false
        return worker.post {
            if (closed || failed || session == null) {
                main.post { model.failed("Mirino non disponibile. Riprova.") }
            } else {
                stream.start(folder, audio, rotation, point) { repeatPreview() }
            }
        }
    }

    fun stopVideo() { worker.post { finishVideo() } }

    private fun finishVideo() {
        try { recorder?.finish { repeatPreview() } }
        catch (_: Exception) { fail("Mirino interrotto. Riprova.") }
    }

    @Suppress("DEPRECATION")
    private fun lensResult(result: TotalCaptureResult): CaptureResult? {
        val physical = lens.physicalId ?: return result
        return when {
            Build.VERSION.SDK_INT >= 31 -> result.physicalCameraTotalResults[physical]
            Build.VERSION.SDK_INT >= 28 -> result.physicalCameraResults[physical]
            else -> null
        }
    }

    /** Called with the original camera texture timestamp, before viewfinder stabilisation. */
    fun refineEye(id: Long, stampNs: Long, sharpness: Float, stable: Boolean): Boolean {
        if (eyeStillRejected) return true
        val range = controls.eyeRange ?: return true
        if (closed) return true
        if (requestedEye?.id != id) resetEyeFocus()
        val now = SystemClock.uptimeMillis()
        val run = requestedEye ?: run {
            if (!stable) return false
            EyeRun(id, EyeFocusSweep(range, now)).also { requestedEye = it }
        }
        if (run.ready) return true
        worker.post {
            if (run !== requestedEye || run.ready || closed || failed || shot != null || session == null) return@post
            if (manualLock) { run.ready = true; return@post }
            if (activeEye !== run) {
                activeEye = run
                for (delay in listOf(EyeFocusSweep.BASELINE_MS, EyeFocusSweep.RETURN_MS, EyeFocusSweep.TIMEOUT_MS)) {
                    worker.postAtTime({ advanceEye(run) }, now + delay)
                }
            }
            if (SystemClock.uptimeMillis() - now <= 160) run.search.detail(stampNs, sharpness, stable, now)
            advanceEye(run)
        }
        return false
    }

    fun resetEyeFocus() {
        val run = requestedEye ?: return
        requestedEye = null
        worker.post { if (activeEye === run && shot == null) endEyeFocus() }
    }

    private fun observeEyeLens(result: CaptureResult) {
        val run = activeEye ?: return
        if (run.ready || run !== requestedEye || shot != null || readiness != ScopeReadiness.READY) return
        val mode = result.get(CaptureResult.CONTROL_AF_MODE) ?: return
        val manual = mode == CaptureResult.CONTROL_AF_MODE_OFF
        val state = result.get(CaptureResult.CONTROL_AF_STATE)
        if (!manual && state != CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED &&
            state != CaptureResult.CONTROL_AF_STATE_PASSIVE_FOCUSED) return
        run.search.lens(result.get(CaptureResult.SENSOR_TIMESTAMP) ?: return,
            result.get(CaptureResult.LENS_FOCUS_DISTANCE) ?: return, manual,
            result.get(CaptureResult.LENS_STATE) == CaptureResult.LENS_STATE_STATIONARY, SystemClock.uptimeMillis())
        advanceEye(run)
    }

    private fun advanceEye(run: EyeRun) {
        if (run !== activeEye || run !== requestedEye || run.ready || closed || failed || shot != null) return
        run.search.tick(SystemClock.uptimeMillis())
        val next = run.search.distance
        if (run.search.complete && next == null) { endEyeFocus(); return }
        if (next != controls.eyeDistance) {
            // Switching to AF_OFF ends any automatic single-shot lock. A user lock is never overridden.
            focusAttempt++
            controls.mode = controls.defaultMode
            controls.pinnedFocus = null
            controls.eyeDistance = next
            revision++
            exposure.observe(null)
            setFocus(ScopeFocus.AUTO)
            try { repeatPreview() } catch (_: Exception) { endEyeFocus(); return }
        }
        run.ready = run.search.complete
    }

    private fun endEyeFocus() {
        val run = activeEye ?: return
        activeEye = null
        if (controls.eyeDistance != null) {
            controls.eyeDistance = null
            revision++
            exposure.observe(null)
            if (!closed && !failed && session != null) {
                setReadiness(ScopeReadiness.FOCUS)
                try { repeatPreview() } catch (_: Exception) { fail("Impossibile ripristinare il fuoco automatico. Riprova.") }
            }
        }
        run.ready = true
    }

    private fun setFocus(value: ScopeFocus) {
        val recovered = focus == ScopeFocus.MISSED && value == ScopeFocus.AUTO
        focus = value
        if (recovered) {
            // Passive AF may recover on the very next frame. Keep the failed lock visible
            // without delaying camera readiness or overwriting a subsequent focus attempt.
            val attempt = focusAttempt
            worker.postDelayed({
                if (!closed && !failed && attempt == focusAttempt && focus == value) report(CameraEvent.Focus(value))
            }, 1500L)
        } else report(CameraEvent.Focus(value))
    }

    private fun adjust(action: () -> Unit) {
        worker.post {
            if (closed || failed || session == null || shot != null) return@post
            try { action() } catch (_: Exception) { fail("Regolazione non riuscita. Riprova o cambia obiettivo.") }
        }
    }

    private fun cancelTrigger() {
        val cancel = previewRequest(CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
        requireNotNull(session).capture(cancel, null, worker)
    }

    private fun unlockFocus(missed: Boolean) {
        focusAttempt++
        revision++
        exposure.observe(null)
        manualLock = false
        try {
            cancelTrigger()
            controls.mode = controls.defaultMode
            controls.pinnedFocus = null
            repeatPreview()
            setFocus(if (missed) ScopeFocus.MISSED else ScopeFocus.AUTO)
            setReadiness(ScopeReadiness.FOCUS)
        } catch (_: Exception) { fail("Impossibile ripristinare il fuoco automatico. Riprova.") }
    }

    private fun startLock(manual: Boolean) {
        val attempt = ++focusAttempt
        revision++
        exposure.observe(null)
        manualLock = manual
        if (focus == ScopeFocus.LOCKED || focus == ScopeFocus.SEEKING) cancelTrigger()
        // A tap on a scope needs a new scan, not a lock of the last (possibly background) distance.
        controls.pinnedFocus = controls.point
        controls.mode = if (manual && focus == ScopeFocus.AUTO) controls.defaultMode else controls.scanMode
        setFocus(ScopeFocus.SEEKING)
        setReadiness(ScopeReadiness.FOCUS)
        val start = previewRequest(CaptureRequest.CONTROL_AF_TRIGGER_START)
        requireNotNull(session).capture(start, previewCallback, worker)
        repeatPreview()
        worker.postDelayed({
            if (!closed && !failed && focus == ScopeFocus.SEEKING && focusAttempt == attempt) unlockFocus(true)
        }, 2500)
    }

    fun toggleFocus() = adjust {
        if (controls.defaultMode == null) return@adjust
        endEyeFocus()
        if (focus == ScopeFocus.LOCKED || focus == ScopeFocus.SEEKING) unlockFocus(false) else startLock(manual = true)
    }

    fun meter(point: FramePoint, tap: Boolean) = adjust {
        if (tap) endEyeFocus()
        controls.point = point
        if (tap && !manualLock && controls.defaultMode != null) {
            if (optic == ScopeOptic.SCOPE || controls.singleOnly) startLock(manual = false)
            else unlockFocus(false) // CANCEL restarts continuous AF at the new point without pinning a moving bird.
        } else {
            revision++
            exposure.observe(null)
            setReadiness(ScopeReadiness.EXPOSURE)
            repeatPreview()
        }
    }

    fun compensate(steps: Int) = adjust {
        if (controls.compensation == steps) return@adjust
        endEyeFocus()
        controls.compensation = steps
        revision++
        exposure.observe(null)
        setReadiness(ScopeReadiness.EXPOSURE)
        repeatPreview()
    }

    fun prepareShutter() {
        resetEyeFocus()
        adjust {
            // AUTO, unlike CONTINUOUS_PICTURE, never sweeps without a START request.
            if (controls.singleOnly && focus != ScopeFocus.SEEKING && focus != ScopeFocus.LOCKED) startLock(manual = false)
        }
    }

    /** A true return reserves one ordered terminal event. Deadlines use SystemClock.uptimeMillis. */
    fun capture(
        rotation: Int, folder: Uri?, mode: PhotoMode, area: FramePoint?, motion: Float, verifiedAt: Long?,
        until: Long? = null, rankSingle: Boolean = false,
    ): Boolean {
        val count = if (raw) 1 else mode.count
        if (!canCapture || !saves.reserve(single = count == 1)) return false
        worker.post {
            if (closed || failed) return@post
            val active = session ?: return@post saves.finish { CameraEvent.Missed }
            if (activeEye?.ready != true || activeEye !== requestedEye) endEyeFocus()
            if (failed || closed) return@post
            val pending = Shot(rotation, folder, count, area, System.currentTimeMillis(), verifiedAt, until, rankSingle)
            submit(active, pending, motion, adaptive = exposure.plannedExposureMs(motion) != null)
        }
        return true
    }

    private fun submit(active: CameraCaptureSession, pending: Shot, motion: Float, adaptive: Boolean) {
        shot = pending
        // Some HALs advertise manual sensor support but reject it on a given stream combination.
        // Retry only before any image was produced. A new identity isolates stale callbacks and timeouts.
        fun missed() {
            shot = null
            saves.finish { CameraEvent.Missed }
            endEyeFocus()
        }
        fun verified() = freshStillRequest(SystemClock.uptimeMillis(), pending.verifiedAt, pending.until,
            readiness == ScopeReadiness.READY)
        fun retryOrFail() {
            if (pending.verifiedAt != null && pending.image == null && pending.frames.isEmpty()) {
                // A late retry or falling back to another focus position needs new evidence.
                if (!adaptive && controls.eyeDistance != null) eyeStillRejected = true
                if (!adaptive || !verified()) { missed(); return }
            }
            if ((adaptive || controls.eyeDistance != null) && !closed && !failed &&
                pending.image == null && pending.frames.isEmpty()) {
                if (!adaptive) endEyeFocus()
                if (failed || closed) return
                submit(active, Shot(pending.orientation, pending.folder, pending.count, pending.area, pending.at,
                    pending.verifiedAt, pending.until, pending.rankSingle), motion, adaptive = false)
            } else fail("Scatto non riuscito. Riprova.")
        }
        try {
            val builder = if (controls.eyeDistance != null)
                controls.focusBuilder(active.device, CameraDevice.TEMPLATE_STILL_CAPTURE)
                else exposure.stillBuilder(active.device, adaptive)
            val request = builder.apply {
                addTarget(requireNotNull(reader).surface)
                controls.applyTo(this)
                if (!raw) {
                    set(CaptureRequest.JPEG_ORIENTATION, pending.orientation)
                    set(CaptureRequest.JPEG_QUALITY, 96.toByte())
                }
                if (adaptive && !exposure.applyTo(this, motion)) {
                    retryOrFail()
                    return
                }
                controls.applyEyeDistance(this)
            }.build()
            if (!verified()) { missed(); return }
            active.captureBurst(List(pending.count) { request }, object : CameraCaptureSession.CaptureCallback() {
                override fun onCaptureStarted(s: CameraCaptureSession, r: CaptureRequest, timestamp: Long, frameNumber: Long) {
                    if (shot === pending) pending.exposureTimes[timestamp] = System.currentTimeMillis()
                }
                override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, result: TotalCaptureResult) {
                    if (shot !== pending || closed || !raw) return
                    pending.result = lensResult(result)
                    if (pending.result == null) {
                        fail("Metadati RAW non disponibili per questo obiettivo.")
                        return
                    }
                    writeIfComplete(pending)
                }
                override fun onCaptureFailed(s: CameraCaptureSession, r: CaptureRequest, failure: CaptureFailure) {
                    if (shot !== pending || closed) return
                    if (!failure.wasImageCaptured()) {
                        pending.rejected++
                        if (pending.rejected == pending.count) retryOrFail() else finishFrame(pending)
                    } else if (raw) fail("Metadati RAW mancanti. Riprova.")
                }
            }, worker)
            worker.postDelayed({ if (shot === pending) fail("La fotocamera non ha completato lo scatto. Riprova.") }, 8000L * pending.count)
        } catch (_: Exception) { retryOrFail() }
    }

    private fun writeIfComplete(pending: Shot) {
        val image = pending.image ?: return
        val result = pending.result
        if (raw && result == null) return
        if (raw && image.timestamp != result?.get(CaptureResult.SENSOR_TIMESTAMP)) {
            fail("I dati RAW e i metadati dello scatto non corrispondono.")
            return
        }
        val capturedAt = pending.exposureTimes.remove(image.timestamp) ?: pending.at
        pending.image = null
        if (pending.count == 1) {
            shot = null
            saves.finish {
                val frame = saveFrame(pending, image, result, capturedAt)
                if (frame == null) CameraEvent.SaveError
                else CameraEvent.Saved(ScopeSeries(listOf(frame), 1, pending.area != null))
            }
            releaseFocusAfterShot()
        } else {
            saveFrame(pending, image, result, capturedAt)?.let { pending.frames += it }
            finishFrame(pending)
        }
    }

    private fun saveFrame(pending: Shot, image: Image, result: CaptureResult?, capturedAt: Long): ScopeFrame? {
        val uri = try {
            saveDigiscopingPhoto(resolver, pending.folder, raw) { out ->
                if (raw) DngCreator(lens.info, requireNotNull(result)).use {
                    val exif = when (pending.orientation) {
                        90 -> ExifInterface.ORIENTATION_ROTATE_90
                        180 -> ExifInterface.ORIENTATION_ROTATE_180
                        270 -> ExifInterface.ORIENTATION_ROTATE_270
                        else -> ExifInterface.ORIENTATION_NORMAL
                    }
                    it.setOrientation(exif).writeImage(out, image)
                } else {
                    val buffer = image.planes.first().buffer
                    if (!buffer.hasRemaining()) throw IOException("Foto vuota")
                    val bytes = ByteArray(minOf(buffer.remaining(), 65536))
                    while (buffer.hasRemaining()) {
                        val count = minOf(bytes.size, buffer.remaining())
                        buffer.get(bytes, 0, count)
                        out.write(bytes, 0, count)
                    }
                }
            }
        } catch (_: Exception) {
            // Keep any already published frames available if another member failed to write.
            return null
        } finally {
            image.close()
        }
        val score = if (!raw && (pending.count > 1 || pending.rankSingle && pending.area != null)) runCatching {
            localSharpness(resolver, uri, pending.area ?: FramePoint(.5f, .5f), pending.orientation)
        }.getOrNull() else null
        return ScopeFrame(uri, score, capturedAt)
    }

    private fun finishFrame(pending: Shot) {
        pending.received++
        if (pending.received != pending.count) return
        shot = null
        val series = ScopeSeries(pending.frames.toList(), pending.count, pending.area != null)
        val merge = pending.count == PhotoMode.FUSION.count && series.frames.size == pending.count && series.ranked
        if (merge) report(CameraEvent.Merging)
        saves.finish {
            when {
                series.frames.isEmpty() -> CameraEvent.SaveError
                merge -> {
                    val merged = try {
                        val uri = saveDigiscopingPhoto(resolver, pending.folder, raw = false) { output ->
                            if (!fuseBurst(resolver, series.frames, series.recommended, output)) {
                                throw IOException("Fotogrammi non compatibili")
                            }
                        }
                        ScopeFrame(uri, null, series.frames[series.recommended].capturedAt)
                    } catch (_: Exception) {
                        null // The originals were already published, including the sharpest reference.
                    }
                    CameraEvent.Saved(series.copy(merged = merged))
                }
                else -> CameraEvent.Saved(series)
            }
        }
        releaseFocusAfterShot()
    }

    private fun releaseFocusAfterShot() {
        endEyeFocus()
        if (controls.singleOnly && !manualLock && optic == ScopeOptic.BINOCULARS && focus == ScopeFocus.LOCKED) {
            unlockFocus(missed = false)
        }
    }

    private fun fail(reason: String) {
        if (failed || closed) return
        failed = true
        val partial = shot?.takeIf { it.frames.isNotEmpty() }?.let {
            CameraEvent.Saved(ScopeSeries(it.frames.toList(), it.count, it.area != null))
        }
        saves.stop(partial ?: CameraEvent.Missed)
        releaseResources()
        writer.execute { report(CameraEvent.Failed(reason)) }
    }

    fun close() { closed = true; worker.post { releaseResources() } }

    private fun releaseResources() {
        configured = false
        shot?.image?.close()
        shot = null
        session?.close()
        session = null
        device?.close()
        device = null
        recorder?.close()
        reader?.let { images ->
            images.setOnImageAvailableListener(null, null)
            // Closing the reader invalidates any acquired image, including a DNG still being written.
            writer.execute { images.close() }
        }
        reader = null
        previewSurface?.release()
        previewSurface = null
    }

    companion object {
        private val writer by lazy { Executors.newSingleThreadExecutor { Thread(it, "Faunavia-foto") } }
        internal val worker by lazy { Handler(HandlerThread("Faunavia-camera").apply { start() }.looper) }
    }
}

internal enum class ScopeFocus { UNAVAILABLE, AUTO, SEEKING, LOCKED, MISSED }

internal sealed interface CameraEvent {
    data object Ready : CameraEvent
    data object Merging : CameraEvent
    data class Tracking(val reliable: Boolean) : CameraEvent
    data class Saved(val series: ScopeSeries) : CameraEvent
    data class Focus(val state: ScopeFocus) : CameraEvent
    data class Metering(val state: ScopeReadiness) : CameraEvent
    data object Missed : CameraEvent
    data object SaveError : CameraEvent
    data class Failed(val message: String) : CameraEvent
}
