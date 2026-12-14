package it.faunavia.app

import android.Manifest
import android.content.ContentUris
import android.content.pm.PackageManager
import android.hardware.camera2.CameraManager
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.MediaStore
import android.view.KeyEvent
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.lifecycle.Lifecycle
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import it.faunavia.local.EncounterKind
import java.time.Instant
import java.util.UUID
import java.util.regex.Pattern
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
@androidx.test.filters.SdkSuppress(minSdkVersion = 29) // MediaStore publishing. API 26–28 need a user-selected folder.
class DigiscopingVideoTest {
    @get:Rule val compose = createAndroidComposeRule<DigiscopingActivity>()
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext.applicationContext as FaunaviaApplication
    private val collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI
    private val shutter = hasTestTag("digiscoping-shutter") and isEnabled()

    private fun clips(): Set<Uri> = buildSet {
        app.contentResolver.query(collection, arrayOf(MediaStore.MediaColumns._ID),
            "${MediaStore.MediaColumns.DISPLAY_NAME} LIKE ?", arrayOf("Faunavia_%.mp4"), null)!!.use { rows ->
            while (rows.moveToNext()) add(ContentUris.withAppendedId(collection, rows.getLong(0)))
        }
    }

    private fun await(matcher: SemanticsMatcher) {
        try {
            compose.waitUntil(25_000) { compose.onAllNodes(matcher).fetchSemanticsNodes().isNotEmpty() }
        } catch (failure: AssertionError) {
            throw AssertionError(compose.onRoot().printToString(), failure)
        }
    }

    private fun openVideo() {
        instrumentation.uiAutomation.grantRuntimePermission(app.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        assertTrue(DigiscopingLens.rear(app.getSystemService(CameraManager::class.java)).any { it.videoSizes.isNotEmpty() })
        await(shutter)
        compose.onNodeWithTag("capture-switch").assertTextEquals("Video").performClick()
        await(shutter and hasContentDescription("Registra video"))
        compose.onNodeWithTag("video-audio").assertTextEquals("Mic no")
        compose.onNodeWithTag("digiscoping-format").assertDoesNotExist()
    }

    private fun checkMovie(uri: Uri, audio: Boolean) {
        app.contentResolver.query(uri, arrayOf(MediaStore.MediaColumns.RELATIVE_PATH, MediaStore.MediaColumns.IS_PENDING),
            null, null, null)!!.use { rows ->
            assertTrue(rows.moveToFirst())
            assertEquals("Movies/Faunavia/", rows.getString(0))
            assertEquals(0, rows.getInt(1))
        }
        val extractor = MediaExtractor()
        try {
            extractor.setDataSource(app, uri, null)
            val formats = (0 until extractor.trackCount).map { extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME) }
            assertTrue(formats.toString(), "video/avc" in formats)
            assertEquals(audio, "audio/mp4a-latm" in formats)
        } finally { extractor.release() }
        val reader = MediaMetadataRetriever()
        try {
            reader.setDataSource(app, uri)
            assertTrue(reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong() > 0)
            val frame = requireNotNull(reader.getFrameAtTime(0, MediaMetadataRetriever.OPTION_CLOSEST_SYNC))
            assertTrue(frame.width >= 240 && frame.height >= 240)
            frame.recycle()
        } finally { reader.release() }
    }

    @Test fun volumeRecordsSilentClipAndReviewAttachesItWithoutOverwritingAnotherVideo() {
        openVideo()
        assertNotEquals(PackageManager.PERMISSION_GRANTED, app.checkSelfPermission(Manifest.permission.RECORD_AUDIO))
        val device = UiDevice.getInstance(instrumentation)
        device.wait(Until.findObject(By.res(Pattern.compile("(com\\.android\\.systemui|android):id/ok"))), 2000)?.click()
        compose.waitUntil(8000) { compose.runOnIdle { compose.activity.hasWindowFocus() } }
        val before = clips()
        try {
            instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_VOLUME_UP)
            await(hasTestTag("video-timer"))
            compose.onNodeWithTag("capture-switch").assertDoesNotExist()
            compose.onNodeWithTag("video-audio").assertIsNotEnabled()
            compose.onNodeWithTag("digiscoping-lenses").assertDoesNotExist()
            Thread.sleep(2400)
            instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_VOLUME_DOWN)
            await(hasTestTag("video-review"))
            val uri = (clips() - before).single()
            checkMovie(uri, false)
            compose.onNodeWithText("Apri").performClick()
            await(hasTestTag("video-preview-play") and isEnabled())
            compose.onNodeWithText("Chiudi video").performClick()
            compose.onNodeWithText("Salva nel diario").performClick()
            await(hasText("Salvato ✓"))
            runBlocking {
                val entry = app.repositories.fieldEntries().single()
                val id = requireNotNull(entry.draftId)
                val video = requireNotNull(app.memoryVideos.get(id))
                VideoInspection.validate(video, app.privateVideos.file(video.relativePath))
                val clip = RecordedClip(uri, 0, null, video.durationMs, video.byteSize, video.sha256)
                val destination = FieldDestination(null, null, id)
                val failure = runCatching {
                    app.fieldEncounters.save(UUID.randomUUID().toString(), destination, Instant.now(), null, EncounterKind.SEEN, video = clip)
                }.exceptionOrNull()
                assertTrue(failure is VideoFailure)
                assertEquals(video, app.memoryVideos.get(id))
                assertEquals(listOf(entry), app.repositories.encounters(id))
                val badId = UUID.randomUUID().toString()
                val changed = runCatching {
                    app.fieldEncounters.save(badId, FieldDestination(null, null, null), Instant.now(), null,
                        EncounterKind.SEEN, video = clip.copy(hash = "0".repeat(64)))
                }.exceptionOrNull()
                assertTrue(changed is VideoFailure)
                assertNull(app.memoryVideos.get(badId))
                assertNull(app.repositories.encounter(badId))
                assertFalse(app.repositories.unidentified.list().any { it.input.id == badId })
            }
            compose.onNodeWithTag("capture-switch").assertTextEquals("Foto").performClick()
            await(shutter and hasContentDescription("Scatta quando è ferma"))
            compose.onNodeWithTag("digiscoping-format").assertIsDisplayed()
        } finally { (clips() - before).forEach { app.contentResolver.delete(it, null, null) } }
    }

    @Test fun touchRecordsTwiceWithOptInAudioAndPauseFinalizesLastClip() {
        openVideo()
        instrumentation.uiAutomation.grantRuntimePermission(app.packageName, Manifest.permission.RECORD_AUDIO)
        compose.onNodeWithTag("video-audio").performClick()
        compose.onNodeWithTag("video-audio").assertTextEquals("Mic sì")
        val before = clips()
        try {
            repeat(2) { index ->
                await(shutter and hasContentDescription("Registra video"))
                compose.onNodeWithTag("digiscoping-shutter").performClick()
                await(hasTestTag("video-timer"))
                Thread.sleep(2400)
                if (index == 0) compose.onNodeWithTag("digiscoping-shutter").performClick()
                else {
                    compose.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
                    compose.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
                }
                await(hasTestTag("video-review"))
                assertEquals(index + 1, (clips() - before).size)
            }
            (clips() - before).forEach { checkMovie(it, true) }
        } finally { (clips() - before).forEach { app.contentResolver.delete(it, null, null) } }
    }
}
