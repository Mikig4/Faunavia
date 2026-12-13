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
import android.view.Surface
import androidx.exifinterface.media.ExifInterface
import java.io.IOException

/** Device, session, still metadata and image ownership are serialized on one camera thread. */
internal class DigiscopingCamera(
    context: Context,
    private val lens: DigiscopingLens,
    private val raw: Boolean,
    zoom: Float,
    previewAspect: Float,
    private val optic: ScopeOptic,
    compensation: Int,
    private val unsupported: () -> Unit,
    private val event: (CameraEvent) -> Unit,
) {
    private val manager = context.getSystemService(CameraManager::class.java)
    private val resolver = context.contentResolver
    private val main = Handler(Looper.getMainLooper())
    private val still = requireNotNull(if (raw) lens.raw else lens.jpeg)
    @Volatile var exposureMs = 16f
        private set
    @Volatile private var closed = false
    private var failed = false
    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var reader: ImageReader? = null
    private var previewSurface: Surface? = null
    private var focus = ScopeFocus.UNAVAILABLE
    private val controls = ScopeRequests(lens, zoom, previewAspect).also { it.compensation = compensation }
    private var focusAttempt = 0
    private var revision = 0
    private var manualLock = false
    @Volatile var readiness = ScopeReadiness.READY
        private set
    private val previewCallback = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(s: CameraCaptureSession, request: CaptureRequest, result: TotalCaptureResult) {
            if (closed || failed || s !== session || request.tag != revision) return
            // Use the physical exposure when reported. This fallback is for preview only, never for DNG.
            val sensor = lensResult(result) ?: result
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
        }
    }

    private class Shot(val orientation: Int, val folder: Uri?, val count: Int, val area: FramePoint?, val at: Long) {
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

    @Suppress("DEPRECATION")
    private fun configure(camera: CameraDevice, surface: Surface) {
        val images = ImageReader.newInstance(still.width, still.height, if (raw) ImageFormat.RAW_SENSOR else ImageFormat.JPEG, 2)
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
        val callbacks = object : CameraCaptureSession.StateCallback() {
            override fun onConfigured(configured: CameraCaptureSession) {
                if (closed || failed) { configured.close(); return }
                session = configured
                try {
                    repeatPreview()
                    setFocus(if (controls.defaultMode == null) ScopeFocus.UNAVAILABLE else ScopeFocus.AUTO)
                    report(CameraEvent.Ready)
                } catch (_: Exception) { configurationFailed() }
            }
            override fun onConfigureFailed(s: CameraCaptureSession) {
                configurationFailed()
            }
        }
        val outputs = listOf(surface, images.surface)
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

    private fun previewRequest(trigger: Int): CaptureRequest = requireNotNull(device)
        .createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
            addTarget(requireNotNull(previewSurface))
            controls.applyTo(this)
            setTag(revision)
            if (controls.mode != null) set(CaptureRequest.CONTROL_AF_TRIGGER, trigger)
        }.build()

    private fun repeatPreview() {
        val request = previewRequest(CaptureRequest.CONTROL_AF_TRIGGER_IDLE)
        requireNotNull(session).setRepeatingRequest(request, previewCallback, worker)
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

    private fun setFocus(value: ScopeFocus) {
        focus = value
        report(CameraEvent.Focus(value))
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
        if (focus == ScopeFocus.LOCKED || focus == ScopeFocus.SEEKING) unlockFocus(false) else startLock(manual = true)
    }

    fun meter(point: FramePoint, tap: Boolean) = adjust {
        controls.point = point
        if (tap && !manualLock && controls.defaultMode != null) {
            if (optic == ScopeOptic.SCOPE || controls.singleOnly) startLock(manual = false)
            else unlockFocus(false) // CANCEL restarts continuous AF at the new point without pinning a moving bird.
        } else {
            revision++
            setReadiness(ScopeReadiness.EXPOSURE)
            repeatPreview()
        }
    }

    fun compensate(steps: Int) = adjust {
        if (controls.compensation == steps) return@adjust
        controls.compensation = steps
        revision++
        setReadiness(ScopeReadiness.EXPOSURE)
        repeatPreview()
    }

    fun prepareShutter() = adjust {
        // AUTO, unlike CONTINUOUS_PICTURE, never sweeps without a START request.
        if (controls.singleOnly && focus != ScopeFocus.SEEKING && focus != ScopeFocus.LOCKED) startLock(manual = false)
    }

    fun capture(rotation: Int, folder: Uri?, burst: Boolean, area: FramePoint?) {
        worker.post {
            if (closed || failed || shot != null) return@post
            val active = session ?: return@post
            val pending = Shot(rotation, folder, if (burst && !raw) 3 else 1, area, System.currentTimeMillis())
            shot = pending
            try {
                val request = active.device.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                    addTarget(requireNotNull(reader).surface)
                    controls.applyTo(this)
                    if (!raw) {
                        set(CaptureRequest.JPEG_ORIENTATION, rotation)
                        set(CaptureRequest.JPEG_QUALITY, 96.toByte())
                    }
                }.build()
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
                        if (shot === pending && !failure.wasImageCaptured()) {
                            if (pending.count == 1) fail("Scatto non riuscito. Riprova.") else finishFrame(pending)
                        }
                    }
                }, worker)
                worker.postDelayed({ if (shot === pending) fail("La fotocamera non ha completato lo scatto. Riprova.") }, 8000L * pending.count)
            } catch (_: Exception) { fail("Scatto non riuscito. Riprova.") }
        }
    }

    private fun writeIfComplete(pending: Shot) {
        val image = pending.image ?: return
        val result = pending.result
        if (raw && result == null) return
        if (raw && image.timestamp != result?.get(CaptureResult.SENSOR_TIMESTAMP)) {
            fail("I dati RAW e i metadati dello scatto non corrispondono.")
            return
        }
        try {
            val uri = saveDigiscopingPhoto(resolver, pending.folder, raw) { out ->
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
            val score = if (pending.count == 3) runCatching {
                localSharpness(resolver, uri, pending.area ?: FramePoint(.5f, .5f), pending.orientation)
            }.getOrNull() else null
            pending.frames += ScopeFrame(uri, score, pending.exposureTimes.remove(image.timestamp) ?: pending.at)
        } catch (_: Exception) {
            // Keep any already published frames available if another member failed to write.
        } finally {
            image.close()
            pending.image = null
            finishFrame(pending)
        }
    }

    private fun finishFrame(pending: Shot) {
        pending.received++
        if (pending.received != pending.count) return
        shot = null
        if (pending.frames.isEmpty()) report(CameraEvent.SaveError)
        else report(CameraEvent.Saved(ScopeSeries(pending.frames.toList(), pending.count, pending.area != null)))
        if (controls.singleOnly && !manualLock && optic == ScopeOptic.BINOCULARS && focus == ScopeFocus.LOCKED) {
            unlockFocus(missed = false)
        }
    }

    private fun fail(reason: String) {
        if (failed || closed) return
        failed = true
        shot?.takeIf { it.frames.isNotEmpty() }?.let {
            report(CameraEvent.Saved(ScopeSeries(it.frames.toList(), it.count, it.area != null)))
        }
        releaseResources()
        report(CameraEvent.Failed(reason))
    }

    fun close() { closed = true; worker.post { releaseResources() } }

    private fun releaseResources() {
        shot?.image?.close()
        shot = null
        session?.close()
        session = null
        device?.close()
        device = null
        reader?.close()
        reader = null
        previewSurface?.release()
        previewSurface = null
    }

    companion object {
        internal val worker by lazy { Handler(HandlerThread("Faunavia-camera").apply { start() }.looper) }
    }
}

internal enum class ScopeFocus { UNAVAILABLE, AUTO, SEEKING, LOCKED, MISSED }

internal sealed interface CameraEvent {
    data object Ready : CameraEvent
    data class Tracking(val reliable: Boolean) : CameraEvent
    data class Saved(val series: ScopeSeries) : CameraEvent
    data class Focus(val state: ScopeFocus) : CameraEvent
    data class Metering(val state: ScopeReadiness) : CameraEvent
    data object SaveError : CameraEvent
    data class Failed(val message: String) : CameraEvent
}
