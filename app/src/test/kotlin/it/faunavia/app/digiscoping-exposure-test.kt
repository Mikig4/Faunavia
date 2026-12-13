package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingExposureTest {
    private val preview = MeteredExposure(1000, 8_000_000L, 100, 33_333_333L, 150)
    private fun limits(
        minNs: Long = 100_000L,
        analog: Int = 6400,
        sensor: Int = 6400,
        priority: Boolean = false,
    ) = ExposureLimits(minNs..100_000_000L, 50..sensor, analog, 120_000_000L, 100..400, priority)

    @Test fun motionBandsKeepMeteredLightAndPreviewGain() {
        fun plan(motion: Float) = limits().plan(preview, motion, 1050)
        assertEquals(preview.copy(timeNs = 4_000_000L, iso = 200), plan(0f))
        assertEquals(plan(0f), plan(.015f))
        assertEquals(preview.copy(timeNs = 2_000_000L, iso = 400), plan(.0151f))
        assertEquals(plan(.0151f), plan(.030f))
        assertEquals(preview.copy(timeNs = 666_667L, iso = 1200), plan(.0301f))
    }

    @Test fun lowLightRelaxesTimeInsteadOfUnderexposing() {
        val shadow = preview.copy(timeNs = 32_000_000L, iso = 400)
        for ((motion, cap) in listOf(0f to 800, .025f to 1600, .08f to 3200)) {
            val shot = requireNotNull(limits().plan(shadow, motion, 1000))
            assertEquals(cap, shot.iso)
            assertEquals(shadow.timeNs * shadow.iso, shot.timeNs * shot.iso)
        }
        assertNull(limits().plan(shadow.copy(iso = 3200), .1f, 1000))
    }

    @Test fun gainAndExposureAreBoundedByTheSelectedSensor() {
        assertEquals(preview.copy(timeNs = 1_000_000L, iso = 800),
            limits(minNs = 1_000_000L).plan(preview, .2f, 1000))
        assertEquals(preview.copy(timeNs = 2_000_000L, iso = 400),
            limits(analog = 400).plan(preview, .2f, 1000))
        assertEquals(preview.copy(timeNs = 5_000_000L, iso = 160),
            limits(sensor = 160).plan(preview, .2f, 1000))
        assertNull(limits().plan(preview.copy(timeNs = 500_000L), .2f, 1000))
    }

    @Test fun unknownMotionOrStaleLightStaysInAuto() {
        for (invalid in listOf(-1f, Float.NaN, Float.POSITIVE_INFINITY)) {
            assertNull(limits().plan(preview, invalid, 1000))
        }
        assertNull(limits().plan(preview, 0f, 999))
        assertNotNull(limits().plan(preview, 0f, 1350))
        assertNull(limits().plan(preview, 0f, 1351))
    }

    @Test fun manualControlRequiresConsistentLightFrameDurationAndPostRawGain() {
        for (invalid in listOf(preview.copy(iso = 0), preview.copy(iso = 6401), preview.copy(timeNs = 0),
            preview.copy(timeNs = 100_000_001L, frameNs = 120_000_000L),
            preview.copy(frameNs = preview.timeNs - 1), preview.copy(frameNs = 120_000_001L),
            preview.copy(boost = null), preview.copy(boost = 401))) {
            assertNull(limits().plan(invalid, 0f, 1000))
        }
        // On devices with shutter priority, AE still owns frame duration and post-RAW gain.
        val partial = preview.copy(frameNs = 0, boost = null)
        assertEquals(2_000_000L, limits(priority = true).plan(partial, .02f, 1000)?.timeNs)
        assertNull(limits(priority = true).plan(partial.copy(iso = 0), .02f, 1000))
    }
}
