package it.faunavia.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FieldHabitatDeviceTest {
    @Test fun packagedHabitatTableSupportsVisualNamesWithoutTurningMissingDataIntoEvidence() {
        val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
        val table = FieldHabitats(assets)
        assertTrue(table.supports(FieldHabitat.WOODS, "Erithacus rubecula"))
        assertTrue(table.supports(FieldHabitat.SHRUB, "Turdus merula"))
        assertTrue(table.supports(FieldHabitat.WATER, "Alcedo atthis"))
        assertTrue(table.supports(FieldHabitat.OPEN, "Alauda arvensis"))
        assertTrue(table.supports(FieldHabitat.URBAN, "Passer italiae"))
        assertTrue(table.supports(FieldHabitat.COAST, "Alca torda"))
        assertTrue(table.supports(FieldHabitat.ROCK, "Apus melba"))
        assertFalse(table.supports(FieldHabitat.WOODS, "Alcedo atthis"))
        assertFalse(table.supports(FieldHabitat.ANY, "Alcedo atthis"))
        val names = assets.open("visual-species.txt").bufferedReader().useLines { rows ->
            rows.map { it.substringBefore('\t') }.filter { ' ' in it }.toSet()
        }
        val covered = names.count { name -> FieldHabitat.entries.any { table.supports(it, name) } }
        assertTrue("Habitat coverage $covered / ${names.size}", covered >= 700 && covered * 100 >= 98 * names.size)
    }
}
