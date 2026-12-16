package it.faunavia.app

import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.net.ConnectivityManager
import android.os.SystemClock
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.core.graphics.scale
import androidx.lifecycle.ViewModelProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import it.faunavia.domain.GeoPoint
import it.faunavia.domain.MemoryVideo
import it.faunavia.domain.ObservationDraft
import it.faunavia.domain.UnidentifiedInput
import it.faunavia.local.FaunaviaDatabase
import it.faunavia.local.LocalRepositories
import it.faunavia.testing.FakeClock
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OfflineRecognitionDeviceTest {
    @get:Rule val compose = createAndroidComposeRule<AnalysisTestActivity>()
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val root = File(context.noBackupFilesDir, "recognition-test")
    private val database = "recognition-test.db"
    private var db: FaunaviaDatabase? = null

    @After fun cleanup() {
        AnalysisTestActivity.testContent = null
        db?.close()
        context.deleteDatabase(database)
        root.deleteRecursively()
    }

    /** Only change settings on the disposable emulator. Always restore them, even on assertion failure. */
    private fun offline(block: () -> Unit) {
        val device = UiDevice.getInstance(instrumentation)
        fun shell(command: String) = device.executeShellCommand(command).trim()
        val emulator = shell("getprop ro.kernel.qemu") == "1" || shell("getprop ro.boot.qemu") == "1"
        val airplane = shell("settings get global airplane_mode_on") == "1"
        val wifi = shell("settings get global wifi_on") == "1"
        val network = requireNotNull(context.getSystemService(ConnectivityManager::class.java))
        try {
            if (emulator) {
                if (!airplane) shell("cmd connectivity airplane-mode enable")
                if (wifi) shell("svc wifi disable")
                assertEquals("1", shell("settings get global airplane_mode_on"))
            }
            val deadline = SystemClock.elapsedRealtime() + 15_000
            while (network.activeNetwork != null && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(100)
            assertNull("The test requires a disconnected device", network.activeNetwork)
            block()
            assertNull("Network became available during analysis", network.activeNetwork)
        } finally {
            if (emulator) {
                if (!airplane) shell("cmd connectivity airplane-mode disable")
                if (wifi) shell("svc wifi enable")
            }
        }
    }

    private fun picture(left: Int, w: Int, h: Int): Bitmap {
        val original = BitmapFactory.decodeResource(context.resources, R.drawable.river_cover)
        val crop = Bitmap.createBitmap(original, left, 0, 920, 724)
        return crop.scale(w, h).also { crop.recycle(); original.recycle() }
    }

    @Test fun smallBirdIsLocalizedOnFreshFramesWithThePackagedModelsOffline() = offline {
        val river = picture(0, 640, 480)
        val bird = picture(1160, 108, 85)
        val scene = river.copy(Bitmap.Config.ARGB_8888, true)
        Canvas(scene).drawBitmap(bird, 266f, 102f, null)
        val pixels = IntArray(640 * 480)
        scene.getPixels(pixels, 0, 640, 0, 0, 640, 480)
        val target = FramePoint(.51f, .31f)
        val path = ScanPath()
        val tile = path.next(640, 480, target, progressive = true).geometry(640, 480)
        val detail = IntArray(tile.width * tile.height)
        scene.getPixels(detail, 0, tile.width, tile.left, tile.top, tile.width, tile.height)
        OnDeviceAnimals(context.assets).use { detector ->
            val box = requireNotNull(detector.detect(detail, tile.width, tile.height, 0, true))
            val restored = tile.restore(box)
            assertTrue(restored.bird && restored.covers(target))
            assertFalse(restored.covers(FramePoint(.1f, .1f)))
            val crop = requireNotNull(animalCrop(pixels, 640, 480, 0, 100, restored, restored))
            OfflineSpecies(context.assets) { fail("European model unavailable") }.use { species ->
                assertEquals("Alcedo atthis", species.classify(crop).firstOrNull()?.scientific)
                // Feed increasingly small bird crops through the actual two-stage classifier.
                // Bilinear sampling can vary by device. At least one must trigger review and agree.
                val answers = listOf(44, 40, 38, 36, 34, 32).map { width ->
                    val height = (width * 724 + 460) / 920
                    val image = picture(1160, width, height)
                    val rgb = IntArray(width * height)
                    image.getPixels(rgb, 0, width, 0, 0, width, height)
                    image.recycle()
                    species.classify(AnimalCrop(rgb, width, height, 0, 200, restored)).firstOrNull()
                }
                assertTrue(answers.toString(), answers.any { it?.scientific == "Alcedo atthis" && it.review == BirdReview.BOTH })
                val classifier = FrameRecognition(detector, species)
                val tracks = MediaTracks()
                runBlocking {
                    for (at in listOf(300L, 1050L)) {
                        val readings = classifier.read(scene, at, false)
                        assertTrue(readings.toString(), readings.any { it.region.covers(target) && it.guess.scientific == "Alcedo atthis" })
                        tracks.addFrame(readings)
                    }
                }
                assertTrue(tracks.results(false).any { it.frames == 2 && it.scientific == "Alcedo atthis" })
            }
        }
        listOf(scene, river, bird).forEach { it.recycle() }
    }

    @Test fun realMonarchAndRecordedLocalDatesUseOnlyOfflineHabitatAndEarlierDiaryEntries() = offline {
        val profiles = WildlifeProfiles(context.assets)
        val labels = worldLabels(context.assets).filterNotNull().associateBy { it.scientific }
        val rows = context.assets.open("field-wildlife.tsv").bufferedReader().useLines { lines ->
            lines.filterNot { it.startsWith('#') }.map { it.split('\t') }.toList()
        }
        assertEquals(18, rows.size)
        for (row in rows) {
            val label = requireNotNull(labels[row[0]])
            assertEquals(row[1], label.taxon)
            val habitat = FieldHabitat.valueOf(row[2].substringBefore(','))
            val site = FieldContext(wildlife = WildlifeContext(table = profiles, habitat = habitat))
            assertTrue(label.scientific, site.wildlifeHints(label).habitat)
        }
        val local = LocalRepositories(FaunaviaDatabase.open(context, database).also { db = it }, FakeClock(f8bNow.toEpochMilli()))
        val manager = MemoryPhotos(PrivatePhotoStore(context, root), local.diary, local.unidentified, history = local::fieldHistory)
        val monarch = f8bTaxon.copy(id = "fixture:monarch", scientificName = "Danaus plexippus", commonName = "Monarca")
        val zone = ZoneId.of("America/New_York")
        val point = GeoPoint(40.75, -74.0)
        val recorded = runBlocking {
            local.catalogue.saveTaxon(monarch)
            for (days in listOf(730, 365, 0)) {
                local.diary.create(ObservationDraft("old-$days", monarch.id, f8bNow.minusSeconds(days * 86400L), zone, point))
            }
            assertTrue(manager.recordedContext("old-730").history.isEmpty())
            assertTrue(manager.recordedContext("old-365").wildlife.seasonalHistory.isEmpty())
            local.unidentified.save(UnidentifiedInput("no-fix", f8bNow, zone))
            assertNull(manager.recordedContext("no-fix").wildlife.point)
            manager.recordedContext("old-0")
        }
        assertEquals(point, recorded.wildlife.point)
        assertEquals(9, recorded.wildlife.month)
        val site = recorded.copy(wildlife = recorded.wildlife.copy(table = profiles, habitat = FieldHabitat.OPEN))
        val original = instrumentation.context.assets.open("world/monarch.jpg").use {
            requireNotNull(BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 4 }))
        }
        val bitmap = original.scale(320, original.height * 320 / original.width)
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        WorldSpecies(context.assets).use { model ->
            fun read(at: Long): VisualReading {
                val crop = requireNotNull(inspectionCrop(pixels, bitmap.width, bitmap.height, 0, at, null))
                return VisualReading(at, crop.hint, model.classify(crop))
            }
            val first = read(1000)
            assertTrue(identifySpecies(SpeciesView(first), emptyList(), site, 1000).isEmpty())
            val view = SpeciesView(read(3000), first)
            val neutral = identifySpecies(view, emptyList(), FieldContext(), 3000).single()
            val supported = identifySpecies(view, emptyList(), site, 3000).single()
            assertEquals(monarch.scientificName, supported.guess.scientific)
            assertTrue(supported.nearby && supported.seasonal && supported.habitat)
            assertEquals(neutral.guess, supported.guess)
            assertTrue(supported.rank > neutral.rank)
        }
        bitmap.recycle()
        original.recycle()
    }

    private fun readCall(name: String): ShortArray {
        val bytes = instrumentation.context.assets.open("recognition/$name-44100.pcm").use { it.readBytes() }
        return ShortArray(FieldCallClassifier.SAMPLES).also {
            ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(it)
        }
    }

    @Test fun naturalOverlapsRecoverBothAnnotatedSpeciesWithoutDoubleCountingOffline() = offline {
        val recordings = listOf(
            Triple("xc540844", "Turdus pilaris", "Turdus iliacus"),
            Triple("xc738784", "Corvus corax", "Phylloscopus collybita"),
        )
        runBlocking {
            FieldCallClassifier(context.assets).use { model ->
                for ((name, first, second) in recordings) {
                    val pcm = readCall(name)
                    val passes = mutableListOf<List<CallGuess>>()
                    val review = CallOverlap { samples, rate -> model.classify(samples, rate).also { passes.add(it) } }
                    val guesses = review.analyze(pcm, 3000)
                    val raw = passes.first()
                    assertEquals(passes.toString(), listOf(first), raw.filter { it.distinct }.map { it.scientific })
                    assertEquals(passes.toString(), second, guesses.singleOrNull { it.background }?.scientific)
                    assertEquals(raw, guesses.map { it.copy(background = false) })
                    assertEquals(5, passes.size)
                    val history = CallHistory()
                    val hints = history.update(pcm.size.toLong(), guesses)
                    assertEquals(listOf(first, second), hints.map { it.species.scientific })
                    assertFalse(history.alert || hints.any { it.repeated })
                    val recent = timedCalls(hints, 3000)
                    val handoff = Intent().apply { putRecentCalls(recent, 3100) }
                    assertEquals(recent, handoff.recentCalls(3200))
                    assertTrue(handoff.recentCalls(23000).isEmpty())
                }
            }
        }
    }

    @Test fun distinctBandsRecoverTheQuieterRealCallOnceInPcmAndAacOffline() = offline {
        val low = readCall("wood-pigeon")
        val high = readCall("crested-lark")
        val mix = ShortArray(low.size) { i -> (low[i] + high[i] * 4.2f).toInt().toShort() }
        val pigeon = "Columba palumbus"
        val lark = "Galerida cristata"
        runBlocking {
            FieldCallClassifier(context.assets).use { model ->
                val baseline = model.classify(mix)
                assertEquals(baseline.toString(), listOf(lark), baseline.filter { it.distinct }.map { it.scientific })
                val guesses = CallOverlap(model::classify).analyze(mix, 3000)
                val history = CallHistory()
                val hints = history.update(mix.size.toLong(), guesses)
                assertEquals(guesses.toString(), setOf(pigeon, lark), hints.map { it.species.scientific }.toSet())
                assertEquals(pigeon, guesses.single { it.background }.scientific)
                assertTrue(hints.none { it.repeated } && !history.alert)
                val recent = timedCalls(hints, 3000)
                val handoff = Intent().apply { putRecentCalls(recent, 3100) }
                assertEquals(10, requireNotNull(handoff.extras).size())
                assertEquals(recent, handoff.recentCalls(3200))
                assertTrue(handoff.recentCalls(23000).isEmpty())
                for ((sample, expected) in listOf(low to pigeon, high to lark)) {
                    val single = CallOverlap(model::classify).analyze(sample, 3000)
                    assertEquals(single.toString(), listOf(expected), single.filter { it.distinct }.map { it.scientific })
                }
                assertTrue(CallOverlap(model::classify).analyze(ShortArray(mix.size), 3000).isEmpty())
            }
            check(root.mkdirs() || root.isDirectory)
            val clip = File(root, "overlap.mp4")
            videoFixture(clip, sound = mix)
            val calls = clipCalls(context.assets, clip, ClipSchedule(6000)) { _, _ -> }.calls
            assertEquals(calls.toString(), setOf(lark, pigeon), calls.map { it.scientific }.toSet())
            assertTrue(calls.toString(), calls.single { it.scientific == pigeon }.background)
            assertTrue(calls.all { it.heard && it.startMs == 0L && it.endMs == 3000L && it.frames == 0 })
        }
    }

    @Test fun missingOrTooShortAudioIsReportedWithoutInventingACall() = offline {
        val file = File(root, "silent.mp4")
        check(root.mkdirs() || root.isDirectory)
        runBlocking {
            videoFixture(file, withAudio = false)
            val silent = clipCalls(context.assets, file, ClipSchedule(6000)) { _, _ -> fail("Missing track") }
            assertTrue(silent.calls.isEmpty())
            assertEquals("Video senza traccia audio.", silent.notice)
            videoFixture(file)
            val short = clipCalls(context.assets, file, ClipSchedule(2999)) { _, _ -> fail("Incomplete window") }
            assertTrue(short.calls.isEmpty())
            assertEquals("Servono almeno 3 secondi di audio.", short.notice)
        }
    }

    @Test fun gallerySeparatesRealOffscreenCallAndSavesTheUnmarkedFrameToItsDraftOffline() = offline {
        val id = "unidentified"
        val local = LocalRepositories(FaunaviaDatabase.open(context, database).also { db = it }, FakeClock(f8bNow.toEpochMilli()))
        val store = PrivatePhotoStore(context, root)
        val movies = PrivateVideoStore(context, store, root)
        val videos = MemoryVideos(movies, local.videos, store)
        val manager = MemoryPhotos(store, local.diary, local.unidentified, videos)
        val relative = "videos/${UUID.randomUUID()}/clip.mp4"
        val file = movies.file(relative)
        check(requireNotNull(file.parentFile).mkdirs())
        val bytes = instrumentation.context.assets.open("recognition/wood-pigeon-44100.pcm").use { it.readBytes() }
        val sound = ShortArray(6 * 44100)
        ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(sound)
        val frame = picture(1160, 320, 240)
        try { videoFixture(file, frame, sound = sound) } finally { frame.recycle() }
        val info = VideoInspection.info(file)
        val video = MemoryVideo(id, relative, VideoInspection.hash(file), file.length(), info.durationMs, info.width, info.height)
        runBlocking {
            local.unidentified.save(UnidentifiedInput(id, f8bNow, ZoneId.of("Europe/Rome")))
            local.videos.save(video)
        }
        val open = mutableStateOf(true)
        compose.activityRule.scenario.onActivity { activity ->
            activity.showTestContent { FaunaviaTheme { if (open.value) PhotoGallery(id, manager) { open.value = false } } }
        }
        val model = ViewModelProvider(compose.activity).get("recognition-$id", MediaRecognitionModel::class.java)
        val list = compose.onNodeWithTag("photo-list")
        list.performScrollToNode(hasTestTag("memory-video"))
        val videoModel = ViewModelProvider(compose.activity).get("video-$id", MemoryVideoModel::class.java)
        compose.waitUntil(20_000) { videoModel.loaded }
        list.performScrollToNode(hasTestTag("analyze-video"))
        compose.onNodeWithTag("analyze-video").performClick()
        compose.waitUntil(150_000) { model.error != null || model.report != null }
        assertNull(model.error)
        val report = requireNotNull(model.report)
        val seen = report.sightings.single { it.scientific == "Alcedo atthis" }
        assertFalse(seen.heard)
        assertTrue(seen.frames >= 2 && requireNotNull(seen.bestMs) in 2000L..3999L)
        assertTrue(report.toString(), report.sightings.any {
            it.scientific == "Columba palumbus" && it.heard && it.frames == 0 && it.bestMs == null
        })
        assertTrue(runBlocking { manager.list(id) }.isEmpty())
        val results = compose.onNode(hasScrollToIndexAction() and hasAnyAncestor(hasTestTag("recognition-dialog")))
        results.performScrollToNode(hasText("Solo audio", substring = true))
        compose.onNodeWithText("Solo audio", substring = true).assertExists()
        val save = "save-frame-${report.sightings.indexOf(seen)}"
        results.performScrollToNode(hasTestTag(save))
        compose.onNodeWithTag(save).performClick()
        compose.waitUntil(15_000) { model.saved.isNotEmpty() || model.error != null }
        assertNull(model.error)
        val photo = runBlocking { manager.list(id).single() }
        assertEquals(320, photo.width)
        assertEquals(240, photo.height)
        assertNotNull(store.verifiedFile(photo))
        assertEquals(video, runBlocking { videos.get(id) })
        VideoInspection.validate(video, file)
        assertNotNull(runBlocking { local.unidentified.get(id) })
        assertNull(runBlocking { local.diary.get(id) })
        compose.onNode(hasText("Chiudi") and hasAnyAncestor(hasTestTag("recognition-dialog"))).performClick()
        compose.waitUntil(15_000) { model.source == null && !ViewModelProvider(compose.activity)
            .get("photos-$id", PhotoGalleryModel::class.java).busy }
        list.performScrollToNode(hasTestTag("analyze-photo-${photo.id}"))
        compose.onNodeWithTag("analyze-photo-${photo.id}").performClick()
        compose.waitUntil(90_000) { model.error != null || model.report != null }
        assertNull(model.error)
        assertTrue(model.report.toString(), requireNotNull(model.report).sightings.any {
            it.scientific == "Alcedo atthis" && it.frames == 1 && !it.heard
        })
        compose.onNodeWithTag("media-habitat").performClick()
        compose.onNodeWithText("Acque interne").performClick()
        compose.waitForIdle()
        val water = requireNotNull(model.report)
        assertEquals(FieldHabitat.WATER, water.habitat)
        assertTrue(water.sightings.any { it.scientific == "Alcedo atthis" && "ambiente" in it.contextLabels })
        assertEquals(listOf(photo), runBlocking { manager.list(id) })
        runBlocking {
            val staleGeneration = store.restoreGeneration
            store.restoreGeneration++
            try {
                manager.attachFrame(video, requireNotNull(seen.bestMs), staleGeneration)
                fail("A result created before a restore must not add another frame")
            } catch (_: PhotoFailure) {
                assertEquals(listOf(photo), manager.list(id))
            }
        }
        compose.onNode(hasText("Chiudi") and hasAnyAncestor(hasTestTag("recognition-dialog"))).performClick()
        list.performScrollToNode(hasTestTag("photo-close"))
        compose.onNodeWithTag("photo-close").performClick()
        compose.waitForIdle()
    }
}
