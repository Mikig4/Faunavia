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
) {
    val key = "$deviceId/${physicalId.orEmpty()}"
    val logical = Build.VERSION.SDK_INT >= 28 && physicalId == null && info.physicalCameraIds.isNotEmpty()
    val sensorRotation = info.get(SENSOR_ORIENTATION) ?: 0
    private val streams = requireNotNull(info.get(SCALER_STREAM_CONFIGURATION_MAP))
    private val focal = info.get(LENS_INFO_AVAILABLE_FOCAL_LENGTHS)?.firstOrNull()
    private val sensor = info.get(SENSOR_INFO_PHYSICAL_SIZE)
    val equivalent = if (focal != null && sensor != null && sensor.width > 0) {
        focal * 43.27 / hypot(sensor.width.toDouble(), sensor.height.toDouble())
    } else null
    val jpeg = streams.getOutputSizes(ImageFormat.JPEG)?.maxByOrNull { area(it) }
    val raw = if (info.get(REQUEST_AVAILABLE_CAPABILITIES)?.contains(REQUEST_AVAILABLE_CAPABILITIES_RAW) == true)
        streams.getOutputSizes(ImageFormat.RAW_SENSOR)?.maxByOrNull { area(it) } else null
    private val previewSizes = streams.getOutputSizes(SurfaceTexture::class.java).orEmpty().toList()

    fun preview(still: Size, conservative: Boolean = false) = selectPreviewSize(previewSizes, still, conservative) {
        try { streams.getOutputMinFrameDuration(SurfaceTexture::class.java, it) }
        catch (_: IllegalArgumentException) { Long.MAX_VALUE }
    }

    companion object {
        private fun area(s: Size) = s.width.toLong() * s.height

        fun rear(manager: CameraManager): List<DigiscopingLens> {
            val publicIds = manager.cameraIdList.toList()
            val lenses = linkedMapOf<String, DigiscopingLens>()
            fun add(device: String, physical: String?, info: CameraCharacteristics) {
                if (info.get(LENS_FACING) != LENS_FACING_BACK || info.get(SCALER_STREAM_CONFIGURATION_MAP) == null) return
                val lens = DigiscopingLens(device, physical, info)
                if (lens.jpeg != null && lens.previewSizes.isNotEmpty()) lenses.putIfAbsent(physical ?: device, lens)
            }
            for (id in publicIds) {
                val info = manager.getCameraCharacteristics(id)
                if (info.get(LENS_FACING) != LENS_FACING_BACK) continue
                // Non-public physical characteristics can be queried from Android 10.
                if (Build.VERSION.SDK_INT >= 29) for (physical in info.physicalCameraIds.sorted()) {
                    try {
                        val detail = manager.getCameraCharacteristics(physical)
                        if (physical in publicIds) add(physical, null, detail) else add(id, physical, detail)
                    } catch (_: IllegalArgumentException) { /* Camera not exposed for separate use. */ }
                }
                // Keep the logical device available: some HALs accept still streams only on it.
                add(id, null, info)
            }
            // Rear main cameras generally approximate a 24 mm equivalent focal length.
            return lenses.values.sortedWith(compareBy<DigiscopingLens> { it.logical }
                .thenBy { abs(ln((it.equivalent ?: 200.0) / 24.0)) })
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
) {
    val key = "${lens.key}:$zoom"
    val supportsRaw = zoom == 1f && lens.raw != null
}

internal fun lensChoices(lenses: List<DigiscopingLens>): List<LensChoice> {
    val primary = lenses.firstOrNull() ?: return emptyList()
    val number = NumberFormat.getNumberInstance().apply { maximumFractionDigits = 1 }
    val choices = lenses.mapTo(mutableListOf()) { lens ->
        val ratio = when {
            lens === primary -> 1.0
            lens.logical -> null
            lens.equivalent != null && primary.equivalent != null -> lens.equivalent / primary.equivalent
            else -> null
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
        LensChoice(lens, label, "$name, $label", ratio)
    }
    if (Build.VERSION.SDK_INT >= 30) {
        val automatic = lenses.firstOrNull { it.logical && (it.deviceId == primary.deviceId || primary.deviceId in it.info.physicalCameraIds) }
            ?: primary.takeIf { it.physicalId == null }
        val range = automatic?.info?.get(CONTROL_ZOOM_RATIO_RANGE)
        if (automatic != null && range != null) {
            val presets = buildList {
                if (range.lower < 0.95f && choices.none { (it.ratio ?: 1.0) < 0.85 }) add(range.lower)
                if (range.contains(3.5f) && choices.none { (it.ratio ?: 1.0) > 1.5 }) add(3.5f)
            }
            for (zoom in presets) {
                val label = "${number.format(zoom)}×"
                choices += LensChoice(automatic, "$label zoom", "Zoom $label, JPEG", zoom.toDouble(), zoom)
            }
        }
    }
    return choices.sortedBy { it.ratio ?: Double.MAX_VALUE }
}
