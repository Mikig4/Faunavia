package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingVideoProfilesTest {
    private val full = VideoProfile(1920, 1080, 33_333_333)
    private val hd = VideoProfile(1280, 720, 33_333_333)
    private val small = VideoProfile(640, 480, 0)

    @Test fun prefersFullHdWithSmallerRetryAndRejectsUhdAndOddBuffers() {
        assertEquals(listOf(full, hd), videoProfiles(listOf(small, hd, VideoProfile(3840, 2160, 0),
            full.copy(width = 1919), full)))
        assertEquals(listOf(small), videoProfiles(listOf(small)))
        assertTrue(videoProfiles(listOf(full.copy(height = 1440), small.copy(height = 241))).isEmpty())
    }

    @Test fun prefersRealtimeOverLargerSlowStreams() {
        assertEquals(listOf(hd, small), videoProfiles(listOf(full.copy(frameNanos = 100_000_000), small, hd)))
        assertEquals(listOf(full), videoProfiles(listOf(full, full)))
    }

    @Test fun timerIsMonotonicAcrossMinuteAndHourBoundaries() {
        assertEquals("00:00", recordingTime(-1))
        assertEquals("00:59", recordingTime(59_999))
        assertEquals("01:00", recordingTime(60_000))
        assertEquals("60:01", recordingTime(3_601_000))
    }
}
