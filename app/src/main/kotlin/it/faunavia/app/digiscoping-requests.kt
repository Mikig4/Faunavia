package it.faunavia.app

import android.hardware.camera2.CameraCharacteristics.*
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.params.MeteringRectangle
import android.os.Build

/** Shared by the preview, one-shot AF triggers and stills. All values belong to the camera thread. */
internal class ScopeRequests(private val lens: DigiscopingLens, private val zoom: Float, private val previewAspect: Float,
    video: Boolean = false) {
    private val info = lens.controls
    private val keys = info.availableCaptureRequestKeys.orEmpty()
    private val modes = info.get(CONTROL_AF_AVAILABLE_MODES) ?: intArrayOf()
    private val sensorModes = lens.info.get(CONTROL_AF_AVAILABLE_MODES) ?: modes
    private val continuous = listOf(CONTROL_AF_MODE_CONTINUOUS_PICTURE, CONTROL_AF_MODE_CONTINUOUS_VIDEO)
        .let { if (video) it.reversed() else it }.firstOrNull { it in modes && it in sensorModes }
    private val single = CONTROL_AF_MODE_AUTO.takeIf { it in modes && it in sensorModes }
    val defaultMode = continuous ?: single
    val singleOnly = continuous == null && single != null
    val scanMode = single ?: continuous
    private val focusRegion = (info.get(CONTROL_MAX_REGIONS_AF) ?: 0) > 0 && CaptureRequest.CONTROL_AF_REGIONS in keys
    private val lightRegion = (info.get(CONTROL_MAX_REGIONS_AE) ?: 0) > 0 && CaptureRequest.CONTROL_AE_REGIONS in keys
    private val ois = info.get(LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION)?.contains(LENS_OPTICAL_STABILIZATION_MODE_ON) == true &&
        lens.info.get(LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION)?.contains(LENS_OPTICAL_STABILIZATION_MODE_ON) == true
    private val stabilizeVideo = video && CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE in keys &&
        listOf(info, lens.info).all {
            it.get(CONTROL_AVAILABLE_VIDEO_STABILIZATION_MODES)?.contains(CONTROL_VIDEO_STABILIZATION_MODE_ON) == true
        }
    var mode = defaultMode
    var point = frameCenter
    var pinnedFocus: FramePoint? = null
    var compensation = 0
    private val physicalKeys = if (Build.VERSION.SDK_INT >= 28 && lens.physicalId != null)
        info.availablePhysicalCameraRequestKeys.orEmpty() else emptyList()
    val eyeRange = eyeFocusRange()
    var eyeDistance: Float? = null

    private fun eyeFocusRange(): EyeFocusRange? {
        // A logical zoom can silently switch sensors. Use only a single, identified adjustable lens.
        if (lens.logical || continuous == null || CONTROL_AF_MODE_OFF !in sensorModes) return null
        val sensor = lens.info
        if (sensor.get(REQUEST_AVAILABLE_CAPABILITIES)?.contains(REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR) != true) return null
        val allowed = if (lens.physicalId != null)
            physicalKeys.intersect(sensor.availableCaptureRequestKeys.orEmpty().toSet()) else keys
        if (CaptureRequest.CONTROL_AF_MODE !in allowed || CaptureRequest.LENS_FOCUS_DISTANCE !in allowed) return null
        val results = sensor.availableCaptureResultKeys.orEmpty()
        if (CaptureResult.LENS_FOCUS_DISTANCE !in results || CaptureResult.LENS_STATE !in results ||
            CaptureResult.CONTROL_AF_MODE !in results || CaptureResult.CONTROL_AF_STATE !in results ||
            CaptureResult.SENSOR_TIMESTAMP !in results) return null
        if (CaptureRequest.CONTROL_AE_REGIONS in physicalKeys &&
            info.get(SENSOR_INFO_ACTIVE_ARRAY_SIZE) != sensor.get(SENSOR_INFO_ACTIVE_ARRAY_SIZE)) return null
        val nearest = sensor.get(LENS_INFO_MINIMUM_FOCUS_DISTANCE)?.takeIf { it.isFinite() && it > 0f } ?: return null
        val calibration = sensor.get(LENS_INFO_FOCUS_DISTANCE_CALIBRATION)
        return EyeFocusRange(nearest, calibration == LENS_INFO_FOCUS_DISTANCE_CALIBRATION_CALIBRATED ||
            calibration == LENS_INFO_FOCUS_DISTANCE_CALIBRATION_APPROXIMATE)
    }

    fun focusBuilder(device: CameraDevice, template: Int): CaptureRequest.Builder {
        val id = lens.physicalId
        if (eyeDistance != null && id != null && Build.VERSION.SDK_INT >= 28) {
            return device.createCaptureRequest(template, setOf(id))
        }
        return device.createCaptureRequest(template)
    }

    /** Apply last on both preview and still so exposure controls cannot restore the AF template. */
    fun applyEyeDistance(builder: CaptureRequest.Builder) {
        val distance = eyeDistance ?: return
        val id = lens.physicalId
        if (id != null && Build.VERSION.SDK_INT >= 28) {
            // Physical overrides start from the original template, before our AE region and OIS.
            fun <T : Any> copy(key: CaptureRequest.Key<T>) {
                if (key in physicalKeys) builder.get(key)?.let { builder.setPhysicalCameraKey(key, it, id) }
            }
            copy(CaptureRequest.CONTROL_AE_REGIONS)
            copy(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION)
            copy(CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE)
            copy(CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE)
            copy(CaptureRequest.FLASH_MODE)
            copy(CaptureRequest.JPEG_ORIENTATION)
            copy(CaptureRequest.JPEG_QUALITY)
            builder.setPhysicalCameraKey(CaptureRequest.CONTROL_AF_MODE, CONTROL_AF_MODE_OFF, id)
            builder.setPhysicalCameraKey(CaptureRequest.LENS_FOCUS_DISTANCE, distance, id)
        } else {
            builder.set(CaptureRequest.CONTROL_AF_MODE, CONTROL_AF_MODE_OFF)
            builder.set(CaptureRequest.LENS_FOCUS_DISTANCE, distance)
        }
    }

    fun applyTo(builder: CaptureRequest.Builder) = with(builder) {
        if (Build.VERSION.SDK_INT >= 30 && zoom != 1f) set(CaptureRequest.CONTROL_ZOOM_RATIO, zoom)
        mode?.let { set(CaptureRequest.CONTROL_AF_MODE, it) }
        set(CaptureRequest.CONTROL_AE_MODE, CONTROL_AE_MODE_ON)
        val id = lens.physicalId
        if (eyeDistance != null && id != null && Build.VERSION.SDK_INT >= 28 && CaptureRequest.CONTROL_AE_MODE in physicalKeys) {
            setPhysicalCameraKey(CaptureRequest.CONTROL_AE_MODE, CONTROL_AE_MODE_ON, id)
        }
        set(CaptureRequest.CONTROL_AWB_MODE, CONTROL_AWB_MODE_AUTO)
        if (CaptureRequest.FLASH_MODE in keys) set(CaptureRequest.FLASH_MODE, FLASH_MODE_OFF)
        if (CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE in keys) {
            set(CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE,
                if (stabilizeVideo) CONTROL_VIDEO_STABILIZATION_MODE_ON else CONTROL_VIDEO_STABILIZATION_MODE_OFF)
        }
        if (ois && CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE in keys) {
            set(CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE,
                if (stabilizeVideo) LENS_OPTICAL_STABILIZATION_MODE_OFF else LENS_OPTICAL_STABILIZATION_MODE_ON)
        }
        if (lens.compensation?.contains(compensation) == true && CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION in keys) {
            set(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, compensation)
        }
        val uncorrected = Build.VERSION.SDK_INT >= 28 && CaptureRequest.DISTORTION_CORRECTION_MODE in keys &&
            get(CaptureRequest.DISTORTION_CORRECTION_MODE) == DISTORTION_CORRECTION_MODE_OFF
        val bounds = (if (uncorrected) info.get(SENSOR_INFO_PRE_CORRECTION_ACTIVE_ARRAY_SIZE) else null)
            ?: info.get(SENSOR_INFO_ACTIVE_ARRAY_SIZE) ?: return@with
        if (bounds.isEmpty) return@with
        fun region(center: FramePoint, fraction: Float): Array<MeteringRectangle> {
            val box = center.meterBox(bounds.width(), bounds.height(), previewAspect, fraction)
            return arrayOf(MeteringRectangle(box.x, box.y, box.side, box.side, MeteringRectangle.METERING_WEIGHT_MAX))
        }
        if (focusRegion && mode != null) set(CaptureRequest.CONTROL_AF_REGIONS, region(pinnedFocus ?: point, .12f))
        if (lightRegion) set(CaptureRequest.CONTROL_AE_REGIONS, region(point, .24f))
    }
}
