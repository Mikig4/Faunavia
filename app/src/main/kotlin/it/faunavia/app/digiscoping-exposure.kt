package it.faunavia.app

import android.hardware.camera2.CameraCharacteristics.*
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.os.Build
import android.os.SystemClock
import kotlin.math.ceil
import kotlin.math.roundToInt

internal data class MeteredExposure(
    val observedMs: Long,
    val timeNs: Long,
    val iso: Int,
    val frameNs: Long,
    val boost: Int?,
)

internal class ExposureLimits(
    private val times: LongRange,
    private val sensitivity: IntRange,
    private val analogMax: Int,
    private val maxFrameNs: Long,
    private val boosts: IntRange?,
    val priority: Boolean,
) {
    /** Motion in pixels/ms on the 144-pixel analysis grid. Aim for ~0.06 px of travel (~1.7 px at 4K). */
    fun plan(ae: MeteredExposure, motion: Float, nowMs: Long): MeteredExposure? {
        if (!motion.isFinite() || motion < 0 || nowMs - ae.observedMs !in 0L..350L) return null
        if (ae.timeNs <= 0 || ae.timeNs !in times || ae.iso <= 0 || ae.iso !in sensitivity) return null
        if (!priority) {
            if (ae.frameNs !in ae.timeNs..maxFrameNs) return null
            if (boosts != null && (ae.boost == null || ae.boost !in boosts)) return null
        }
        val targetNs = when {
            motion <= .015f -> 4_000_000L
            motion <= .030f -> 2_000_000L
            else -> 666_667L
        }
        // Trade more noise for less blur only when the subject moves. In low light relax the
        // shutter target before sacrificing metered brightness or adding digital gain.
        val noiseLimit = when (targetNs) {
            4_000_000L -> 800
            2_000_000L -> 1600
            else -> 3200
        }
        val maxIso = minOf(noiseLimit, analogMax, sensitivity.last)
        if (ae.iso >= maxIso) return null
        val light = ae.timeNs.toDouble() * ae.iso
        val time = maxOf(targetNs, times.first, ceil(light / maxIso).toLong())
        if (time >= ae.timeNs) return null
        return ae.copy(timeNs = time, iso = (light / time).roundToInt())
    }
}

/** Preview stays in AE. A still or a whole burst uses one immutable preview measurement. */
internal class MotionExposure(private val lens: DigiscopingLens) {
    private val physical = lens.physicalId
    private val info = lens.info
    private val keys: Collection<CaptureRequest.Key<*>> = if (physical == null) info.availableCaptureRequestKeys.orEmpty()
        else if (Build.VERSION.SDK_INT >= 28) lens.controls.availablePhysicalCameraRequestKeys.orEmpty()
            .intersect(info.availableCaptureRequestKeys.orEmpty().toSet())
        else emptySet()
    private val lockWhite = info.get(CONTROL_AWB_LOCK_AVAILABLE) == true && CaptureRequest.CONTROL_AWB_LOCK in keys
    private val realtime = info.get(SENSOR_INFO_TIMESTAMP_SOURCE) == SENSOR_INFO_TIMESTAMP_SOURCE_REALTIME
    private val limits = supportedLimits()
    @Volatile private var preview: MeteredExposure? = null

    private fun supportedLimits(): ExposureLimits? {
        if (CaptureRequest.SENSOR_EXPOSURE_TIME !in keys) return null
        val time = info.get(SENSOR_INFO_EXPOSURE_TIME_RANGE) ?: return null
        val iso = info.get(SENSOR_INFO_SENSITIVITY_RANGE) ?: return null
        val priority = Build.VERSION.SDK_INT >= 36 && CaptureRequest.CONTROL_AE_PRIORITY_MODE in keys &&
            info.get(CONTROL_AE_AVAILABLE_PRIORITY_MODES)?.contains(
                CONTROL_AE_PRIORITY_MODE_SENSOR_EXPOSURE_TIME_PRIORITY) == true
        // A region in the logical sensor's coordinates cannot be sent directly to a different array.
        if (physical != null && (CaptureRequest.CONTROL_AF_REGIONS in keys ||
                (priority && CaptureRequest.CONTROL_AE_REGIONS in keys)) &&
            lens.controls.get(SENSOR_INFO_ACTIVE_ARRAY_SIZE) != info.get(SENSOR_INFO_ACTIVE_ARRAY_SIZE)) return null
        val boost = info.get(CONTROL_POST_RAW_SENSITIVITY_BOOST_RANGE)?.takeIf { it.lower != it.upper }
        if (!priority) {
            if (info.get(REQUEST_AVAILABLE_CAPABILITIES)?.contains(REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR) != true ||
                info.get(CONTROL_AE_AVAILABLE_MODES)?.contains(CONTROL_AE_MODE_OFF) != true ||
                CaptureRequest.CONTROL_AE_MODE !in keys || CaptureRequest.SENSOR_SENSITIVITY !in keys ||
                CaptureRequest.SENSOR_FRAME_DURATION !in keys ||
                (boost != null && CaptureRequest.CONTROL_POST_RAW_SENSITIVITY_BOOST !in keys)) return null
            // The time × ISO calculation assumes fixed aperture and transmission.
            if ((info.get(LENS_INFO_AVAILABLE_APERTURES)?.size ?: 0) > 1 ||
                (info.get(LENS_INFO_AVAILABLE_FILTER_DENSITIES)?.size ?: 0) > 1) return null
        }
        return ExposureLimits(time.lower..time.upper, iso.lower..iso.upper,
            info.get(SENSOR_MAX_ANALOG_SENSITIVITY) ?: iso.upper,
            info.get(SENSOR_INFO_MAX_FRAME_DURATION) ?: 0L, boost?.let { it.lower..it.upper }, priority)
    }

    /** Supply only the selected sensor's result. A missing result or metering change clears the old sample. */
    fun observe(result: CaptureResult?) {
        preview = if (result == null || limits == null) null else read(result)
    }

    private fun read(result: CaptureResult): MeteredExposure? {
        when (result.get(CaptureResult.CONTROL_AE_STATE)) {
            CONTROL_AE_STATE_CONVERGED, CONTROL_AE_STATE_LOCKED, CONTROL_AE_STATE_FLASH_REQUIRED -> Unit
            else -> return null
        }
        val flicker = result.get(CaptureResult.STATISTICS_SCENE_FLICKER)
        if (flicker != null && flicker != STATISTICS_SCENE_FLICKER_NONE) return null
        // The logical device advertises its default sensor's ranges. Zoom can silently switch sensors.
        if (lens.logical && limits?.priority != true && Build.VERSION.SDK_INT >= 30 &&
            result.get(CaptureResult.CONTROL_ZOOM_RATIO) != 1f) return null
        val observed = if (realtime) result.get(CaptureResult.SENSOR_TIMESTAMP)?.div(1_000_000L) ?: return null
            else SystemClock.elapsedRealtime()
        return MeteredExposure(observed, result.get(CaptureResult.SENSOR_EXPOSURE_TIME) ?: return null,
            result.get(CaptureResult.SENSOR_SENSITIVITY) ?: return null,
            result.get(CaptureResult.SENSOR_FRAME_DURATION) ?: 0L, result.get(CaptureResult.CONTROL_POST_RAW_SENSITIVITY_BOOST))
    }

    private fun plan(motion: Float): MeteredExposure? {
        val sample = preview ?: return null
        return limits?.plan(sample, motion, SystemClock.elapsedRealtime())
    }

    fun plannedExposureMs(motion: Float): Float? = plan(motion)?.timeNs?.div(1_000_000f)

    fun stillBuilder(device: CameraDevice, adaptive: Boolean = true): CaptureRequest.Builder {
        if (adaptive && limits != null && physical != null && Build.VERSION.SDK_INT >= 28) {
            return device.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE, setOf(physical))
        }
        return device.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE)
    }

    /** Apply after ScopeRequests. Discard the whole builder if a device rejects an advertised key. */
    fun applyTo(builder: CaptureRequest.Builder, motion: Float): Boolean {
        val shot = plan(motion) ?: return false
        fun <T : Any> set(key: CaptureRequest.Key<T>, value: T) {
            if (physical != null && Build.VERSION.SDK_INT >= 28) builder.setPhysicalCameraKey(key, value, physical)
            else builder.set(key, value)
        }
        if (physical != null) {
            // Camera2 copies the original template to the physical request before ScopeRequests runs.
            // Retain the selected controls for keys where that copy overrides the logical settings.
            fun <T : Any> copy(key: CaptureRequest.Key<T>) {
                if (key in keys) builder.get(key)?.let { set(key, it) }
            }
            copy(CaptureRequest.CONTROL_AF_MODE)
            copy(CaptureRequest.CONTROL_AF_REGIONS)
            copy(CaptureRequest.CONTROL_AWB_MODE)
            copy(CaptureRequest.FLASH_MODE)
            copy(CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE)
            copy(CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE)
            copy(CaptureRequest.JPEG_ORIENTATION)
            copy(CaptureRequest.JPEG_QUALITY)
            if (limits?.priority == true) {
                copy(CaptureRequest.CONTROL_AE_MODE)
                copy(CaptureRequest.CONTROL_AE_REGIONS)
                copy(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION)
            }
        }
        set(CaptureRequest.SENSOR_EXPOSURE_TIME, shot.timeNs)
        if (Build.VERSION.SDK_INT >= 36 && limits?.priority == true) {
            set(CaptureRequest.CONTROL_AE_PRIORITY_MODE, CONTROL_AE_PRIORITY_MODE_SENSOR_EXPOSURE_TIME_PRIORITY)
        } else {
            if (lockWhite) set(CaptureRequest.CONTROL_AWB_LOCK, true)
            set(CaptureRequest.SENSOR_SENSITIVITY, shot.iso)
            set(CaptureRequest.SENSOR_FRAME_DURATION, shot.frameNs)
            if (shot.boost != null && CaptureRequest.CONTROL_POST_RAW_SENSITIVITY_BOOST in keys) {
                set(CaptureRequest.CONTROL_POST_RAW_SENSITIVITY_BOOST, shot.boost)
            }
            set(CaptureRequest.CONTROL_AE_MODE, CONTROL_AE_MODE_OFF)
        }
        return true
    }
}
