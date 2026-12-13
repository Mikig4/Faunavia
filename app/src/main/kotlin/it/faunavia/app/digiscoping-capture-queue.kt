package it.faunavia.app

import java.util.concurrent.Executor

/**
 * One request at a time owns the camera callbacks. Once the image and any RAW metadata
 * have arrived, storage may keep that image while the camera exposes the next one.
 * Both executors must be serial, including for errors, to keep shutter order on the UI.
 */
internal class StillCaptureQueue<T>(
    private val writer: Executor,
    private val main: Executor,
    private val saveError: T,
    private val deliver: (T) -> Unit,
) {
    private var acquiring = false
    private var outstanding = 0
    private var exclusive = false
    private var stopped = false

    val canCapture: Boolean
        get() = synchronized(this) { !stopped && !acquiring && !exclusive && outstanding < CAPACITY }

    @Synchronized fun reserve(single: Boolean): Boolean {
        if (!canCapture || !single && outstanding != 0) return false
        acquiring = true
        exclusive = !single
        outstanding++
        return true
    }

    @Synchronized fun finish(save: () -> T) {
        check(acquiring)
        acquiring = false
        writer.execute {
            val result = try { save() } catch (_: Exception) { saveError }
            main.execute {
                synchronized(this) {
                    outstanding--
                    exclusive = false
                }
                deliver(result)
            }
        }
    }

    /** A disconnect can happen between reserving on the UI and submitting on Camera2. */
    @Synchronized fun stop(interrupted: T) {
        stopped = true
        if (acquiring) finish { interrupted }
    }

    companion object {
        const val CAPACITY = 2
    }
}

internal fun freshStillRequest(now: Long, verifiedAt: Long?, until: Long?, ready: Boolean): Boolean =
    (until == null || now < until) && (verifiedAt == null || ready && now - verifiedAt in 0..120)
