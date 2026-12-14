package it.faunavia.app

import android.graphics.BitmapFactory
import android.os.SystemClock
import android.util.Log
import androidx.core.graphics.scale
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class WorldSpeciesDeviceTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val assets = instrumentation.targetContext.assets

    @Test fun labelOrderIncludesAsiaAfricaOceaniaAndTheAmericasWithoutPlants() {
        val labels = worldLabels(assets)
        assertEquals(10_000, labels.size)
        val animals = labels.filterNotNull()
        assertEquals(5388, animals.map { it.scientific }.toSet().size)
        assertEquals(246, animals.count { it.taxon == "Mammalia" })
        assertEquals(1486, animals.count { it.taxon == "Aves" })
        val names = animals.associateBy { it.scientific }
        assertEquals("Macaco rhesus", names["Macaca mulatta"]?.name)
        assertEquals("Leone", names["Panthera leo"]?.name)
        assertEquals("Koala", names["Phascolarctos cinereus"]?.name)
        assertEquals("Aves", names["Haliaeetus leucocephalus"]?.taxon)
        assertEquals("Amphibia", names["Salamandra salamandra"]?.taxon)
        assertEquals("Reptilia", names["Alligator mississippiensis"]?.taxon)
    }

    private fun crop(file: String, at: Long): AnimalCrop {
        val raw = instrumentation.context.assets.open("world/$file.jpg").use {
            requireNotNull(BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 4 }))
        }
        val w = 320
        val h = w * raw.height / raw.width
        val image = raw.scale(w, h)
        val pixels = IntArray(w * h)
        image.getPixels(pixels, 0, w, 0, 0, w, h)
        image.recycle()
        raw.recycle()
        return requireNotNull(inspectionCrop(pixels, w, h, 0, at, null))
    }

    @Test fun packagedModelClassifiesRaccoonMacaqueAndMonarchWithNoBirdOrGpsGate() {
        val start = SystemClock.elapsedRealtime()
        WorldSpecies(assets).use { classifier ->
            Log.i("WorldSpeciesTest", "initMs=${SystemClock.elapsedRealtime() - start}")
            val examples = listOf("raccoon" to "Procyon lotor", "monarch" to "Danaus plexippus", "rhesus" to "Macaca mulatta")
            for ((file, expected) in examples) {
                val area = crop(file, 1000)
                val before = SystemClock.elapsedRealtime()
                val visual = classifier.classify(area)
                Log.i("WorldSpeciesTest", "$file ms=${SystemClock.elapsedRealtime() - before} top=${visual.firstOrNull()}")
                assertEquals(expected, visual.first().scientific)
                assertTrue(visual.first().score >= .50f)
                val first = VisualReading(area.at, area.hint, visual)
                assertTrue(identifySpecies(SpeciesView(first), emptyList(), FieldContext(), 1200).isEmpty())

                val n = area.width
                val rotated = IntArray(n * n)
                for (y in 0 until n) for (x in 0 until n) rotated[x * n + n - 1 - y] = area.argb[y * n + x]
                val second = AnimalCrop(rotated, n, n, 90, 3000, area.hint)
                val next = VisualReading(second.at, second.hint, classifier.classify(second))
                val suggestion = identifySpecies(SpeciesView(next, first), emptyList(), FieldContext(), 3200).single()
                assertEquals(expected, suggestion.guess.scientific)
                assertTrue(suggestion.repeated)
                assertFalse(suggestion.seasonal || suggestion.habitat || suggestion.heard)
            }
        }
    }
}
