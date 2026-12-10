package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class TemporalFusionTest {
    private val steady = ImageShift(0f, 0f)

    @Test fun stationarySceneEntersGraduallyAtDifferentFrameRates() {
        for (dt in listOf(16L, 33L, 50L)) {
            val gate = TemporalFusion()
            var elapsed = 0L
            var last = 0f
            while (elapsed < 300) {
                elapsed += dt
                val weight = gate.weight(steady, dt, false)
                if (elapsed <= 120) assertEquals(0f, weight, 0f)
                assertTrue(weight >= last)
                last = weight
            }
            assertEquals(0.65f, last, 0.001f)
        }
    }

    @Test fun panLostDetailAndFrameGapDiscardHistoryImmediatelyAndRequireNewEvidence() {
        val gate = TemporalFusion()
        for (reason in listOf("gyro", "image", "lost", "gap")) {
            repeat(8) { gate.weight(steady, 33, false) }
            val shift = when (reason) { "image" -> ImageShift(2f, 0f); "lost" -> null; else -> steady }
            assertEquals(0f, gate.weight(shift, if (reason == "gap") 180 else 33, reason == "gyro"), 0f)
            repeat(3) { assertEquals(0f, gate.weight(steady, 33, false), 0f) }
        }
    }

    @Test fun smallAlternatingTremorCanFuseButSlowDirectionalPanCannot() {
        val gate = TemporalFusion()
        repeat(12) { gate.weight(ImageShift(if (it % 2 == 0) 0.3f else -0.3f, 0f), 33, false) }
        assertTrue(gate.weight(steady, 33, false) > 0f)
        repeat(12) { gate.weight(ImageShift(0.3f, 0f), 33, false) }
        assertEquals(0f, gate.weight(ImageShift(0.3f, 0f), 33, false), 0f)
    }
}
