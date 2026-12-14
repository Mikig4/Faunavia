package it.faunavia.app

import android.Manifest
import android.content.Intent
import android.os.SystemClock
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import it.faunavia.domain.GeoPoint
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FieldSpeciesDeviceTest {
    @get:Rule val compose = createAndroidComposeRule<AnalysisTestActivity>()
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val guess = CallGuess("Alcedo atthis", "Martin pescatore", .9f)
    private val bird = AnimalHint(frameCenter, .2f, .3f, true)

    @Test fun bundledRangeModelKeepsLabelOrderAndVariesBySeason() {
        val milan = GeoPoint(45.464, 9.19)
        val december = fieldRange(context.assets, milan, 46)
        val may = fieldRange(context.assets, milan, 21)
        assertTrue(december.getValue("erithacus rubecula") > .30f)
        assertTrue(december.getValue("hirundo rustica") < .05f)
        assertTrue(may.getValue("hirundo rustica") > .30f)
        assertTrue(may.getValue("apus apus") > december.getValue("apus apus"))
        assertTrue(FieldHabitats(context.assets).supports(FieldHabitat.WATER, "Alcedo atthis"))
    }

    @Test fun handoffContainsRecentNamesButNoAudioAndExpires() {
        val recent = timedCalls(listOf(CallHint(guess, true, 2)), 5000)
        val intent = Intent().apply { putRecentCalls(recent, 5500) }
        assertEquals(recent, intent.recentCalls(6000))
        assertTrue(intent.recentCalls(23000).isEmpty())
        assertTrue(intent.recentCalls(1000).isEmpty())
        assertEquals(5, intent.extras!!.size())
    }

    @Test fun viewfinderMicrophoneRequiresOptInAndStopsWithoutAnActivePreview() {
        InstrumentationRegistry.getInstrumentation().uiAutomation.grantRuntimePermission(
            context.packageName, Manifest.permission.RECORD_AUDIO)
        val active = mutableStateOf(true)
        lateinit var settings: IdentificationSettings
        compose.activityRule.scenario.onActivity { activity -> activity.showTestContent {
            settings = rememberIdentification(emptyList())
            FieldListening(settings, active.value)
            FaunaviaTheme { SpeciesIndicator(null, settings, remember { ObserverPosition() }, active.value) }
        } }
        compose.onNodeWithTag("possible-bird").assertDoesNotExist()
        compose.runOnIdle { settings.requestAudio() }
        compose.waitUntil(8_000) { settings.listening }
        compose.onNodeWithTag("possible-bird").assertTextContains("MIC", substring = true)
        compose.runOnIdle { active.value = false }
        compose.waitUntil(8_000) { !settings.listening }
        compose.runOnIdle {
            assertNull(settings.warning)
            settings.stopListening()
            active.value = true
        }
        compose.onNodeWithTag("possible-bird").assertDoesNotExist()
    }

    @Test fun mammalNameShowsAnimalGroupAndNeverClaimsTheSimultaneousBirdCall() {
        val settings = IdentificationSettings(context, listOf(RecentCall(guess, true, SystemClock.elapsedRealtime())))
        val visual = VisualGuess("Procyon lotor", "Procione", .82f, "Mammalia")
        val view = SpeciesView(VisualReading(SystemClock.uptimeMillis(), bird.copy(bird = false), listOf(visual)))
        compose.activityRule.scenario.onActivity { activity -> activity.showTestContent {
            FaunaviaTheme { SpeciesIndicator(view, settings, remember { ObserverPosition() }, true) }
        } }
        compose.onNodeWithTag("possible-bird").assertTextContains("Possibile Procione", substring = true).performClick()
        compose.onNodeWithText("Mammifero · Procyon lotor", substring = true).assertExists()
        compose.onNodeWithText("anche dal canto", substring = true).assertDoesNotExist()
    }

    @Test fun lowConfidenceImageWithMatchingCallShowsOnlyATentativeSuggestion() {
        val settings = IdentificationSettings(context, listOf(RecentCall(guess, true, SystemClock.elapsedRealtime())))
        val visual = VisualGuess(guess.scientific, guess.name, .27f)
        val view = SpeciesView(VisualReading(SystemClock.uptimeMillis(), bird, listOf(visual)))
        compose.activityRule.scenario.onActivity { activity -> activity.showTestContent {
            FaunaviaTheme { SpeciesIndicator(view, settings, remember { ObserverPosition() }, true) }
        } }
        compose.onNodeWithTag("possible-bird").assertTextContains("Possibile Martin pescatore", substring = true).performClick()
        compose.onNodeWithText("richiamo recente", substring = true).assertExists()
        compose.onNodeWithText("altro individuo", substring = true).assertExists()
        compose.runOnIdle { settings.stopListening() }
        compose.onNodeWithTag("possible-bird").assertDoesNotExist()
    }
}
