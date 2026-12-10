package it.faunavia.app

import android.Manifest
import android.content.ContentUris
import android.content.pm.ActivityInfo
import android.graphics.Bitmap
import android.hardware.camera2.CameraManager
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
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import java.io.IOException
import java.io.File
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
            focusForHardwareKeys()
            capture(KeyEvent.KEYCODE_VOLUME_UP)
            val supportsRaw = lenses.first().raw != null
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
            assertTrue(device.click(center[0], center[1]))
            // The managed device may show a flat colour bar. A static camera image exercises the full capture path.
            if (InstrumentationRegistry.getArguments().getString("staticCameraDetail") == "true") {
                compose.waitUntil(5000) {
                    if (message("Tocca un dettaglio visibile del soggetto.") || message("Soggetto perso. Tocca per riagganciare.")) {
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
                    compose.runOnIdle { view.contentDescription != "Tocca un soggetto per tenerlo stabile" } ||
                        message("Tocca un dettaglio visibile del soggetto.") || message("Soggetto perso. Tocca per riagganciare.")
                }
                assertEquals(before, originals())
            }
        } finally {
            for (id in originals() - before) context.contentResolver.delete(ContentUris.withAppendedId(collection, id), null, null)
        }
    }

    @Test fun viewfinderKeepsScreenAwakeOnlyWhileOpenAndIgnoresHeldOrCancelledVolumePresses() {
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
        instrumentation.sendKeySync(down)
        instrumentation.sendKeySync(KeyEvent.changeTimeRepeat(down, android.os.SystemClock.uptimeMillis(), 2))
        compose.onNodeWithContentDescription("Scatta quando è ferma").assertIsEnabled()
        val up = KeyEvent.changeAction(down, KeyEvent.ACTION_UP)
        instrumentation.sendKeySync(KeyEvent.changeFlags(up, KeyEvent.FLAG_CANCELED))
        compose.onNodeWithContentDescription("Scatta quando è ferma").assertIsEnabled()
        assertEquals(before, originals())
        scenario.moveToState(Lifecycle.State.CREATED)
        instrumentation.runOnMainSync { assertFalse(preview.keepScreenOn) }
    }

    @Test fun lensStripSwitchesDirectlyAndViewfinderUsesTheWholeScreenInBothOrientations() {
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.CAMERA)
        compose.activityRule.scenario.recreate()
        val lenses = DigiscopingLens.rear(context.getSystemService(CameraManager::class.java))
        if (lenses.isEmpty()) return
        val choices = lensChoices(lenses)
        val primary = choices.first { it.lens === lenses.first() && it.zoom == 1f }
        fun ready() = compose.waitUntil(20_000) {
            compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        ready()
        compose.onNodeWithTag("lens-${primary.key}").assertIsSelected()
        val other = choices.firstOrNull { it.key != primary.key }
        if (other != null) {
            compose.onNodeWithTag("lens-${other.key}").performScrollTo().performClick()
            ready()
            compose.onNodeWithTag("lens-${other.key}").assertIsSelected()
            if (!other.supportsRaw) compose.onNodeWithTag("digiscoping-format").assertIsNotEnabled()
        }
        for ((orientation, name) in listOf(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT to "portrait",
            ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE to "landscape")) {
            compose.activityRule.scenario.onActivity { it.requestedOrientation = orientation }
            compose.waitUntil(15_000) {
                val root = compose.onAllNodes(hasTestTag("digiscoping-preview")).fetchSemanticsNodes().firstOrNull()
                root != null && (root.size.width > root.size.height) == (name == "landscape")
            }
            ready()
            compose.onNodeWithTag("lens-${(other ?: primary).key}").assertIsSelected()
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
