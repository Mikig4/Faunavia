package it.faunavia.app

import android.graphics.ImageFormat
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraCharacteristics.*
import android.hardware.camera2.CameraManager
import android.os.Build
import android.util.Size
import java.text.NumberFormat
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.ln

internal class DigiscopingLens(
    val deviceId: String,
    val physicalId: String?,
    val info: CameraCharacteristics,
    // Requests are submitted on the opened device, even when its outputs select a physical sensor.
    val controls: CameraCharacteristics = info,
) {
    val compensation = controls.get(CONTROL_AE_COMPENSATION_RANGE)
    val evStep = controls.get(CONTROL_AE_COMPENSATION_STEP)?.toFloat() ?: 0f
    val key = "$deviceId/${physicalId.orEmpty()}"
    val logical = Build.VERSION.SDK_INT >= 28 && physicalId == null && info.physicalCameraIds.isNotEmpty()
    val sensorRotation = info.get(SENSOR_ORIENTATION) ?: 0
    private val streams = requireNotNull(info.get(SCALER_STREAM_CONFIGURATION_MAP))
    private val sensor = info.get(SENSOR_INFO_PHYSICAL_SIZE)
    private val equivalent = if (sensor != null && sensor.width > 0 && sensor.height > 0) {
        val diagonal = hypot(sensor.width.toDouble(), sensor.height.toDouble())
        info.get(LENS_INFO_AVAILABLE_FOCAL_LENGTHS)?.filter { it.isFinite() && it > 0f }
            ?.map { it * 43.27 / diagonal }?.minByOrNull { abs(it - 24.0) }
    } else null
    val optics = RearLens(key, equivalent, logical)
    val jpeg = streams.getOutputSizes(ImageFormat.JPEG)?.maxByOrNull { area(it) }
    val raw = if (info.get(REQUEST_AVAILABLE_CAPABILITIES)?.contains(REQUEST_AVAILABLE_CAPABILITIES_RAW) == true)
        streams.getOutputSizes(ImageFormat.RAW_SENSOR)?.maxByOrNull { area(it) } else null
    private val previewSizes = streams.getOutputSizes(SurfaceTexture::class.java).orEmpty().toList()

    // Both outputs must use a supported, matching field of view on this exact sensor.
    val videoSizes by lazy {
        val recorder = android.media.MediaRecorder::class.java
        val common = runCatching { streams.getOutputSizes(recorder) }.getOrNull().orEmpty().filter { it in previewSizes }
        videoProfiles(common.map { size ->
            val duration = runCatching { streams.getOutputMinFrameDuration(recorder, size) }.getOrDefault(0L)
            VideoProfile(size.width, size.height, duration)
        }).map { Size(it.width, it.height) }
    }

    fun preview(still: Size, conservative: Boolean = false) = selectPreviewSize(previewSizes, still, conservative) {
        try { streams.getOutputMinFrameDuration(SurfaceTexture::class.java, it) }
        catch (_: IllegalArgumentException) { Long.MAX_VALUE }
    }

    companion object {
        private fun area(s: Size) = s.width.toLong() * s.height

        fun rear(manager: CameraManager): List<DigiscopingLens> {
            val publicIds = manager.cameraIdList.toList()
            val lenses = linkedMapOf<String, DigiscopingLens>()
            fun add(device: String, physical: String?, info: CameraCharacteristics, controls: CameraCharacteristics = info) {
                if (info.get(LENS_FACING) != LENS_FACING_BACK || info.get(SCALER_STREAM_CONFIGURATION_MAP) == null) return
                val lens = DigiscopingLens(device, physical, info, controls)
                if (lens.jpeg != null && lens.previewSizes.isNotEmpty()) lenses.putIfAbsent(physical ?: device, lens)
            }
            for (id in publicIds) {
                val info = manager.getCameraCharacteristics(id)
                if (info.get(LENS_FACING) != LENS_FACING_BACK) continue
                // Non-public physical characteristics can be queried from Android 10.
                if (Build.VERSION.SDK_INT >= 29) for (physical in info.physicalCameraIds.sorted()) {
                    try {
                        val detail = manager.getCameraCharacteristics(physical)
                        if (physical in publicIds) add(physical, null, detail) else add(id, physical, detail, info)
                    } catch (_: IllegalArgumentException) { /* Camera not exposed for separate use. */ }
                    catch (_: android.hardware.camera2.CameraAccessException) { /* Keep the logical camera available. */ }
                    catch (_: SecurityException) { /* The manufacturer restricts this physical camera. */ }
                }
                // Keep the logical device available: some HALs accept still streams only on it.
                add(id, null, info)
            }
            return lenses.values.sortedWith(compareBy(RearLens.mainFirst) { it.optics })
        }
    }
}

internal fun selectPreviewSize(sizes: List<Size>, still: Size, conservative: Boolean, duration: (Size) -> Long): Size {
    val bounded = sizes.filter { it.width <= 1920 && it.height <= 1080 }
    val baseline = (bounded.ifEmpty { sizes }).minBy {
        abs(ln((it.width.toDouble() / it.height) / (still.width.toDouble() / still.height))) * 10 +
            abs(ln(it.width / 1280.0))
    }
    if (conservative) return baseline
    val aspect = baseline.width.toDouble() / baseline.height
    return sizes.filter {
        it.width <= 1920 && it.height <= 1440 && it.width >= baseline.width &&
            abs(it.width.toDouble() / it.height / aspect - 1) < 0.02 &&
            duration(it) <= 35_000_000L
    }.maxByOrNull { it.width.toLong() * it.height } ?: baseline
}

internal class LensChoice(
    val lens: DigiscopingLens,
    val label: String,
    val description: String,
    val ratio: Double?,
    val zoom: Float = 1f,
    val preferred: Boolean = false,
) {
    val key = "${lens.key}:$zoom"
    val supportsRaw = zoom == 1f && lens.raw != null
}

internal fun lensChoices(lenses: List<DigiscopingLens>): List<LensChoice> {
    val primary = lenses.firstOrNull() ?: return emptyList()
    val number = NumberFormat.getNumberInstance().apply { maximumFractionDigits = 1 }
    val tele = preferredTele(lenses.map { it.optics })
    val choices = lenses.mapTo(mutableListOf()) { lens ->
        val ratio = lens.optics.ratioTo(primary.optics)
        if (lens.optics == tele) {
            val target = number.format(TELE_ZOOM)
            val estimate = number.format(requireNotNull(ratio))
            val label = if (estimate == target) "Tele $target×" else "Tele ≈$target×"
            // The physical camera already provides this field. Do not zoom the image a second time.
            return@mapTo LensChoice(lens, label, "Teleobiettivo fisico, circa $target×", ratio, preferred = true)
        }
        val id = lens.physicalId ?: lens.deviceId
        val label = when {
            ratio != null -> "${number.format(ratio)}×"
            lens.logical -> "Auto"
            else -> "Cam $id"
        }
        val name = when {
            lens.logical -> "Fotocamera automatica"
            lens === primary -> "Principale"
            ratio == null -> "Obiettivo $id"
            ratio < 0.85 -> "Grandangolo"
            ratio > 1.25 -> "Teleobiettivo"
            else -> "Obiettivo $id"
        }
        LensChoice(lens, label, "$name, $label", ratio, preferred = tele == null && lens === primary)
    }
    if (Build.VERSION.SDK_INT >= 30) {
        val automatic = lenses.firstOrNull { it.logical && (it.deviceId == primary.deviceId || primary.deviceId in it.info.physicalCameraIds) }
            ?: primary.takeIf { it.physicalId == null }
        val range = automatic?.info?.get(CONTROL_ZOOM_RATIO_RANGE)
        if (automatic != null && range != null) {
            val presets = buildList {
                if (range.lower < 0.95f && choices.none { (it.ratio ?: 1.0) < 0.85 }) add(range.lower)
                if (range.contains(TELE_ZOOM)) add(TELE_ZOOM)
            }
            for (zoom in presets) {
                val label = "${number.format(zoom)}×"
                choices += LensChoice(automatic, "$label zoom", "Zoom $label", zoom.toDouble(), zoom)
            }
        }
    }
    return choices.sortedBy { it.ratio ?: Double.MAX_VALUE }
}
