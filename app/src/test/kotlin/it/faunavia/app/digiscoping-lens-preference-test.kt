package it.faunavia.app

import kotlin.math.tan
import org.junit.Assert.*
import org.junit.Test

class DigiscopingLensPreferenceTest {
    private val main = RearLens("main", 24.0)
    private val tele = RearLens("periscope", 84.0)

    @Test fun recognizesTheRealmeFieldsEvenWhenTheRatioDoesNotRoundToTheMarketingValue() {
        fun equivalent(field: Double) = 43.27 / (2 * tan(Math.toRadians(field / 2)))
        val wide = RearLens("a", equivalent(84.0))
        val narrow = RearLens("b", equivalent(30.0))
        assertEquals(3.36, requireNotNull(narrow.ratioTo(wide)), .01)
        assertEquals(narrow, preferredTele(listOf(narrow, RearLens("ultra", 13.0), wide)))
    }

    @Test fun closestNativeTeleWinsOverOtherFocalLengthsAndAnAutomaticCamera() {
        val cameras = listOf(RearLens("logical", 84.0, logical = true), RearLens("other", 80.0),
            tele, RearLens("long", 120.0), main, RearLens("short", 48.0))
        assertEquals(tele, preferredTele(cameras))
        assertEquals(tele, preferredTele(cameras.reversed()))
        assertEquals(3.5, requireNotNull(tele.ratioTo(main)), 0.0)
    }

    @Test fun aLogicalMainIsStillTheReferenceIfOnlyTheTeleIsSeparatelyExposed() {
        val automatic = RearLens("auto", 24.0, logical = true)
        val cameras = listOf(tele, automatic, RearLens("ultra", 14.0))
        assertEquals(automatic, cameras.minWith(RearLens.mainFirst))
        assertEquals(tele, preferredTele(cameras))
        assertEquals(main, (cameras + main).minWith(RearLens.mainFirst))
    }

    @Test fun otherTelesMissingMetadataAndLogicalZoomNeverMasqueradeAsThePreferredLens() {
        assertNull(preferredTele(emptyList()))
        assertNull(preferredTele(listOf(main, RearLens("auto", 84.0, logical = true), RearLens("unknown", null),
            RearLens("3x", 72.0), RearLens("4x", 96.0))))
        assertNull(preferredTele(listOf(RearLens("ultra", 14.0), RearLens("other", 49.0))))
        assertNull(preferredTele(listOf(RearLens("unknown", null), tele)))
    }
}
