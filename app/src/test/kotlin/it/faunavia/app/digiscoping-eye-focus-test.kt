package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyeFocusTest {
    private val range = EyeFocusRange(4f, calibrated = true)
    private val sweep = EyeFocusSweep(range, 0)
    private var stamp = 0L

    private fun sample(distance: Float, score: Float, manual: Boolean = true) {
        val now = ++stamp * 40L
        val frame = stamp * 40_000_000L
        sweep.tick(now)
        if (stamp % 2 == 0L) sweep.detail(frame, score, stable = true, now)
        sweep.lens(frame, distance, manual, stationary = true, now)
        if (stamp % 2 == 1L) sweep.detail(frame, score, stable = true, now)
    }

    private fun baseline(distance: Float = 2f) {
        repeat(3) { sample(distance, .4f, manual = false) }
    }

    @Test fun comparesBothNeighboursReturnsToSharperEyeAndWaitsForConfirmation() {
        baseline()
        assertEquals(2.1f, sweep.distance)
        repeat(3) { sample(2.1f, .6f) }
        assertEquals(1.9f, sweep.distance)
        repeat(3) { sample(1.9f, .5f) }
        assertEquals(2.1f, sweep.distance)
        assertFalse(sweep.complete)
        sample(2.1f, .2f)
        assertFalse(sweep.complete)
        sample(2.1f, .58f)
        assertTrue(sweep.complete)
        sweep.tick(5000)
        assertEquals(2.1f, sweep.distance)
    }

    @Test fun isolatedGlintsAndMarginalDifferencesKeepOriginalAutofocus() {
        baseline()
        sample(2.1f, 1f)
        repeat(2) { sample(2.1f, .2f) }
        repeat(3) { sample(1.9f, .41f) }
        assertEquals(2f, sweep.distance)
        sample(2f, .4f)
        assertTrue(sweep.complete)
    }

    @Test fun aBlurredOriginCanRecoverButAnEntirelyBlankSweepReleasesTheLens() {
        repeat(3) { sample(0f, 0f, manual = false) }
        repeat(3) { sample(.1f, .2f) }
        sample(.1f, .2f)
        assertTrue(sweep.complete)
        assertEquals(.1f, sweep.distance)

        val blank = EyeFocusSweep(range, 0)
        for (frame in 1L..6L) {
            blank.detail(frame, 0f, true, 100)
            blank.lens(frame, if (frame <= 3L) 0f else .1f, frame > 3L, true, 100)
        }
        assertTrue(blank.complete)
        assertNull(blank.distance)
    }

    @Test fun onlyExactPairsAtTheRequestedStationaryLensPositionCanVote() {
        baseline()
        repeat(3) {
            val frame = 500_000_000L + it * 100L
            sweep.lens(frame, 2.1f, true, true, 200)
            sweep.detail(frame + 1, .9f, true, 200)
            sweep.detail(frame, .9f, true, 390)
            sweep.lens(frame + 2, 2.1f, true, false, 200)
            sweep.detail(frame + 2, .9f, true, 200)
            sweep.lens(frame + 3, 2f, true, true, 200)
            sweep.detail(frame + 3, .9f, true, 200)
            sweep.lens(frame + 4, 2.1f, false, true, 200)
            sweep.detail(frame + 4, .9f, true, 200)
            sweep.lens(frame + 5, 2.1f, true, true, 200)
            sweep.detail(frame + 5, .9f, false, 200)
        }
        assertEquals(2.1f, sweep.distance)
        sweep.tick(EyeFocusSweep.RETURN_MS)
        assertEquals(2f, sweep.distance)
        sweep.tick(EyeFocusSweep.TIMEOUT_MS)
        assertTrue(sweep.complete)
        assertNull(sweep.distance)
    }

    @Test fun staleDuplicatesAndChangingAfCannotEstablishABaseline() {
        repeat(3) {
            sweep.detail(42, .5f, true, 10)
            sweep.lens(42, 2f, false, true, 11)
        }
        sample(2.1f, .3f, manual = false)
        sample(2.4f, .3f, manual = false)
        sample(2.4f, Float.NaN, manual = false)
        assertNull(sweep.distance)
        sweep.tick(EyeFocusSweep.BASELINE_MS)
        assertTrue(sweep.complete)
        baseline()
        assertNull(sweep.distance)
    }

    @Test fun infinityAndMinimumFocusUseOnlyTheReachableNeighbour() {
        baseline(distance = 0f)
        assertEquals(.1f, sweep.distance)
        repeat(3) { sample(.1f, .6f) }
        assertFalse(sweep.complete)
        sample(.1f, .6f)
        assertTrue(sweep.complete)
        assertEquals(.1f, sweep.distance)

        val near = EyeFocusSweep(range, 0)
        for (frame in 1L..3L) {
            near.detail(frame, .4f, true, 100)
            near.lens(frame, 4f, false, true, 100)
        }
        assertEquals(3.9f, near.distance)
        assertEquals(.15f, EyeFocusRange(20f, calibrated = true).step)
        assertEquals(.5f, EyeFocusRange(20f, calibrated = false).step)
    }

    @Test fun timeBudgetPreservesBestConfirmedPositionWhenOtherSideIsSlow() {
        baseline()
        repeat(3) { sample(2.1f, .7f) }
        sweep.tick(EyeFocusSweep.RETURN_MS)
        assertEquals(2.1f, sweep.distance)
        sweep.lens(2_000_000_000L, 2.1f, true, true, 1140)
        sweep.detail(2_000_000_000L, .7f, true, 1145)
        assertTrue(sweep.complete)
        assertEquals(2.1f, sweep.distance)
    }
}
