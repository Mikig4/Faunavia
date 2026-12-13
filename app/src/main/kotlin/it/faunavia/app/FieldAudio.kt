package it.faunavia.app

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTimestamp
import android.media.MediaRecorder
import android.os.SystemClock
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlinx.coroutines.flow.MutableStateFlow

/** The microphone keeps only the last eight seconds in RAM until explicitly saved. */
internal class CallBuffer {
    data class Window(val end: Long, val pcm: ShortArray, val endMs: Long?)
    companion object {
        const val RATE = 44100
        const val CAPACITY = RATE * 8
        const val MAX_BYTES = 44L + CAPACITY * 2
        fun header(samples: Int): ByteArray = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray()); putInt(36 + samples * 2); put("WAVEfmt ".toByteArray()); putInt(16)
            putShort(1); putShort(1); putInt(RATE); putInt(RATE * 2); putShort(2); putShort(16)
            put("data".toByteArray()); putInt(samples * 2)
        }.array()
        fun validate(file: File) {
            val size = file.length()
            require(size in 46..MAX_BYTES && size % 2 == 0L)
            val actual = ByteArray(44)
            file.inputStream().use { java.io.DataInputStream(it).readFully(actual) }
            require(header(((size - 44) / 2).toInt()).contentEquals(actual))
        }
    }

    private val samples = ShortArray(CAPACITY)
    private var next = 0
    private var count = 0
    private var written = 0L
    private var lastTime: Long? = null
    private var timed = 0
    @Volatile var level = 0f
        private set

    @Synchronized fun append(data: ShortArray, length: Int, endMs: Long? = null) {
        val previous = lastTime
        if (previous == null || endMs == null || kotlin.math.abs(endMs - previous - length * 1000L / RATE) > 100) {
            timed = 0
        }
        lastTime = endMs
        if (endMs != null) timed = minOf(CAPACITY, timed + length)
        var power = 0.0
        for (i in 0 until length) {
            power += data[i].toDouble() * data[i]
            samples[next] = data[i]
            next = (next + 1) % CAPACITY
        }
        count = minOf(CAPACITY, count + length)
        written += length
        // Map the last chunk's RMS (-66 to -6 dBFS) to the meter, independent of inference.
        level = ((kotlin.math.log10(1.0 + power / maxOf(1, length)) - 2.43) / 6).toFloat().coerceIn(0f, 1f)
    }

    @Synchronized fun latest(size: Int, after: Long): Window? {
        require(size in 1..CAPACITY)
        if (count < size || written - after < RATE) return null
        val pcm = ShortArray(size)
        val start = (next - size + CAPACITY) % CAPACITY
        val split = minOf(size, CAPACITY - start)
        samples.copyInto(pcm, 0, start, start + split)
        if (split < size) samples.copyInto(pcm, split, 0, size - split)
        return Window(written, pcm, lastTime.takeIf { timed >= size })
    }

    @Synchronized fun ready() = count >= RATE / 4

    @Synchronized fun wav(): ByteArray? {
        if (count < RATE / 4) return null
        return ByteBuffer.allocate(44 + count * 2).order(ByteOrder.LITTLE_ENDIAN).apply {
            put(header(count))
            val first = (next - count + CAPACITY) % CAPACITY
            for (i in 0 until count) putShort(samples[(first + i) % CAPACITY])
        }.array()
    }
}

internal data class CallInput(val id: Int, val type: Int)

@SuppressLint("MissingPermission") // The listening control requests RECORD_AUDIO before construction.
internal class FieldListener(private val onError: () -> Unit) : AutoCloseable {
    val buffer = CallBuffer()
    val input = MutableStateFlow<CallInput?>(null)
    private val minimum = AudioRecord.getMinBufferSize(CallBuffer.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    private val record = AudioRecord(MediaRecorder.AudioSource.MIC, CallBuffer.RATE, AudioFormat.CHANNEL_IN_MONO,
        AudioFormat.ENCODING_PCM_16BIT, maxOf(8192, minimum * 2))
    @Volatile private var running = true
    init {
        try {
            check(record.state == AudioRecord.STATE_INITIALIZED)
            record.startRecording()
            check(record.recordingState == AudioRecord.RECORDSTATE_RECORDING)
        } catch (failure: Exception) { record.release(); throw failure }
    }
    private val thread = kotlin.concurrent.thread(name = "Faunavia-ascolto") {
        val chunk = ShortArray(2048)
        val stamp = AudioTimestamp()
        var frames = 0L
        var refreshAt = 0L
        var origin: Long? = null
        try {
            val guard = record.bufferSizeInFrames * 1000L / CallBuffer.RATE
            while (running) {
                val n = record.read(chunk, 0, chunk.size)
                if (n <= 0 || !running) break
                frames += n
                val now = SystemClock.elapsedRealtime()
                // Match SensorEvent.timestamp on the boot clock, independently of inference latency.
                if (now >= refreshAt) {
                    input.value = runCatching { record.routedDevice?.let { CallInput(it.id, it.type) } }.getOrNull()
                    origin = runCatching {
                        if (record.getTimestamp(stamp, AudioTimestamp.TIMEBASE_BOOTTIME) == AudioRecord.SUCCESS)
                            stamp.nanoTime / 1_000_000 - stamp.framePosition * 1000 / CallBuffer.RATE
                        else null
                    }.getOrNull()
                    refreshAt = now + 500
                }
                val end = origin?.plus(frames * 1000 / CallBuffer.RATE)?.takeIf { now - it in -25L..500L }
                // Some recorders lack hardware timestamps. Include the full input buffer as a guard.
                buffer.append(chunk, n, end ?: (now - guard))
            }
        } catch (_: IllegalStateException) {
            // Some recorders throw instead of returning ERROR_DEAD_OBJECT on route loss.
        } finally {
            if (running) android.os.Handler(android.os.Looper.getMainLooper()).post {
                if (running) {
                    close()
                    onError()
                }
            }
        }
    }
    override fun close() {
        if (!running) return
        running = false
        try { runCatching { record.stop() }; thread.join(500) } finally { record.release() }
    }
}
