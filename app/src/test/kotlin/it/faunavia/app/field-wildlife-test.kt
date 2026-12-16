package it.faunavia.app

import it.faunavia.domain.GeoPoint
import it.faunavia.local.FieldRecord
import java.time.LocalDate
import java.time.ZoneOffset
import org.junit.Assert.*
import org.junit.Test

class FieldWildlifeTest {
    private val point = GeoPoint(45.75, 9.40)
    private val box = AnimalHint(frameCenter, .27f, .32f, false)
    private val roe = VisualGuess("Capreolus capreolus", "Capriolo", .41f, "Mammalia")
    private val fallow = VisualGuess("Dama dama", "Daino", .39f, "Mammalia")
    private val profiles = WildlifeProfiles(listOf(
        "Capreolus capreolus\tMammalia\tWOODS",
        "Dama dama\tMammalia\tWOODS,OPEN",
        "Salamandra salamandra\tAmphibia\tWOODS",
        "Lacerta bilineata\tReptilia\tSHRUB",
        "Lucanus cervus\tInsecta\tWOODS",
    ).joinToString("\n") { "$it\tLOMBARD\t5,6\t250-1000\thttps://example.org/fixture" }.byteInputStream())
    private val woods = WildlifeContext(point, 5, table = profiles, habitat = FieldHabitat.WOODS, metres = 590.0)

    @Test fun allFourClassesRespectVisualConfirmationAndExplicitEnvironment() {
        for ((visual, habitat) in listOf(
            roe.copy(score = .73f) to FieldHabitat.WOODS,
            VisualGuess("Lacerta bilineata", "Ramarro", .74f, "Reptilia") to FieldHabitat.SHRUB,
            VisualGuess("Salamandra salamandra", "Salamandra", .74f, "Amphibia") to FieldHabitat.WOODS,
            VisualGuess("Lucanus cervus", "Cervo volante", .74f, "Insecta") to FieldHabitat.WOODS,
        )) {
            val site = FieldContext(wildlife = woods.copy(habitat = habitat))
            val current = VisualReading(3000, box.copy(source = RegionSource.CENTRE), listOf(visual))
            val prior = current.copy(at = 1500)
            assertTrue(identifySpecies(SpeciesView(current), emptyList(), site, 3000).isEmpty())
            val view = SpeciesView(current, prior)
            val result = identifySpecies(view, emptyList(), site, 3000).single()
            assertTrue(result.repeated && result.seasonal && result.habitat)
            assertTrue(result.evidence().contains("quota compatibile"))
            assertTrue(result.rank > identifySpecies(view, emptyList(), FieldContext(), 3000).single().rank)
            val weak = current.copy(guesses = listOf(visual.copy(score = .11f)))
            assertTrue(identifySpecies(SpeciesView(weak, prior), emptyList(), site, 3000).isEmpty())
        }
    }

    @Test fun missingOrUnmatchedDataDoNotInferPresenceOrPenalizeAnAnimal() {
        fun clues(site: WildlifeContext, guess: VisualGuess = roe) = FieldContext(wildlife = site).wildlifeHints(guess)
        assertEquals(WildlifeHints(habitat = true), clues(woods.copy(point = null)))
        assertEquals(WildlifeHints(habitat = true), clues(woods.copy(point = GeoPoint(-45.75, 9.40))))
        assertEquals(WildlifeHints(), clues(woods.copy(month = 11, metres = 1200.0, habitat = FieldHabitat.ANY)))
        assertFalse(clues(woods.copy(metres = Double.NaN)).elevation)
        assertEquals(WildlifeHints(), clues(woods, roe.copy(taxon = "Insecta")))
        assertEquals(WildlifeHints(), clues(woods, roe.copy(scientific = "Capreolus pygargus")))
        assertTrue(identifySpecies(SpeciesView(VisualReading(500, box, emptyList())), emptyList(),
            FieldContext(wildlife = woods), 500).isEmpty())
        for (invalid in listOf("", "bad", "one two\tMammalia\tWOODS\t-\t13\t-\thttps://example.org")) {
            assertThrows(IllegalArgumentException::class.java) { WildlifeProfiles(invalid.byteInputStream()) }
        }
    }

    @Test fun seasonUsesDistinctPriorDatesInTheirLocalZonesAcrossNewYearAndDateLine() {
        val today = LocalDate.of(2026, 1, 21)
        val here = GeoPoint(45.0, 179.99)
        val key = speciesKey(roe.scientific)
        fun record(date: String) = FieldRecord(roe.scientific, 45.0, -179.99,
            LocalDate.parse(date).atTime(23, 30).toEpochSecond(ZoneOffset.UTC), "Europe/Rome")
        val early = record("2024-11-30")
        val winter = record("2025-01-03")
        val excluded = listOf(early, early, record("2025-07-08"), record("2026-01-22"),
            winter.copy(longitude = 178.0), winter.copy(zoneId = "bad"))
        assertTrue(fieldHistoryContext(here, today, excluded).wildlife.seasonalHistory.isEmpty())
        val context = fieldHistoryContext(here, today, excluded + winter)
        assertEquals(setOf(key), context.wildlife.seasonalHistory)
        assertTrue(context.wildlifeHints(roe).localPeriod)
    }

    @Test fun familyRequiresTwoCloseStrongVisualCandidatesAndAllowsContextToOrderThem() {
        val site = FieldContext(wildlife = woods.copy(habitat = FieldHabitat.OPEN))
        val view = SpeciesView(VisualReading(1000, box, listOf(roe, fallow)))
        val options = identifySpecies(view, emptyList(), site, 1000)
        assertTrue(options.all { it.familyOnly })
        assertEquals(listOf(fallow, roe), options.map { it.guess })
        assertFalse(cervidPair(box, roe.copy(score = .35f), fallow.copy(score = .32f)))
        assertFalse(cervidPair(box, roe, fallow.copy(scientific = "Vulpes vulpes")))
        assertFalse(cervidPair(box.copy(source = RegionSource.CENTRE), roe, fallow))
        assertFalse(cervidPair(box, roe, roe))
        val tracks = MediaTracks()
        val frame = MediaReading(500, box, roe, .02f, 20f, IntArray(16), fallow)
        tracks.addFrame(listOf(frame))
        val photo = tracks.results(true, site).single()
        assertEquals("Cervidae", photo.scientific)
        assertEquals("Daino o Capriolo", photo.contextLabels.first())
        assertTrue(tracks.results(false, site).isEmpty())
        tracks.addFrame(listOf(frame.copy(at = 1200)))
        val clip = tracks.results(false, site).single()
        assertEquals(2, clip.frames)
        val call = MediaSighting(roe.name, roe.scientific, 0, 3000, 0, heard = true)
        assertEquals(2, joinMediaSignals(listOf(clip), listOf(call)).size)
    }

    @Test fun onlyMatchingHistoryAndHabitatTogetherCanHelpABorderlineMammal() {
        val keys = setOf(speciesKey(roe.scientific))
        val site = FieldContext(history = keys, wildlife = woods.copy(seasonalHistory = keys))
        val guess = roe.copy(score = .52f)
        val tracks = MediaTracks()
        tracks.addFrame(listOf(MediaReading(0, box, guess, .25f, 12f, IntArray(16))))
        val view = SpeciesView(VisualReading(1200, box, listOf(guess)))
        for (insufficient in listOf(site.copy(history = emptySet()), site.copy(wildlife = woods),
            site.copy(wildlife = site.wildlife.copy(habitat = FieldHabitat.ANY)))) {
            assertTrue(tracks.results(true, insufficient).isEmpty())
            assertTrue(identifySpecies(view, emptyList(), insufficient, 1200).isEmpty())
        }
        assertEquals(guess, identifySpecies(view, emptyList(), site, 1200).single().guess)
        assertEquals(roe.scientific, tracks.results(true, site).single().scientific)
        assertTrue(tracks.results(false, site).isEmpty())
    }
}
