package it.faunavia.app

import android.content.res.AssetManager
import java.io.InputStream

/** Flags in field-habitats.tsv are explicit and independent of menu order. */
internal enum class FieldHabitat(val label: String, val flag: Int) {
    ANY("Non indicato", 0),
    WOODS("Bosco", 1),
    WATER("Acque interne", 2),
    OPEN("Prati e pianure", 4),
    URBAN("Antropizzato", 8),
    COAST("Costa e mare", 16),
    SHRUB("Arbusti", 32),
    ROCK("Rocce", 64),
}

/** Global affinities from BIRDBASE. A missing match is always neutral. Load once off the UI thread. */
internal class FieldHabitats(input: InputStream) {
    constructor(assets: AssetManager) : this(assets.open("field-habitats.tsv"))

    private val affinities = input.bufferedReader().useLines { lines ->
        val known = HashMap<String, Int>(16_384)
        val allowed = FieldHabitat.entries.fold(0) { bits, habitat -> bits or habitat.flag }
        for (line in lines) {
            if (line.startsWith('#')) continue
            val split = line.indexOf('\t')
            require(split > 0)
            val name = line.substring(0, split)
            val flags = line.substring(split + 1).toInt()
            require(flags > 0 && flags and allowed == flags)
            require(known.put(name, flags) == null)
        }
        require(known.isNotEmpty())
        known
    }

    fun supports(habitat: FieldHabitat, scientific: String): Boolean {
        if (habitat == FieldHabitat.ANY) return false
        // Same genus changes used by scripts/export-visual-species.py. No lookalike or split guesses.
        val name = when (val key = speciesKey(scientific)) {
            "apus melba" -> "tachymarptis melba"
            "charadrius morinellus" -> "eudromias morinellus"
            "streptopelia senegalensis" -> "spilopelia senegalensis"
            else -> key
        }
        val flags = affinities[name] ?: return false
        return flags and habitat.flag != 0
    }
}
