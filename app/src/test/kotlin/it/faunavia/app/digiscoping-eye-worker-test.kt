package it.faunavia.app

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.roundToInt
import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyeWorkerTest {
    private val width = 144
    private val height = 108
    private val point = FramePoint(.5f, .5f)
    private fun eye() = IntArray(width * height) {
        val x = it % width - width / 2
        val y = it / width - height / 2
        if (x * x + y * y <= 4) 8 else 154
    }
    private fun proposal(at: Long = 100) = EyeProposal(
        requireNotNull(DigiscopingSubject.selectEye(eye(), width, height, point, at)), at, 0,
    )
    private fun DigiscopingAutoTarget.frame(
        at: Long, armed: Boolean = false, rotation: Int = 0, pan: Boolean = false, pixels: IntArray = eye(),
    ) = update(pixels, width, height, point, null, at, 33, continuous = true, turning = pan,
        degrees = rotation, allowRetarget = !armed)

    @Test fun queuedEyeNeedsLiveEvidenceAndCannotBeTransferredToAnotherScene() {
        val target = DigiscopingAutoTarget()
        target.propose(proposal())
        assertNull(target.frame(133)?.shift)
        val locked = requireNotNull(target.frame(166))
        assertTrue(locked.eye)
        assertNotNull(locked.shift)
        assertEquals(locked.id, target.frame(199, armed = true)?.id)
        assertNull(target.frame(232, pan = true))
        target.propose(proposal(180))
        target.frame(300)
        target.frame(333)
        assertFalse(target.frame(366)?.eye == true)
        target.propose(proposal(366))
        assertNull(target.frame(399, rotation = 90))
    }

    @Test fun staleMisrotatedAbsentAndLateDetectionsNeverOverrideTheArmedTarget() {
        for (case in 0..3) {
            val tracker = DigiscopingAutoTarget()
            tracker.propose(proposal())
            val at = if (case == 0) 400L else 133L
            val degrees = if (case == 1) 90 else 0
            tracker.frame(at, armed = case == 2, rotation = degrees,
                pixels = if (case == 3) IntArray(width * height) else eye())
            repeat(3) { assertFalse(tracker.frame(at + 33 * (it + 1), rotation = degrees)?.eye == true) }
        }
    }

    @Test fun stalledDetectorCannotBlockPreviewQueueWorkOrPublishAfterDisposal() {
        val running = CountDownLatch(1)
        val release = CountDownLatch(1)
        val closed = CountDownLatch(1)
        val count = AtomicInteger()
        val published = AtomicInteger()
        val time = AtomicLong(100)
        val detector = object : EyeDetector {
            override fun detect(luma: IntArray, w: Int, h: Int, center: FramePoint, displayDegrees: Int): FramePoint {
                count.incrementAndGet()
                running.countDown()
                release.await(3, TimeUnit.SECONDS)
                return point
            }
            override fun close() { closed.countDown() }
        }
        val worker = BirdEyeWorker({ detector }, { published.incrementAndGet() }, time::get, {})
        val source = eye()
        fun submit(at: Long) = worker.offer(source, width, height, point, 0, at) { published.incrementAndGet() }
        try {
            submit(100)
            assertTrue(running.await(2, TimeUnit.SECONDS))
            repeat(100) { submit(100L + it * 33) }
            worker.close()
            assertEquals(1L, release.count)
        } finally {
            release.countDown()
            worker.close()
        }
        assertTrue(closed.await(2, TimeUnit.SECONDS))
        assertEquals(1, count.get())
        assertEquals(0, published.get())
    }

    @Test fun inputMatchesScreenRotationAndPreservesAspect() {
        val input = intArrayOf(1, 2, 3, 4)
        val output = FloatArray(4)
        for ((degrees, expected) in listOf(
            0 to listOf(1, 2, 3, 4), 90 to listOf(2, 4, 1, 3),
            180 to listOf(4, 3, 2, 1), 270 to listOf(3, 1, 4, 2),
        )) {
            eyeInput(input, 2, 2, degrees, output, 2)
            assertEquals(expected, output.map { (it * 255).roundToInt() })
        }
        val wide = FloatArray(16)
        eyeInput(IntArray(8) { 255 }, 4, 2, 0, wide, 4)
        assertEquals(listOf(114, 255, 255, 114), (0..3).map { (wide[it * 4] * 255).roundToInt() })
    }
}
