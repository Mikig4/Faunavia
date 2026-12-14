package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.PixelFormat
import android.graphics.Rect
import android.media.ImageReader
import android.os.SystemClock
import android.util.Log
import android.util.Size
import android.view.Surface
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class EyeBenchmark {
    @Test fun comparePreview() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val w = 640
        val h = 480
        val output = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 3)
        val input = ArrayBlockingQueue<Surface>(1)
        val done = CountDownLatch(1)
        val renderer = FusionRenderer(output.surface, Size(w, h), false, { input.offer(it) }, {})
        val source = BitmapFactory.decodeResource(ctx.resources, R.drawable.river_cover)
        val kingfisher = Bitmap.createBitmap(source, 1160, 0, 920, 724)
        source.recycle()
        fun example(file: String) = InstrumentationRegistry.getInstrumentation().context.assets
            .open("world/$file.jpg").use { BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 2 })!! }
        val raccoon = example("raccoon")
        val monarch = example("monarch")
        val dest = Rect(0, 0, w, h)
        val passes = AtomicInteger()
        val hits = AtomicInteger()
        val failed = AtomicInteger()
        val animalPasses = AtomicInteger()
        val animalHits = AtomicInteger()
        val animalMs = AtomicInteger()
        val boxes = AtomicInteger()
        val scout = AnimalScout(create = {
            val impl = OnDeviceAnimals(ctx.assets)
            object : AnimalDetector {
                override fun detect(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean): AnimalHint? {
                    animalPasses.incrementAndGet()
                    val before = SystemClock.uptimeMillis()
                    return impl.detect(pixels, w, h, degrees, color).also {
                        if (it != null) animalHits.incrementAndGet()
                        animalMs.addAndGet((SystemClock.uptimeMillis() - before).toInt())
                    }
                }
                override fun close() = impl.close()
            }
        }, unavailable = { failed.incrementAndGet() })
        val classifications = AtomicInteger()
        val correct = AtomicInteger()
        val species = SpeciesWorker(worldwide = true, create = { WorldSpecies(ctx.assets) }, unavailable = { failed.incrementAndGet() })
        val worker = BirdEyeWorker(create = {
            val impl = OnDeviceBirdEyes(ctx.assets)
            object : EyeDetector {
                override fun detect(luma: IntArray, w: Int, h: Int, center: FramePoint, displayDegrees: Int): FramePoint? {
                    passes.incrementAndGet()
                    return impl.detect(luma, w, h, center, displayDegrees).also { if (it != null) hits.incrementAndGet() }
                }
                override fun close() = impl.close()
            }
        }, unavailable = { failed.incrementAndGet() })
        renderer.start()
        val camera = requireNotNull(input.poll(10, TimeUnit.SECONDS))
        try {
            fun run(n: Int, enabled: Boolean, label: String, pan: Boolean = false,
                    photo: Bitmap = kingfisher, expected: String = "Alcedo atthis") {
                val pending = AtomicReference<VisualReading?>()
                var region: AnimalHint? = null
                val identity = SpeciesTrack()
                var offered = 0
                var inspections = 0
                val tracker = DigiscopingAutoTarget()
                renderer.eyeHint = null
                val gate = EyeGate()
                val movement = MovementCue()
                val shutter = SteadyShutter()
                var clear = 0
                var sampled = 0
                var total = 0.0
                val latencies = LongArray(n)
                val p0 = passes.get()
                val h0 = hits.get()
                val a0 = animalPasses.get()
                val b0 = animalHits.get()
                val ms0 = animalMs.get()
                val c0 = boxes.get()
                var tiles = 0
                val sp0 = classifications.get()
                val ok0 = correct.get()
                species.reset()
                renderer.requestTile = null
                scout.reset()
                renderer.requestColor = enabled
                val t0 = SystemClock.elapsedRealtimeNanos()
                var seen = 0
                repeat(n) { i ->
                    val start = SystemClock.elapsedRealtimeNanos()
                    if (pan) renderer.movingUntil = start + 500_000_000L
                    val canvas = camera.lockCanvas(null)
                    if (pan) {
                        val left = (i * 12) % 276
                        canvas.drawBitmap(kingfisher, Rect(left, 0, left + w, h), dest, null)
                    } else canvas.drawBitmap(photo, null, dest, null)
                    camera.unlockCanvasAndPost(canvas)
                    while (true) {
                        val image = output.acquireLatestImage()
                        if (image != null) {
                            image.close()
                            break
                        }
                        check(SystemClock.elapsedRealtimeNanos() - start < 3_000_000_000)
                        SystemClock.sleep(1)
                    }
                    val m = requireNotNull(renderer.latest)
                    val target = tracker.update(m.subjectLuma, m.width, m.height, frameCenter, m.scene,
                        m.arrival, m.dt, m.dt in 1..120, pan, if (enabled) worker else null)
                    if (target?.eye == true) seen++
                    if (pan) check(m.tile == null && m.historyWeight == 0f)
                    if (enabled && !pan) {
                        val eye = target?.takeIf { it.eye }
                        renderer.eyeHint = eye?.point
                        val pixels = m.subjectLuma
                        if (pixels == null) {
                            movement.reset()
                            scout.reset()
                        } else {
                            val cue = movement.remember(pixels, m.width, m.height, m.scene, m.arrival, 0)
                            if (m.tile != null) tiles++
                            val hint = scout.update(pixels, m.width, m.height, m.scene, m.arrival, 0, m.argb, m.tile, inspect = true)
                            renderer.requestTile = scout.nextTile(m.arrival + 45, eye?.point ?: cue?.point)
                            renderer.requestColor = scout.wantsColor(m.arrival + 45)
                            if (hint != null) boxes.incrementAndGet()
                            val current = hint ?: scout.inspectionHint()
                            if (region?.let { current == null || !sameSubject(it, current) } == true) {
                                species.reset()
                                identity.reset()
                                pending.set(null)
                            }
                            region = current
                            pending.getAndSet(null)?.let { reading ->
                                if (identity.accept(reading, current, m.arrival)) {
                                    classifications.incrementAndGet()
                                    if ((reading.guesses.firstOrNull()?.score ?: 0f) >= .45f &&
                                        identity.view?.previous?.guesses?.firstOrNull()?.scientific != reading.guesses.firstOrNull()?.scientific) {
                                        scout.confirmInspection(reading.at)
                                    }
                                    val best = identifySpecies(requireNotNull(identity.view), emptyList(), FieldContext(), 0L).firstOrNull()
                                    if (best?.guess?.scientific == expected) correct.incrementAndGet()
                                    Log.i("FaunaviaWorld", "$label ${reading.hint.source} received=${reading.guesses.firstOrNull()} suggestion=${best?.guess?.scientific}")
                                }
                            }
                            scout.takeCrop()?.let { crop ->
                                if (current != null && sameSubject(crop.hint, current)) {
                                    offered++
                                    if (current.source != RegionSource.DETECTOR) inspections++
                                    species.offer(crop) { pending.set(it) }
                                }
                            }
                        }
                        val q = eye?.point?.let { m.eyePatch?.score(it) } ?: Float.NaN
                        if (q.isFinite()) {
                            if (sampled == 0) {
                                val crop = requireNotNull(m.eyePatch)
                                val point = requireNotNull(eye?.point)
                                val x = point.x * w - crop.left
                                val y = point.y * h - crop.top
                                val scores = listOf(10f, 14f, 16f, 18f, 20f, 22f).map {
                                    eyeSharpness(crop.luma, 96, 96, x, y, it)
                                }
                                Log.i("FaunaviaEyeBench", "scores=$scores point=$point scene=${m.scene}")
                            }
                            total += q
                            sampled++
                        }
                        if (i == 1) {
                            gate.arm(null, m.arrival)
                            shutter.arm(m.arrival, sharpEye = true)
                        }
                        val ready = gate.observe(eye, m.arrival, q, m.scene, m.dt, 8f, ScopeReadiness.READY) { _, _, _ -> true }
                        if (ready) clear++
                        shutter.sample(m.arrival, eye?.shift, m.dt, 8f, eyeReady = ready)
                    }
                    val elapsed = SystemClock.elapsedRealtimeNanos() - start
                    latencies[i] = elapsed
                    if (elapsed < 33_333_333) TimeUnit.NANOSECONDS.sleep(33_333_333 - elapsed)
                }
                val duration = SystemClock.elapsedRealtimeNanos() - t0
                latencies.sort()
                val stats = "fps=" + 1e9 * n / duration + " median=" + latencies[n/2] / 1e6 +
                    " p95=" + latencies[n*95/100] / 1e6 + " misses=" + latencies.count { it > 33_333_333 }
                Log.i("FaunaviaEyeBench", "$label on=$enabled n=$n $stats passes=${passes.get()-p0} hits=${hits.get()-h0} eye=$seen clear=$clear sampled=$sampled q=${total / sampled} shutter=${shutter.state} animals=${animalPasses.get()-a0}/${animalHits.get()-b0} boxes=${boxes.get()-c0} animalMs=${animalMs.get()-ms0} hd=$tiles crops=$offered unboxed=$inspections species=${classifications.get()-sp0} correct=${correct.get()-ok0}")
            }
            run(120, true, "warmup")
            SystemClock.sleep(300)
            for ((i, enabled) in listOf(false, true, true, false).withIndex()) {
                run(240, enabled, "trial$i")
                SystemClock.sleep(300)
            }
            run(330, false, "raccoon0", photo = raccoon)
            run(330, true, "raccoon1", photo = raccoon, expected = "Procyon lotor")
            run(330, true, "monarch1", photo = monarch, expected = "Danaus plexippus")
            run(330, false, "monarch0", photo = monarch)
            run(90, false, "pan0", true)
            run(90, true, "pan1", true)
            check(failed.get() == 0 && hits.get() > 0 && animalPasses.get() > 0 && animalHits.get() > 0)
        } finally {
            species.close()
            scout.close()
            worker.close()
            renderer.close { done.countDown() }
            done.await(5, TimeUnit.SECONDS)
            camera.release()
            output.close()
            kingfisher.recycle()
            raccoon.recycle()
            monarch.recycle()
        }
    }
}
