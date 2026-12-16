package it.faunavia.app

import android.content.res.AssetManager
import it.faunavia.domain.GeoPoint
import java.io.InputStream
import java.net.URI

/** Geographic limits of the pilot data, never a distribution or an exclusion zone. */
private enum class PilotArea {
    ALPS, LOMBARD, NONE;

    fun covers(point: GeoPoint?): Boolean {
        point ?: return false
        return when (this) {
            ALPS -> point.latitude in 45.4..46.6 && point.longitude in 6.8..11.8
            LOMBARD -> point.latitude in 45.55..45.95 && point.longitude in 9.05..10.20
            NONE -> false
        }
    }
}

internal data class WildlifeContext(
    val point: GeoPoint? = null,
    val month: Int = 0,
    val seasonalHistory: Set<String> = emptySet(),
    val table: WildlifeProfiles? = null,
    val habitat: FieldHabitat = FieldHabitat.ANY,
    val metres: Double? = null,
)

internal data class WildlifeHints(
    val habitat: Boolean = false, val nearby: Boolean = false, val localPeriod: Boolean = false,
    val season: Boolean = false, val elevation: Boolean = false,
) {
    // Limit the influence of correlated information (two dates already imply nearby records).
    val bonus get() = (if (habitat) .025f else 0f) + (if (nearby) .035f else 0f) +
        (if (localPeriod || season) .025f else 0f) + (if (elevation) .015f else 0f)

    fun labels() = buildList {
        if (habitat) add("ambiente")
        if (elevation) add("quota compatibile")
        if (season) add("periodo documentato")
        if (localPeriod) add("diario entro 10 km in questo periodo")
        else if (nearby) add("diario entro 10 km")
    }
}

internal class WildlifeProfiles(input: InputStream) {
    constructor(assets: AssetManager) : this(assets.open("field-wildlife.tsv"))

    private data class Profile(
        val taxon: String, val habitats: Set<FieldHabitat>, val area: PilotArea,
        val months: Set<Int>, val heights: IntRange?,
    )

    private val profiles = input.bufferedReader().useLines { lines ->
        val result = mutableMapOf<String, Profile>()
        for (line in lines) {
            if (line.startsWith('#')) continue
            val row = line.split('\t')
            require(row.size == 7)
            val source = URI.create(row[6])
            require(source.scheme == "https" && !source.host.isNullOrEmpty())
            val key = speciesKey(row[0])
            require(' ' in key && key == row[0].lowercase() && key !in result)
            require(row[1] in setOf("Mammalia", "Reptilia", "Amphibia", "Insecta"))
            val habitats = row[2].split(',').map(FieldHabitat::valueOf).toSet()
            require(FieldHabitat.ANY !in habitats)
            val area = if (row[3] == "-") PilotArea.NONE else PilotArea.valueOf(row[3])
            val months = if (row[4] == "-") emptySet() else row[4].split(',').map(String::toInt).toSet()
            require(months.all { it in 1..12 })
            val heights = row[5].takeUnless { it == "-" }?.let {
                val parts = it.split('-')
                require(parts.size == 2)
                (parts[0].toInt()..parts[1].toInt()).also { range -> require(!range.isEmpty()) }
            }
            require(area != PilotArea.NONE || (months.isEmpty() && heights == null))
            result[key] = Profile(row[1], habitats, area, months, heights)
        }
        require(result.isNotEmpty())
        result
    }

    fun profileHints(key: String, taxon: String, site: WildlifeContext): WildlifeHints {
        val profile = profiles[key]?.takeIf { it.taxon == taxon } ?: return WildlifeHints()
        val regional = profile.area.covers(site.point)
        val range = profile.heights
        val metres = site.metres
        return WildlifeHints(
            habitat = site.habitat in profile.habitats,
            season = regional && site.month in profile.months,
            // The GPS fix may be ellipsoidal. Avoid claiming a fit near either boundary.
            elevation = regional && range != null && metres != null &&
                metres >= range.first + 100 && metres <= range.last - 100,
        )
    }
}

internal fun FieldContext.wildlifeHints(guess: VisualGuess): WildlifeHints {
    if (guess.taxon == "Aves") return WildlifeHints()
    val key = speciesKey(guess.scientific)
    val profile = wildlife.table?.profileHints(key, guess.taxon, wildlife) ?: WildlifeHints()
    return profile.copy(nearby = key in history, localPeriod = key in history && key in wildlife.seasonalHistory)
}

// Only this reviewed set can be presented as a family. No biological size from box pixels.
private val cervids = setOf("capreolus capreolus", "cervus elaphus", "dama dama")

internal fun cervidPair(region: AnimalHint, first: VisualGuess, other: VisualGuess?): Boolean {
    if (other == null || region.bird || region.source != RegionSource.DETECTOR) return false
    val a = speciesKey(first.scientific)
    val b = speciesKey(other.scientific)
    return first.taxon == "Mammalia" && other.taxon == first.taxon && a != b && a in cervids && b in cervids &&
        first.score in .35f..1f && other.score in .28f..first.score && first.score - other.score < .15f &&
        first.score + other.score in .75f..1.001f
}
