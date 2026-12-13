package it.faunavia.app

import java.util.concurrent.atomic.AtomicReference
import kotlin.math.hypot

/** The camera worker owns these templates. Only immutable measurements cross to the view. */
internal class DigiscopingAutoTarget {
    data class Reading(val id: Long, val point: FramePoint?, val shift: ImageShift?, val eye: Boolean = false)

    private val incoming = AtomicReference<EyeProposal?>()
    private var eyeSeen: Long? = null
    private var lastPan = 0L
    private var lastRotation: Int? = null

    fun propose(eye: EyeProposal) { incoming.set(eye) }

    private var target: DigiscopingSubject? = null
    private var started = 0L
    private var searchAfter = 0L
    private var hits = 0
    private var previousScene: ImageShift? = null

    fun update(
        pixels: IntArray?, width: Int, height: Int, center: FramePoint,
        scene: ImageShift?, at: Long, dt: Long, continuous: Boolean, turning: Boolean,
        eyes: BirdEyeWorker? = null, degrees: Int = 0, allowRetarget: Boolean = true,
        confirmId: Long? = null, eyeOnly: Boolean = false,
    ): Reading? {
        val previous = previousScene
        previousScene = scene
        // Directed global motion releases the automatic point. A flying subject alone need not release it.
        val pan = scene != null && (hypot(scene.x, scene.y) > .10f * dt ||
            (previous != null && scene.x * previous.x + scene.y * previous.y > .0016f * dt * dt))
        val rotated = lastRotation != null && lastRotation != degrees
        lastRotation = degrees
        // A still exposure can interrupt preview. Re-match only the original eye template.
        // follow(..., continuous = false) gives no motion credit across the gap.
        val resume = confirmId == started && eyeSeen != null && dt in 1..SecondShot.MAX_GAP_MS
        if (pixels == null || turning || pan || (!continuous && !resume) || rotated) {
            lastPan = at
            incoming.set(null)
            previousScene = null
            if (resume && !rotated) {
                hits = 0
                return null
            }
            eyeSeen = null
            target = null
            searchAfter = at + 65
            return null
        }
        val proposal = incoming.getAndSet(null)
        if ((allowRetarget || confirmId == started && eyeSeen != null) && at - lastPan >= 65) {
            eyes?.offer(pixels, width, height, center, degrees, at, ::propose)
            if (proposal != null && proposal.at > lastPan && proposal.degrees == degrees &&
                at - proposal.at in 1..BirdEyeWorker.MAX_AGE_MS &&
                proposal.subject.width == width && proposal.subject.height == height) {
                val candidate = proposal.subject
                // Match the exact feature from the source image against a fresh frame before upgrading.
                val match = candidate.locate(pixels, candidate.position)
                if (match != null && hypot(match.x / width - center.x, match.y / height - center.y) <= .25f) {
                    val old = target
                    if (eyeSeen == null || old == null || !old.confirmed ||
                        hypot(match.x - old.position.x, match.y - old.position.y) > 4f) {
                        if (!allowRetarget) return follow(pixels, width, height, center, at, continuous, eyeOnly)
                        candidate.observe(match, at, continuous)
                        target = candidate
                        started = at
                        hits = 1
                        eyeSeen = proposal.at
                        // No motion credit from a frame acquired before switching to the eye.
                        return Reading(started, null, null)
                    }
                    eyeSeen = proposal.at
                }
            }
        }
        return follow(pixels, width, height, center, at, continuous, eyeOnly)
    }

    private fun follow(
        pixels: IntArray, width: Int, height: Int, center: FramePoint,
        at: Long, continuous: Boolean, eyeOnly: Boolean,
    ): Reading? {
        val current = target
        if (current == null || at >= current.expiresAt || current.width != width || current.height != height) {
            target = null
            eyeSeen = null
            if (eyeOnly || at < searchAfter) return null
            searchAfter = at + 160
            target = DigiscopingSubject.autoSelect(pixels, width, height, center, ImageShift(0f, 0f), at)
                ?: return null
            started = at
            hits = 0
            return Reading(started, null, null)
        }
        val match = current.locate(pixels, current.position)
        val delta = current.observe(match, at, continuous)
        hits = if (current.confirmed) hits + 1 else 0
        if (hits < 2) return Reading(started, null, null)
        val point = FramePoint(current.position.x / width, current.position.y / height)
        if (hypot(point.x - center.x, point.y - center.y) > .25f) {
            target = null
            return null
        }
        return Reading(started, point, delta, eye = eyeSeen?.let { at - it <= 1250 } == true)
    }
}

/** Speeds are pixels/ms on a 144-pixel long edge, before preview stabilisation.
 * A second high sample distinguishes sustained movement from a single matching error.
 */
internal class ShutterMotion {
    private var peak = 0f
    private var runnerUp = 0f
    private var since = 0L
    private var last = 0L
    private var previousWindow = Float.NaN

    fun reset() {
        last = 0
        since = 0
        peak = 0f
        runnerUp = 0f
        previousWindow = Float.NaN
    }

    fun observe(at: Long, shift: ImageShift?, dt: Long) {
        if (shift == null || dt !in 1..120) return
        if (at - last > 150) reset()
        if (last == 0L || at - since >= 180) {
            previousWindow = if (last == 0L) Float.NaN else runnerUp
            since = at
            peak = 0f
            runnerUp = 0f
        }
        val speed = hypot(shift.x, shift.y) / dt
        runnerUp = maxOf(runnerUp, minOf(peak, speed))
        peak = maxOf(peak, speed)
        last = at
    }

    fun speed(at: Long): Float = when {
        last == 0L || at - last !in 0..150 -> Float.NaN
        previousWindow.isNaN() -> runnerUp
        else -> maxOf(previousWindow, runnerUp)
    }
}
