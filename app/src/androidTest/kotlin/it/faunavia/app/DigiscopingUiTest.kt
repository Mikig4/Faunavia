package it.faunavia.app

import android.Manifest
import android.content.ContentUris
import android.content.pm.ActivityInfo
import android.graphics.Bitmap
import android.hardware.camera2.CameraManager
import android.provider.MediaStore
import android.view.TextureView
import android.view.View
import android.view.ViewGroup
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.core.view.descendants
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.IOException
import java.io.File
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
            fun capture() {
                compose.waitUntil(20_000) { compose.onAllNodes(hasTestTag("digiscoping-shutter") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
                compose.onNodeWithTag("digiscoping-shutter").performClick()
                compose.waitUntil(20_000) {
                    compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty() ||
                        compose.onAllNodesWithText("Foto salvata in Immagini/Faunavia.").fetchSemanticsNodes().isNotEmpty()
                }
                if (compose.onAllNodesWithText("Scatta subito").fetchSemanticsNodes().isNotEmpty()) {
                    compose.onNodeWithText("Scatta subito").performClick()
                }
                compose.waitUntil(15_000) { compose.onAllNodesWithText("Foto salvata in Immagini/Faunavia.").fetchSemanticsNodes().isNotEmpty() }
            }
            capture()
            val jpeg = (originals() - before).single()
            context.contentResolver.openInputStream(ContentUris.withAppendedId(collection, jpeg))!!.use {
                assertEquals(0xff, it.read()); assertEquals(0xd8, it.read())
            }
            if (lenses.first().raw != null) {
                compose.onNodeWithTag("digiscoping-format").performClick()
                capture()
                val raw = (originals() - before - jpeg).single()
                context.contentResolver.openInputStream(ContentUris.withAppendedId(collection, raw))!!.use {
                    val order = it.read()
                    assertTrue(order == 'I'.code || order == 'M'.code)
                    assertEquals(order, it.read())
                }
            }
        } finally {
            for (id in originals() - before) context.contentResolver.delete(ContentUris.withAppendedId(collection, id), null, null)
        }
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
