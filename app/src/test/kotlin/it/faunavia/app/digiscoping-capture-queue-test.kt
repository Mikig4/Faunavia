package it.faunavia.app

import java.io.IOException
import java.util.ArrayDeque
import org.junit.Assert.*
import org.junit.Test

class DigiscopingCaptureQueueTest {
    private val photos = ArrayDeque<Runnable>()
    private val main = ArrayDeque<Runnable>()
    private val delivered = mutableListOf<String>()
    private val queue = StillCaptureQueue<String>({ photos.addLast(it) }, { main.addLast(it) }, "error") {
        delivered += it
    }

    private fun drain() {
        while (photos.isNotEmpty()) photos.removeFirst().run()
        while (main.isNotEmpty()) main.removeFirst().run()
    }

    @Test fun secondImageCanBeAcquiredBeforeTheFirstSaveEvenStarts() {
        assertTrue(queue.reserve(single = true))
        assertFalse(queue.canCapture) // No overlap between incomplete Camera2 image/result pairs.
        assertFalse(queue.reserve(single = true))
        queue.finish { "first" }
        assertTrue(queue.canCapture)
        assertFalse(queue.reserve(single = false))
        assertTrue(queue.reserve(single = true))
        queue.finish { "second" }
        assertFalse(queue.reserve(single = true))
        assertEquals(2, photos.size)
        assertTrue(delivered.isEmpty())
        photos.removeFirst().run()
        main.removeFirst().run()
        assertEquals(listOf("first"), delivered)
        assertTrue(queue.reserve(single = true))
        queue.finish { "manual" }
        drain()
        assertEquals(listOf("first", "second", "manual"), delivered)
        assertTrue(queue.canCapture)
    }

    @Test fun saveErrorCannotBeOvertakenByAnExpiredSecondRequest() {
        assertTrue(queue.reserve(single = true))
        queue.finish { throw IOException() }
        assertTrue(queue.reserve(single = true))
        queue.finish { "missed" }
        assertTrue(delivered.isEmpty())
        drain()
        assertEquals(listOf("error", "missed"), delivered)
        assertTrue(queue.canCapture)
    }

    @Test fun disconnectBetweenReservationAndSubmissionCompletesEachRequestOnce() {
        assertTrue(queue.reserve(single = true))
        queue.finish { "first" }
        assertTrue(queue.reserve(single = true))
        queue.stop("missed")
        queue.stop("again")
        drain()
        assertEquals(listOf("first", "missed"), delivered)
        assertFalse(queue.reserve(single = true))
    }

    @Test fun burstRemainsExclusiveThroughFusion() {
        assertTrue(queue.reserve(single = false))
        queue.finish { "merged" }
        assertFalse(queue.reserve(single = true))
        drain()
        assertEquals(listOf("merged"), delivered)
        assertTrue(queue.reserve(single = true))
    }

    @Test fun onlyImmediateShutterBypassesFocusAndExpiredEyeEvidenceCannotBeRetried() {
        assertTrue(freshStillRequest(9999, null, null, ready = false))
        assertTrue(freshStillRequest(1999, 1879, 2000, ready = true))
        assertFalse(freshStillRequest(1999, 1878, 2000, ready = true))
        assertFalse(freshStillRequest(1999, 1999, 2000, ready = false))
        assertFalse(freshStillRequest(2000, 1999, 2000, ready = true))
        assertFalse(freshStillRequest(1999, 2000, 2000, ready = true))
    }
}
