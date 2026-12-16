package it.faunavia.app

import android.graphics.SurfaceTexture
import android.opengl.EGL14
import android.opengl.EGLExt
import android.opengl.GLES11Ext.GL_TEXTURE_EXTERNAL_OES
import android.opengl.GLES20.*
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Size
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToInt

/** One GL thread owns both history textures. The camera and the shutter still see the original stream. */
internal class FusionRenderer(
    private val output: Surface, private val size: Size, quarterTurn: Boolean,
    private val onInput: (Surface) -> Unit, private val onFailure: () -> Unit,
) {
    private val width = if (quarterTurn) size.height else size.width
    private val height = if (quarterTurn) size.width else size.height
    private val thread = HandlerThread("Faunavia-mirino").apply { start() }
    private val handler = Handler(thread.looper)
    private val fusion = TemporalFusion()
    @Volatile private var closed = false
    @Volatile var movingUntil = 0L
    @Volatile var subjectSize: Size? = null
    @Volatile var eyeHint: FramePoint? = null
    @Volatile var requestColor = false
    @Volatile var requestTile: ScanRequest? = null
    data class Measurement(val stamp: Long, val arrival: Long, val dt: Long, val width: Int, val height: Int,
        val scene: ImageShift?, val subjectLuma: IntArray?, val historyWeight: Float, val eyepiece: FramePoint?,
        val eyePatch: EyePatch? = null, val argb: IntArray? = null, val tile: ScanTile? = null)
    @Volatile var latest: Measurement? = null
        private set

    private var display = EGL14.EGL_NO_DISPLAY
    private var context = EGL14.EGL_NO_CONTEXT
    private var window = EGL14.EGL_NO_SURFACE
    private var cameraTexture: SurfaceTexture? = null
    private val textures = IntArray(4) // camera, two full-size history textures, analysis thumbnail
    private val buffers = IntArray(3)
    private val matrix = FloatArray(16)
    private val quad = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
        put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)); position(0)
    }
    private lateinit var live: Program
    private lateinit var merge: Program
    private lateinit var copy: Program
    private var write = 0
    private var hasHistory = false
    private var lastStamp = 0L
    private val whenClosed = mutableListOf<() -> Unit>()
    private var released = false
    private var analysisWidth = 0
    private var analysisHeight = 0
    private var previous: IntArray? = null
    private var scratch: IntArray? = null
    private lateinit var rgba: ByteBuffer
    private lateinit var packed: IntArray
    private lateinit var packedView: java.nio.IntBuffer
    private lateinit var tracker: BinocularTracker

    fun start() {
        handler.post { guarded {
            display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
            check(EGL14.eglInitialize(display, null, 0, null, 0))
            val configs = arrayOfNulls<android.opengl.EGLConfig>(1)
            val count = IntArray(1)
            val attributes = intArrayOf(EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT, EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8,
                EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8, EGL14.EGL_NONE)
            check(EGL14.eglChooseConfig(display, attributes, 0, configs, 0, 1, count, 0) && count[0] > 0)
            context = EGL14.eglCreateContext(display, configs[0], EGL14.EGL_NO_CONTEXT,
                intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
            window = EGL14.eglCreateWindowSurface(display, configs[0], output, intArrayOf(EGL14.EGL_NONE), 0)
            check(EGL14.eglMakeCurrent(display, window, window, context))
            live = Program(EXTERNAL + "void main(){ gl_FragColor = current(uv); }")
            merge = Program(EXTERNAL + MERGE)
            copy = Program("precision highp float; varying vec2 uv; uniform sampler2D history;" +
                "void main(){ gl_FragColor = texture2D(history, uv); }")
            glGenTextures(textures.size, textures, 0)
            glGenFramebuffers(buffers.size, buffers, 0)
            setupTexture(GL_TEXTURE_EXTERNAL_OES, textures[0])
            allocateTarget(0, width, height)
            allocateTarget(1, width, height)
            val input = SurfaceTexture(textures[0])
            cameraTexture = input
            input.setDefaultBufferSize(size.width, size.height)
            input.setOnFrameAvailableListener({ guarded { draw(input) } }, handler)
            onInput(Surface(input))
        } }
    }

    private fun guarded(action: () -> Unit) {
        if (closed) return
        try { action() } catch (_: RuntimeException) {
            if (!closed) close(onFailure)
        }
    }

    private fun setupTexture(target: Int, id: Int) {
        glBindTexture(target, id)
        glTexParameteri(target, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(target, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    }

    private fun allocateTarget(index: Int, w: Int, h: Int) {
        setupTexture(GL_TEXTURE_2D, textures[index + 1])
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, null)
        glBindFramebuffer(GL_FRAMEBUFFER, buffers[index])
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, textures[index + 1], 0)
        check(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE)
    }

    private fun use(program: Program) {
        glUseProgram(program.id)
        glVertexAttribPointer(0, 2, GL_FLOAT, false, 0, quad)
        glEnableVertexAttribArray(0)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_EXTERNAL_OES, textures[0])
        glUniform1i(program.camera, 0)
        glUniformMatrix4fv(program.transform, 1, false, matrix, 0)
        glActiveTexture(GL_TEXTURE1)
        glUniform1i(program.history, 1)
    }

    private fun draw(input: SurfaceTexture) {
        input.updateTexImage()
        val stamp = input.timestamp
        if (stamp == lastStamp) return
        val arrival = SystemClock.uptimeMillis()
        val dt = (stamp - lastStamp) / 1_000_000L
        lastStamp = stamp
        input.getTransformMatrix(matrix)
        val subject = subjectSize
        val w = subject?.width ?: (144f * width / maxOf(width, height)).roundToInt().coerceAtLeast(48)
        val h = subject?.height ?: (144f * height / maxOf(width, height)).roundToInt().coerceAtLeast(48)
        var turning = SystemClock.elapsedRealtimeNanos() < movingUntil
        var scene: ImageShift? = null
        var subjectLuma: IntArray? = null
        var argb: IntArray? = null
        var tile: ScanTile? = null
        var patch: EyePatch? = null
        var eyepiece: FramePoint? = null
        if (turning && subject == null) {
            previous = null
        } else {
            if (w != analysisWidth || h != analysisHeight) {
                analysisWidth = w; analysisHeight = h
                val packedWidth = maxOf(w + EyePatch.SIDE, ScanGeometry.SIDE)
                val packedHeight = maxOf(h, EyePatch.SIDE) + ScanGeometry.SIDE
                val capacity = packedWidth * packedHeight
                allocateTarget(2, packedWidth, packedHeight)
                rgba = ByteBuffer.allocateDirect(capacity * 4).order(ByteOrder.LITTLE_ENDIAN)
                packedView = rgba.asIntBuffer()
                packed = IntArray(capacity)
                previous = null
                scratch = IntArray(w * h)
                tracker = BinocularTracker(w, h)
                fusion.reset()
                hasHistory = false
            }
            glBindFramebuffer(GL_FRAMEBUFFER, buffers[2])
            glViewport(0, 0, w, h)
            use(live)
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
            // Pack an unblended, native-resolution eye crop next to the motion thumbnail.
            // A single readback keeps both samples on exactly the same camera timestamp.
            val side = EyePatch.SIDE
            val point = eyeHint
            if (point != null && !turning && minOf(width, height) >= side) {
                val left = (point.x * width - side / 2).roundToInt().coerceIn(0, width - side)
                val top = (point.y * height - side / 2).roundToInt().coerceIn(0, height - side)
                glEnable(GL_SCISSOR_TEST)
                glScissor(w, 0, side, side)
                glViewport(w - left, top + side - height, width, height)
                glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
                glDisable(GL_SCISSOR_TEST)
                patch = EyePatch(width, height, left, top)
            }
            val header = if (patch == null) h else maxOf(h, side)
            val requested = requestTile
            val request = requested?.takeIf {
                (subject == null || it.target != null) && !turning && arrival >= it.due && arrival - it.at in 0..150
            }
            val region = request?.window?.geometry(width, height)
            if (region != null) {
                // Add one tile above the tracking thumbnail, on the same live image as the eye.
                requestTile = null
                glEnable(GL_SCISSOR_TEST)
                glScissor(0, header, region.width, region.height)
                glViewport(-region.left, header + region.top + region.height - region.fullHeight,
                    region.fullWidth, region.fullHeight)
                glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
                glDisable(GL_SCISSOR_TEST)
            }
            val stride = maxOf(if (patch == null) w else w + side, region?.width ?: 0)
            val rows = header + (region?.height ?: 0)
            rgba.position(0)
            glReadPixels(0, 0, stride, rows, GL_RGBA, GL_UNSIGNED_BYTE, rgba)
            val old = previous
            val pixels = scratch ?: IntArray(w * h)
            // GL rows start at the bottom. Tracking/tap coordinates start at the top.
            packedView.position(0)
            packedView.get(packed, 0, stride * rows)
            fun unpack(offset: Int, output: IntArray, columns: Int, count: Int) {
                for (row in 0 until count) {
                    var index = (count - 1 - row) * stride + offset
                    for (x in 0 until columns) {
                        val c = packed[index++]
                        output[row * columns + x] =
                            (77 * (c and 255) + 150 * (c ushr 8 and 255) + 29 * (c ushr 16 and 255)) shr 8
                    }
                }
            }
            unpack(0, pixels, w, h)
            if (patch != null) unpack(w, patch.luma, side, side)
            if (region != null) {
                requestColor = false
                val data = IntArray(region.width * region.height)
                for (y in 0 until region.height) {
                    val source = (rows - 1 - y) * stride
                    packed.copyInto(data, y * region.width, source, source + region.width)
                }
                tile = ScanTile(request, region, data)
            } else if (requestColor && !turning && requested == null) {
                requestColor = false
                val rgb = IntArray(w * h)
                for (y in 0 until h) {
                    var i = (h - 1 - y) * stride
                    for (x in 0 until w) {
                        val c = packed[i++]
                        rgb[y * w + x] = (c and 0xff00) or ((c and 255) shl 16) or
                            (c ushr 16 and 255) or -0x1000000
                    }
                }
                argb = rgb
            }
            if (!turning && old != null && dt in 1..120) scene = tracker.motion(old, pixels)
            // The camera worker can still be matching when GL reuses this buffer.
            subjectLuma = pixels.copyOf()
            if (subject == null) eyepiece = eyepieceCenter(pixels, w, h)
            scratch = old
            previous = pixels
        }
        // A gyro event can arrive while measuring the current image.
        turning = turning || SystemClock.elapsedRealtimeNanos() < movingUntil
        val unit = 144f / maxOf(w, h)
        val weight = fusion.weight(scene?.let { ImageShift(it.x * unit, it.y * unit) }, dt, turning)
        val applied = if (hasHistory) weight else 0f
        if (weight > 0f && scene != null) {
            glBindFramebuffer(GL_FRAMEBUFFER, buffers[write])
            glViewport(0, 0, width, height)
            use(merge)
            glBindTexture(GL_TEXTURE_2D, textures[2 - write])
            glUniform1f(merge.weight, applied)
            glUniform2f(merge.shift, scene.x / w, -scene.y / h)
            glUniform2f(merge.pixel, 1f / width, 1f / height)
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
            windowViewport()
            use(copy)
            glBindTexture(GL_TEXTURE_2D, textures[1 + write])
            write = 1 - write
            hasHistory = true
        } else {
            hasHistory = false
            windowViewport()
            use(live)
        }
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        latest = Measurement(stamp, arrival, dt, w, h, scene.takeUnless { turning }, subjectLuma,
            applied, eyepiece, patch.takeUnless { turning }, argb, tile.takeUnless { turning })
        EGLExt.eglPresentationTimeANDROID(display, window, stamp)
        check(EGL14.eglSwapBuffers(display, window))
    }

    private val dimension = IntArray(1)
    private fun windowViewport() {
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        EGL14.eglQuerySurface(display, window, EGL14.EGL_WIDTH, dimension, 0)
        val w = dimension[0]
        EGL14.eglQuerySurface(display, window, EGL14.EGL_HEIGHT, dimension, 0)
        glViewport(0, 0, w, dimension[0])
    }

    fun close(after: (() -> Unit)? = null) {
        synchronized(whenClosed) {
            if (released) { after?.invoke(); return }
            if (after != null) whenClosed += after
            if (closed) return
            closed = true
        }
        handler.post {
            cameraTexture?.setOnFrameAvailableListener(null)
            cameraTexture?.release()
            if (display != EGL14.EGL_NO_DISPLAY) {
                EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
                if (window != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, window)
                if (context != EGL14.EGL_NO_CONTEXT) EGL14.eglDestroyContext(display, context)
                EGL14.eglTerminate(display)
            }
            EGL14.eglReleaseThread()
            output.release()
            thread.quitSafely()
            val callbacks = synchronized(whenClosed) {
                released = true
                whenClosed.toList().also { whenClosed.clear() }
            }
            callbacks.forEach { it() }
        }
    }

    private class Program(fragment: String) {
        val id = glCreateProgram()
        init {
            val status = IntArray(1)
            for ((type, source) in listOf(GL_VERTEX_SHADER to VERTEX, GL_FRAGMENT_SHADER to fragment)) {
                val shader = glCreateShader(type)
                glShaderSource(shader, source)
                glCompileShader(shader)
                glGetShaderiv(shader, GL_COMPILE_STATUS, status, 0)
                check(status[0] != 0) { glGetShaderInfoLog(shader) }
                glAttachShader(id, shader)
                glDeleteShader(shader)
            }
            glBindAttribLocation(id, 0, "position")
            glLinkProgram(id)
            glGetProgramiv(id, GL_LINK_STATUS, status, 0)
            check(status[0] != 0) { glGetProgramInfoLog(id) }
        }
        val camera = glGetUniformLocation(id, "camera")
        val transform = glGetUniformLocation(id, "transform")
        val history = glGetUniformLocation(id, "history")
        val weight = glGetUniformLocation(id, "weight")
        val shift = glGetUniformLocation(id, "shift")
        val pixel = glGetUniformLocation(id, "pixel")
    }

    private companion object {
        const val VERTEX = """attribute vec2 position;
            varying highp vec2 uv;
            void main(){ uv=position*0.5+0.5; gl_Position=vec4(position,0.0,1.0); }"""
        const val EXTERNAL = """#extension GL_OES_EGL_image_external : require
            precision highp float;
            uniform samplerExternalOES camera;
            uniform mat4 transform;
            varying vec2 uv;
            vec4 current(vec2 p){ return texture2D(camera,(transform*vec4(p,0.0,1.0)).xy); }
        """
        const val MERGE = """
            uniform sampler2D history;
            uniform vec2 shift, pixel;
            uniform float weight;
            float difference(vec3 a, vec3 b){ vec3 d=abs(a-b); return max(max(d.r,d.g),d.b); }
            void main(){
                vec3 now=current(uv).rgb;
                vec2 prev=uv-shift;
                if(weight==0.0 || any(lessThan(prev,pixel)) || any(greaterThan(prev,1.0-pixel))){
                    gl_FragColor=vec4(now,1.0); return;
                }
                vec3 old=texture2D(history,prev).rgb;
                vec2 dx=vec2(pixel.x,0.0), dy=vec2(0.0,pixel.y);
                float residual=difference(now,old);
                residual=max(residual,difference(current(uv+dx).rgb,texture2D(history,prev+dx).rgb));
                residual=max(residual,difference(current(uv+dy).rgb,texture2D(history,prev+dy).rgb));
                float confidence=1.0-smoothstep(0.035,0.09,residual);
                gl_FragColor=vec4(mix(now,old,confidence*weight),1.0);
            }"""
    }
}
