package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class FieldHabitatTest {
    private val table = FieldHabitats(
        "# Data credit\r\nalcedo atthis\t10\r\nturdus merula\t33\r\ntachymarptis melba\t76\r\n".byteInputStream()
    )

    @Test fun exactSpeciesMayMatchMultipleHabitatsAndUnknownRemainsNeutral() {
        assertTrue(table.supports(FieldHabitat.WOODS, "  Turdus   Merula "))
        assertTrue(table.supports(FieldHabitat.SHRUB, "Turdus merula"))
        assertTrue(table.supports(FieldHabitat.WATER, "Alcedo atthis"))
        assertTrue(table.supports(FieldHabitat.URBAN, "Alcedo atthis"))
        assertFalse(table.supports(FieldHabitat.COAST, "Alcedo atthis"))
        assertFalse(table.supports(FieldHabitat.ANY, "Alcedo atthis"))
        for (habitat in FieldHabitat.entries) {
            assertFalse(table.supports(habitat, "Turdus"))
            assertFalse(table.supports(habitat, "Turdus philomelos"))
            assertFalse(table.supports(habitat, "Merlo"))
        }
    }

    @Test fun onlyAnExplicitGenusChangeCanBridgeTaxonomies() {
        assertTrue(table.supports(FieldHabitat.ROCK, "Apus melba"))
        assertFalse(table.supports(FieldHabitat.ROCK, "Pytilia melba"))
    }

    @Test fun brokenOrAmbiguousTablesAreNotUsedAsEvidence() {
        for (invalid in listOf("", "# test", "bad", "bird\t-1", "bird\t0", "bird\t128", "bird\t1\nbird\t2")) {
            assertThrows(IllegalArgumentException::class.java) { FieldHabitats(invalid.byteInputStream()) }
        }
    }
}
