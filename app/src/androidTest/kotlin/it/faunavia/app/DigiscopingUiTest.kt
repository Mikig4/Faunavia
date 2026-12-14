package it.faunavia.app

import android.Manifest
import android.content.ContentUris
import android.content.pm.ActivityInfo
import android.graphics.Bitmap
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.provider.MediaStore
import android.view.KeyEvent
import android.view.TextureView
import android.view.View
import android.view.ViewGroup
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.core.view.descendants
import androidx.lifecycle.Lifecycle
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import java.io.IOException
import java.io.File
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.regex.Pattern
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DigiscopingUiTest {
    @get:Rule val compose = createAndroidComposeRule<DigiscopingActivity>()
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI

    private fun focusForHardwareKeys() {
        // On first use SystemUI owns hardware keys until its fullscreen tutorial is acknowledged.
        val device = UiDevice.getInstance(instrumentation)
        val confirmation = By.res(Pattern.compile("(com\\.android\\.systemui|android):id/ok"))
        device.wait(Until.findObject(confirmation), 2000)?.click()
        compose.waitUntil(8000) { compose.runOnIdle { compose.activity.hasWindowFocus() } }
    }

    private fun useGeneralShutter() {
        compose.onNodeWithTag("digiscoping-optic").performClick()
        compose.onNodeWithTag("digiscoping-eye").assertIsSelected().performClick()
        compose.onNode(hasText("Binocolo") and hasAnyAncestor(isPopup())).performClick()
        compose.waitUntil(8000) { compose.runOnIdle { compose.activity.hasWindowFocus() } }
    }

    private fun originals(): Set<Long> {
        val result = mutableSetOf<Long>()
        context.contentResolver.query(collection, arrayOf(MediaStore.MediaColumns._ID),
            "${MediaStore.MediaColumns.DISPLAY_NAME} LIKE ?", arrayOf("Faunavia_%"), null)!!.use {
            while (it.moveToNext()) result += it.getLong(0)
        }
        return result
    }

    @Test fun cameraOpensOnlyAfterPermissionAndCapturesThroughTheViewfinderWhenAvailable() {
        compose.onNodeWithText("Consenti fotocamera").assertIsDisplayed()
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        val lenses = DigiscopingLens.rear(context.getSystemService(CameraManager::class.java))
        if (lenses.isEmpty()) {
            compose.onNodeWithText("Nessuna fotocamera posteriore disponibile.").assertIsDisplayed()
            return
        }
        val before = originals()
        try {
            fun capture(keyCode: Int? = null): Long {
                val existing = originals()
                compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
                if (keyCode == null) compose.onNodeWithTag("digiscoping-shutter").performClick()
                else instrumentation.sendKeyDownUpSync(keyCode)
                compose.waitUntil(20_000) {
                    compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty() ||
                        (compose.onAllNodesWithText("Foto salvata in Immagini/Faunavia.").fetchSemanticsNodes().isNotEmpty() &&
                            (originals() - existing).isNotEmpty())
                }
                if (compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty()) {
                    if (keyCode == null) compose.onNodeWithText("Scatta subito").performClick()
                    else instrumentation.sendKeyDownUpSync(keyCode)
                }
                compose.waitUntil(15_000) { compose.onAllNodesWithText("Foto salvata in Immagini/Faunavia.").fetchSemanticsNodes().isNotEmpty() }
                return (originals() - existing).single()
            }
            val jpeg = capture()
            context.contentResolver.openInputStream(ContentUris.withAppendedId(collection, jpeg))!!.use {
                assertEquals(0xff, it.read()); assertEquals(0xd8, it.read())
            }
            if (compose.onAllNodesWithText("Blocca AF").fetchSemanticsNodes().isNotEmpty()) {
                compose.onNodeWithText("Blocca AF").performClick()
                compose.waitUntil(8000) {
                    listOf("AF bloccato", "Riprova AF", "AF n/d").any { label -> compose.onAllNodesWithText(label).fetchSemanticsNodes().isNotEmpty() }
                }
                if (compose.onAllNodesWithText("AF bloccato").fetchSemanticsNodes().isNotEmpty()) {
                    compose.onNodeWithText("AF bloccato").performClick()
                    compose.waitUntil(5000) { compose.onAllNodesWithText("Blocca AF").fetchSemanticsNodes().isNotEmpty() }
                }
            }
            val singleOriginals = originals()
            compose.onNodeWithText("Scatto ×1").performClick()
            compose.onNodeWithTag("digiscoping-shutter").performClick()
            compose.waitUntil(20_000) {
                compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty() || (originals() - singleOriginals).size == 3
            }
            if (compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty()) compose.onNodeWithText("Scatta subito").performClick()
            compose.waitUntil(25_000) {
                listOf("Più nitido al centro", "Più nitido nella zona di misura").any {
                    compose.onAllNodesWithText(it, substring = true).fetchSemanticsNodes().isNotEmpty()
                }
            }
            assertEquals(3, (originals() - singleOriginals).size)
            compose.onNodeWithText("Salva nel diario").performClick()
            compose.waitUntil(20_000) { compose.onAllNodesWithText("Salvato ✓").fetchSemanticsNodes().isNotEmpty() }
            val local = (context.applicationContext as FaunaviaApplication).repositories
            kotlinx.coroutines.runBlocking {
                val draft = local.unidentified.list().single { local.encounters(it.input.id).isNotEmpty() }
                assertEquals(1, local.unidentified.photos(draft.input.id).size)
                assertNull(draft.input.location)
            }
            compose.onNodeWithText("Raffica ×3").performClick()
            compose.onNodeWithText("Fusione ×5").assertExists()
            focusForHardwareKeys()
            val beforeFusion = originals()
            // An explicit sequence starts immediately and never schedules a second sequence.
            instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_VOLUME_DOWN)
            compose.waitUntil(45_000) {
                compose.onAllNodesWithText("● Fusione").fetchSemanticsNodes().isNotEmpty() ||
                    compose.onAllNodesWithText("Solo originali", substring = true).fetchSemanticsNodes().isNotEmpty()
            }
            val fused = compose.onAllNodesWithText("● Fusione").fetchSemanticsNodes().isNotEmpty()
            assertEquals(if (fused) 6 else 5, (originals() - beforeFusion).size)
            compose.onNodeWithText("Fusione ×5").performClick()
            compose.onNodeWithText("Scatto ×1").assertExists()
            // No eye in the emulated scene. The original remains available after the window.
            capture(KeyEvent.KEYCODE_VOLUME_UP)
            compose.onNodeWithText("Nessuno scatto", substring = true).assertDoesNotExist()
            useGeneralShutter()
            val supportsRaw = lensChoices(lenses).single { it.preferred }.supportsRaw
            if (supportsRaw) compose.onNodeWithTag("digiscoping-format").performClick()
            val volumeShot = capture(KeyEvent.KEYCODE_VOLUME_DOWN)
            if (supportsRaw) {
                context.contentResolver.openInputStream(ContentUris.withAppendedId(collection, volumeShot))!!.use {
                    val order = it.read()
                    assertTrue(order == 'I'.code || order == 'M'.code)
                    assertEquals(order, it.read())
                }
            }
        } finally {
            for (id in originals() - before) context.contentResolver.delete(ContentUris.withAppendedId(collection, id), null, null)
        }
    }

    @Test fun tapReachesTheCameraAndOnlyVolumeCapturesTheSelectedDetail() {
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        if (DigiscopingLens.rear(context.getSystemService(CameraManager::class.java)).isEmpty()) return
        focusForHardwareKeys()
        compose.waitUntil(20_000) {
            compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        val view = compose.runOnIdle {
            compose.activity.findViewById<ViewGroup>(android.R.id.content).descendants.filterIsInstance<DigiscopingPreview>().single()
        }
        val before = originals()
        val device = UiDevice.getInstance(instrumentation)
        val center = compose.runOnIdle {
            IntArray(2).also { view.getLocationOnScreen(it); it[0] += view.width / 2; it[1] += view.height / 2 }
        }
        fun message(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
        fun locked() = compose.runOnIdle { view.contentDescription == "Soggetto agganciato" }
        try {
            useGeneralShutter()
            assertTrue(device.click(center[0], center[1]))
            // The managed device may show a flat colour bar. A static camera image exercises the full capture path.
            if (InstrumentationRegistry.getArguments().getString("staticCameraDetail") == "true") {
                compose.waitUntil(5000) {
                    if (message("Tocca dentro il cerchio illuminato.") || message("Soggetto perso. Tocca per riagganciare.")) {
                        val detail = compose.runOnIdle {
                            val texture = view.descendants.filterIsInstance<TextureView>().single()
                            val bitmap = requireNotNull(texture.getBitmap(144, 144))
                            try { (0 until 144 step 8).map { bitmap.getPixel(it, 72).toUInt().toString(16) } }
                            finally { bitmap.recycle() }
                        }
                        fail("The camera could not follow the static image at the tap. Centre scanline: $detail")
                    }
                    locked()
                }
                assertEquals(before, originals())
                instrumentation.sendKeyDownUpSync(KeyEvent.KEYCODE_VOLUME_UP)
                compose.waitUntil(15_000) { (originals() - before).size == 1 && message("Foto salvata in Immagini/Faunavia.") }
                assertTrue(device.click(center[0], center[1]))
                compose.waitUntil(3000) { message("Inquadratura libera.") }
            } else {
                compose.waitUntil(4000) {
                    compose.runOnIdle { view.contentDescription != "Tocca il soggetto per regolare fuoco e luce" } ||
                        message("Tocca dentro il cerchio illuminato.") || message("Soggetto perso. Tocca per riagganciare.")
                }
                assertEquals(before, originals())
            }
        } finally {
            for (id in originals() - before) context.contentResolver.delete(ContentUris.withAppendedId(collection, id), null, null)
        }
    }

    @Test fun previewAndStillRequestsUseTheSameOffCentreMeteringAndNoFlash() {
        // Keep the Activity at its permission screen so it does not compete for the device.
        compose.onNodeWithText("Consenti fotocamera").assertIsDisplayed()
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        check(context.checkSelfPermission(Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED)
        val manager = context.getSystemService(CameraManager::class.java)
        val lens = DigiscopingLens.rear(manager).firstOrNull() ?: return
        val opened = CompletableFuture<CameraDevice>()
        manager.openCamera(lens.deviceId, object : CameraDevice.StateCallback() {
            override fun onOpened(camera: CameraDevice) { if (!opened.complete(camera)) camera.close() }
            override fun onDisconnected(camera: CameraDevice) { onError(camera, -1) }
            override fun onError(camera: CameraDevice, error: Int) {
                camera.close()
                opened.completeExceptionally(IllegalStateException("Camera open failed: $error"))
            }
        }, DigiscopingCamera.worker)
        opened.get(10, TimeUnit.SECONDS).use { device ->
            val controls = ScopeRequests(lens, 1f, 4f / 3)
            controls.point = FramePoint(.25f, .75f)
            if (lens.compensation?.contains(-1) == true) controls.compensation = -1
            for (template in listOf(CameraDevice.TEMPLATE_PREVIEW, CameraDevice.TEMPLATE_STILL_CAPTURE)) {
                val builder = device.createCaptureRequest(template)
                controls.applyTo(builder)
                val request = builder.build()
                assertEquals(CaptureRequest.CONTROL_AE_MODE_ON, request.get(CaptureRequest.CONTROL_AE_MODE))
                assertEquals(CaptureRequest.CONTROL_AWB_MODE_AUTO, request.get(CaptureRequest.CONTROL_AWB_MODE))
                assertEquals(controls.compensation, request.get(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION))
                assertNotEquals(CaptureRequest.FLASH_MODE_SINGLE, request.get(CaptureRequest.FLASH_MODE))
                val bounds = requireNotNull(lens.controls.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE))
                fun checkRegion(key: CaptureRequest.Key<Array<android.hardware.camera2.params.MeteringRectangle>>) {
                    val box = requireNotNull(request.get(key)).single()
                    assertTrue(box.meteringWeight > 0)
                    assertTrue(box.rect.centerX() < bounds.width() / 2 && box.rect.centerY() > bounds.height() / 2)
                }
                if ((lens.controls.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AE) ?: 0) > 0) checkRegion(CaptureRequest.CONTROL_AE_REGIONS)
                if (controls.mode != null && (lens.controls.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AF) ?: 0) > 0) {
                    checkRegion(CaptureRequest.CONTROL_AF_REGIONS)
                }
            }
        }
    }

    @Test fun scopeModePersistsAndBrightnessCanBeResetWithoutChangingTheLens() {
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        val lenses = DigiscopingLens.rear(context.getSystemService(CameraManager::class.java))
        if (lenses.isEmpty()) return
        val initial = lensChoices(lenses).single { it.preferred }
        fun ready() = compose.waitUntil(20_000) {
            compose.onAllNodes(hasTestTag("digiscoping-optic") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        val menu = compose.onNodeWithTag("digiscoping-optic")
        ready()
        menu.assertTextContains("Binocolo").performClick()
        val eyes = compose.onNodeWithTag("digiscoping-eye")
        eyes.assertIsSelected().performClick()
        eyes.assertIsNotSelected()
        val identification = compose.onNodeWithTag("identification-options")
        identification.performScrollTo().performClick()
        val coverage = compose.onNodeWithTag("search-coverage")
        coverage.performScrollTo().assertTextContains("Fauna mondiale", substring = true).performClick()
        coverage.assertTextContains("Uccelli europei", substring = true).performClick()
        coverage.assertTextContains("Fauna mondiale", substring = true)
        compose.onNodeWithTag("search-listen").performScrollTo().assertIsNotSelected()
        compose.onNodeWithTag("search-habitat").performScrollTo().performClick()
            .assertTextContains("Ambiente · Bosco", substring = true)
        val species = compose.onNodeWithTag("search-birds")
        species.performScrollTo().assertIsSelected().performClick()
        compose.onNodeWithTag("search-listen").assertDoesNotExist()
        species.performScrollTo().assertIsNotSelected().performClick()
        val detail = compose.onNodeWithTag("search-detail")
        detail.performScrollTo().assertIsSelected().performClick()
        detail.assertIsNotSelected().performClick()
        identification.performScrollTo().performClick()
        compose.onNodeWithTag("digiscoping-movements").performScrollTo().assertIsSelected().performClick()
        compose.onNodeWithTag("digiscoping-animals").performScrollTo().assertIsSelected().performClick()
        compose.onNodeWithText("Cannocchiale").performScrollTo().performClick()
        ready()
        menu.assertTextContains("Cannocchiale")
        compose.activityRule.scenario.recreate()
        ready()
        menu.assertTextContains("Cannocchiale").performClick()
        compose.onNodeWithTag("digiscoping-movements").assertIsNotSelected()
        compose.onNodeWithTag("digiscoping-animals").assertIsNotSelected()
        eyes.assertIsNotSelected().performClick()
        eyes.assertIsSelected()
        val range = initial.lens.compensation
        if (range != null && range.upper > 0 && initial.lens.evStep > 0f) {
            compose.onNodeWithText("Più chiara").performScrollTo().performClick()
            compose.onNodeWithText("Luminosità · +", substring = true).assertIsDisplayed()
            compose.onNode(hasText("Auto") and hasAnyAncestor(isPopup())).performClick()
            compose.onNodeWithText("Luminosità · Luce auto").assertIsDisplayed()
        } else compose.onNodeWithText("Più chiara").assertDoesNotExist()
        compose.onNodeWithText("Binocolo").performScrollTo().performClick()
        ready()
        menu.assertTextContains("Binocolo")
        compose.onNodeWithTag("lens-${initial.key}").assertIsSelected()
    }

    @Test fun viewfinderKeepsScreenAwakeAndTakesOnePhotoBeforeVolumeKeyUpEvenWithoutAnEye() {
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        val scenario = compose.activityRule.scenario
        scenario.recreate()
        if (DigiscopingLens.rear(context.getSystemService(CameraManager::class.java)).isEmpty()) return
        compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
        val preview = compose.runOnIdle {
            compose.activity.findViewById<ViewGroup>(android.R.id.content).descendants.filterIsInstance<DigiscopingPreview>().single()
        }
        val before = originals()
        focusForHardwareKeys()
        assertTrue(preview.keepScreenOn)
        val down = KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_VOLUME_UP)
        try {
            instrumentation.sendKeySync(down)
            compose.waitUntil(15_000) { (originals() - before).size == 1 }
            // MediaStore may publish the first image while the writer callback is still in flight.
            // CAPTURING already has the idle description, but the control is still disabled.
            compose.waitUntil(12_000) {
                compose.onAllNodes(hasContentDescription("Scatta quando è ferma") and isEnabled())
                    .fetchSemanticsNodes().isNotEmpty()
            }
            // Even when the camera is ready again, holding the key cannot fire a second time.
            instrumentation.sendKeySync(KeyEvent.changeTimeRepeat(down, android.os.SystemClock.uptimeMillis(), 2))
            val up = KeyEvent.changeAction(down, KeyEvent.ACTION_UP)
            instrumentation.sendKeySync(KeyEvent.changeFlags(up, KeyEvent.FLAG_CANCELED))
            compose.onNodeWithContentDescription("Scatta quando è ferma").assertIsEnabled()
            assertEquals(1, (originals() - before).size)
        } finally {
            for (id in originals() - before) context.contentResolver.delete(ContentUris.withAppendedId(collection, id), null, null)
        }
        scenario.moveToState(Lifecycle.State.CREATED)
        instrumentation.runOnMainSync { assertFalse(preview.keepScreenOn) }
    }

    @Test fun lensStripSwitchesDirectlyAndViewfinderUsesTheWholeScreenInBothOrientations() {
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        val lenses = DigiscopingLens.rear(context.getSystemService(CameraManager::class.java))
        if (lenses.isEmpty()) return
        val choices = lensChoices(lenses)
        val initial = choices.single { it.preferred }
        assertEquals(1f, initial.zoom, 0f)
        assertEquals(preferredTele(lenses.map { it.optics }) ?: lenses.first().optics, initial.lens.optics)
        assertTrue(choices.filter { it.zoom == TELE_ZOOM }.all { !it.preferred && !it.supportsRaw && it.label.contains("zoom") })
        fun ready() = compose.waitUntil(20_000) {
            compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        ready()
        compose.onNodeWithTag("lens-${initial.key}").assertIsSelected()
        val chosen = choices.firstOrNull { it.key != initial.key } ?: initial
        compose.onNodeWithTag("lens-${chosen.key}").performScrollTo().performClick()
        ready()
        compose.onNodeWithTag("lens-${chosen.key}").assertIsSelected()
        if (!chosen.supportsRaw) compose.onNodeWithTag("digiscoping-format").assertIsNotEnabled()
        val preferences = context.getSharedPreferences("digiscoping", android.content.Context.MODE_PRIVATE)
        compose.waitUntil(5000) { preferences.getString("lens", null) == chosen.key }
        for ((orientation, name) in listOf(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT to "portrait",
            ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE to "landscape")) {
            compose.activityRule.scenario.onActivity { it.requestedOrientation = orientation }
            // Do not post a Compose frame barrier on the old root while it is being detached.
            compose.waitUntil(15_000) {
                var laidOut = false
                instrumentation.runOnMainSync {
                    val activity = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED)
                        .filterIsInstance<DigiscopingActivity>().singleOrNull()
                    val content = activity?.findViewById<ViewGroup>(android.R.id.content)
                    laidOut = content != null && content.isLaidOut && content.hasWindowFocus() &&
                        (content.width > content.height) == (name == "landscape")
                }
                laidOut
            }
            ready()
            val size = compose.onNodeWithTag("digiscoping-preview").fetchSemanticsNode().size
            assertEquals(name == "landscape", size.width > size.height)
            compose.onNodeWithTag("lens-${chosen.key}").assertIsSelected()
            val bounds = compose.onRoot().fetchSemanticsNode().boundsInRoot
            val preview = compose.onNodeWithTag("digiscoping-preview").fetchSemanticsNode().boundsInRoot
            assertEquals(bounds, preview)
            compose.runOnIdle {
                val content = compose.activity.findViewById<ViewGroup>(android.R.id.content)
                val texture = content.descendants.filterIsInstance<TextureView>().single()
                val aperture = texture.parent as View
                val container = aperture.parent as DigiscopingPreview
                assertTrue("The camera image must fill one axis", aperture.width == container.width || aperture.height == container.height)
                assertTrue("The camera image must preserve a visible field", minOf(aperture.width, aperture.height) > 100)
                assertEquals(aperture.width.toLong() * aperture.height, texture.width.toLong() * texture.height)
            }
            compose.onNodeWithTag("digiscoping-lenses").assertIsDisplayed()
            val directory = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir")?.let(::File) ?: context.cacheDir
            directory.mkdirs()
            val bitmap = compose.onRoot().captureToImage().asAndroidBitmap()
            try { File(directory, "digiscoping-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) } }
            finally { bitmap.recycle() }
        }
    }

    @Test fun writeFailureDiscardsTheUnpublishedOriginal() {
        val before = originals()
        assertThrows(IOException::class.java) {
            saveDigiscopingPhoto(context.contentResolver, null, false) {
                it.write(1)
                throw IOException("Synthetic interrupted write")
            }
        }
        assertEquals(before, originals())
    }
}

@RunWith(AndroidJUnit4::class)
class DigiscopingCaptureReceiptsTest {
    private fun saved(id: Long, score: Double?) = CameraEvent.Saved(ScopeSeries(listOf(
        ScopeFrame(ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, id), score, id)
    ), 1, subject = true))

    @Test fun consecutivePairsRemainSeparateWhenSavingOverlapsAndAFollowUpIsMissed() {
        val receipts = CaptureReceipts()
        val old = SecondShot(1, 0, frameCenter, .14f, 4)
        val pair = SecondShot(2, 0, frameCenter, .14f, 5)
        receipts.accepted(old, false)
        receipts.accepted(pair, false)
        assertEquals(saved(10, .9), receipts.finish(saved(10, .9)))
        receipts.accepted(pair, true)
        assertEquals(saved(20, .5), receipts.finish(saved(20, .5)))
        val series = (receipts.finish(saved(21, .8)) as CameraEvent.Saved).series
        assertEquals(listOf(20L, 21L), series.frames.map { it.capturedAt })
        assertEquals(1, series.recommended)
        assertFalse(receipts.pending)
        for (error in listOf(CameraEvent.SaveError, CameraEvent.Missed)) {
            receipts.accepted(old, false)
            receipts.accepted(old, true)
            assertEquals(saved(30, null), receipts.finish(saved(30, null)))
            assertNull(receipts.finish(error))
            assertFalse(receipts.pending)
        }
    }

    @Test fun bothDngFilesRemainSelectableAndFailedFirstDoesNotHideSecond() {
        val receipts = CaptureReceipts()
        val pair = SecondShot(1, 0, frameCenter, .14f, 4)
        receipts.accepted(pair, false)
        receipts.accepted(pair, true)
        receipts.finish(saved(10, null))
        val series = (receipts.finish(saved(11, null)) as CameraEvent.Saved).series
        assertFalse(series.ranked)
        assertEquals(listOf(10L, 11L), series.review.map { it.capturedAt })
        receipts.accepted(pair, false)
        receipts.accepted(pair, true)
        assertEquals(CameraEvent.SaveError, receipts.finish(CameraEvent.SaveError))
        assertEquals(saved(12, .9), receipts.finish(saved(12, .9)))
    }
}
