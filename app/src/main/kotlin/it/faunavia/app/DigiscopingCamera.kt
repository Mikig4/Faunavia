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
    private val zoom: Float,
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
    private class Shot(val orientation: Int, val folder: Uri?) {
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
                    val preview = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
                        addTarget(surface)
                        applyControls()
                    }
                    configured.setRepeatingRequest(preview.build(), object : CameraCaptureSession.CaptureCallback() {
                        override fun onCaptureCompleted(s: CameraCaptureSession, request: CaptureRequest, result: TotalCaptureResult) {
                            val nanos = result.get(CaptureResult.SENSOR_EXPOSURE_TIME)
                            if (nanos != null) exposureMs = nanos / 1_000_000f
                        }
                    }, worker)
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

    private fun CaptureRequest.Builder.applyControls() {
        if (Build.VERSION.SDK_INT >= 30 && zoom != 1f) set(CaptureRequest.CONTROL_ZOOM_RATIO, zoom)
        val af = lens.info.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES).orEmptyInts()
        if (CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE in af) {
            set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
        }
        val ois = lens.info.get(CameraCharacteristics.LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION).orEmptyInts()
        if (CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE_ON in ois) {
            set(CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE, CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE_ON)
        }
    }

    fun capture(rotation: Int, folder: Uri?) {
        worker.post {
            if (closed || failed || shot != null) return@post
            val active = session ?: return@post
            val pending = Shot(rotation, folder)
            shot = pending
            try {
                val request = active.device.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                    addTarget(requireNotNull(reader).surface)
                    applyControls()
                    if (!raw) set(CaptureRequest.JPEG_ORIENTATION, rotation)
                }.build()
                active.capture(request, object : CameraCaptureSession.CaptureCallback() {
                    @Suppress("DEPRECATION")
                    override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, result: TotalCaptureResult) {
                        if (shot !== pending || closed) return
                        val physical = lens.physicalId
                        pending.result = when {
                            physical == null -> result
                            Build.VERSION.SDK_INT >= 31 -> result.physicalCameraTotalResults[physical]
                            Build.VERSION.SDK_INT >= 28 -> result.physicalCameraResults[physical]
                            else -> null
                        }
                        if (raw && pending.result == null) {
                            fail("Metadati RAW non disponibili per questo obiettivo.")
                            return
                        }
                        writeIfComplete(pending)
                    }
                    override fun onCaptureFailed(s: CameraCaptureSession, r: CaptureRequest, failure: CaptureFailure) {
                        if (shot === pending) fail("Scatto non riuscito. Riprova.")
                    }
                }, worker)
                worker.postDelayed({ if (shot === pending) fail("La fotocamera non ha completato lo scatto. Riprova.") }, 8000)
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
            report(CameraEvent.Saved)
        } catch (_: Exception) { report(CameraEvent.SaveError) }
        finally { image.close(); shot = null }
    }

    private fun fail(reason: String) {
        if (failed || closed) return
        failed = true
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

private fun IntArray?.orEmptyInts() = this ?: intArrayOf()

internal sealed interface CameraEvent {
    data object Ready : CameraEvent
    data class Tracking(val reliable: Boolean) : CameraEvent
    data object Saved : CameraEvent
    data object SaveError : CameraEvent
    data class Failed(val message: String) : CameraEvent
}
