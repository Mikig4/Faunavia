package it.faunavia.app

import android.Manifest
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import it.faunavia.local.EncounterKind
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FieldListenUiTest {
    @get:Rule val compose = createAndroidComposeRule<AnalysisTestActivity>()

    @Test fun onePressInListeningModeSavesAPlayableCallInTheSelectedTrip() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val app = instrumentation.targetContext.applicationContext as FaunaviaApplication
        val trip = f8bTrip("listen-ui")
        runBlocking { app.repositories.trips.save(trip) }
        instrumentation.uiAutomation.grantRuntimePermission(app.packageName, Manifest.permission.RECORD_AUDIO)
        compose.activityRule.scenario.onActivity { activity -> activity.showTestContent {
            FaunaviaTheme { ListenButton(FieldDestination(trip.id, null, null)) }
        } }
        compose.onNodeWithTag("field-listen").performClick()
        compose.waitUntil(10_000) { compose.onAllNodesWithText("In ascolto", substring = true).fetchSemanticsNodes().isNotEmpty() }
        compose.waitUntil(10_000) {
            compose.onAllNodes(hasText("Salva nel viaggio") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithTag("call-monitor").assertExists()
        compose.onNodeWithText("Powered by BirdNET", substring = true).assertExists()
        compose.onNodeWithTag("call-vibration").assertIsOff().performClick().assertIsOn()
        compose.onNodeWithText("Salva nel viaggio").performClick()
        compose.waitUntil(10_000) { compose.onAllNodesWithText("Richiamo salvato").fetchSemanticsNodes().isNotEmpty() }
        val entry = runBlocking {
            val draft = app.repositories.unidentified.list().single { it.input.tripId == trip.id }
            app.repositories.encounters(draft.input.id).single()
        }
        assertEquals(EncounterKind.HEARD.name, entry.kind)
        assertNull(entry.latitude)
        val file = audioFile(app.noBackupFilesDir, requireNotNull(entry.audioPath))
        CallBuffer.validate(file)
        val player = android.media.MediaPlayer()
        try {
            player.setDataSource(file.absolutePath); player.prepare()
            assertTrue(player.duration in 240..8100)
            player.start()
        } finally { player.release() }
    }
}
