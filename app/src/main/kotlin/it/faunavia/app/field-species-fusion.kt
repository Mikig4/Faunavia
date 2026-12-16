package it.faunavia.app

import java.util.Locale
import kotlin.math.abs
import kotlin.math.min

/** Compare only reviewed genus changes and exact binomials. Keep provider records intact. */
internal fun speciesKey(name: String): String {
    val key = name.trim().lowercase(Locale.ROOT).split(' ').filter(String::isNotEmpty).take(2).joinToString(" ")
    return fieldAliases[key]?.first?.lowercase(Locale.ROOT) ?: key
}

// ITIS 1257347, 1257331, 1257343. The other changes follow scripts/export-visual-species.py.
private val fieldAliases = mapOf(
    "sylvia communis" to ("Curruca communis" to "Sterpazzola"),
    "sylvia curruca" to ("Curruca curruca" to "Bigiarella"),
    "sylvia melanocephala" to ("Curruca melanocephala" to "Occhiocotto"),
    "tachymarptis melba" to ("Apus melba" to "Rondone maggiore"),
    "eudromias morinellus" to ("Charadrius morinellus" to "Piviere tortolino"),
    "spilopelia senegalensis" to ("Streptopelia senegalensis" to "Tortora delle palme"),
)

internal fun VisualGuess.fieldName(): VisualGuess {
    val alias = fieldAliases[scientific.lowercase(Locale.ROOT)] ?: return this
    return copy(scientific = alias.first, name = alias.second)
}

internal data class RecentCall(val guess: CallGuess, val repeated: Boolean, val at: Long) {
    fun useful(now: Long) = now - at in 0 until LIFETIME &&
        (guess.distinct || (repeated && guess.score in .32f..1f))
    companion object { const val LIFETIME = 20_000L }
}

internal data class FieldContext(
    val range: Map<String, Float> = emptyMap(),
    val history: Set<String> = emptySet(),
    val wildlife: WildlifeContext = WildlifeContext(),
    val supportsHabitat: (String) -> Boolean = { false },
)

internal data class SpeciesSuggestion(
    val guess: VisualGuess, val rank: Float, val heard: Boolean, val seasonal: Boolean,
    val nearby: Boolean, val habitat: Boolean, val repeated: Boolean, val atypical: Boolean,
    val environment: WildlifeHints? = null, val familyOnly: Boolean = false,
) {
    fun evidence(): String = buildList {
        add(if (repeated) "Più immagini" else "Immagine")
        guess.review.label?.let { add(it) }
        if (heard) add("richiamo recente")
        if (environment != null) addAll(environment.labels()) else {
            if (seasonal) add("zona e periodo")
            if (nearby) add("diario entro 10 km")
            if (habitat) add("ambiente")
        }
        if (atypical) add("insolita per zona e periodo")
    }.joinToString(" · ")
}

internal data class SpeciesView(val reading: VisualReading, val previous: VisualReading? = null)

/** Compare only crops of a continuous track. Reject results that outlive a pan or change of subject. */
internal fun sameSubject(a: AnimalHint, b: AnimalHint): Boolean {
    if (a.bird != b.bird || a.source != b.source) return false
    val width = min(a.width, b.width)
    val height = min(a.height, b.height)
    return width >= maxOf(a.width, b.width) * .45f && height >= maxOf(a.height, b.height) * .45f &&
        abs(a.point.x - b.point.x) <= maxOf(.025f, width * .50f) &&
        abs(a.point.y - b.point.y) <= maxOf(.025f, height * .50f)
}

internal class SpeciesTrack {
    var view: SpeciesView? = null
        private set
    fun reset() { view = null }
    fun accept(reading: VisualReading, current: AnimalHint?, now: Long): Boolean {
        if (current == null || !sameSubject(reading.hint, current) || now - reading.at !in 0..2500) return false
        val last = view?.reading
        if (last != null && last.at >= reading.at) return false
        view = SpeciesView(reading, last?.takeIf { reading.at - it.at <= 4500 && sameSubject(it.hint, reading.hint) })
        return true
    }
}

/**
 * A call may come from another bird. It can corroborate an image or break a close tie,
 * never create a visual candidate. Rank is a sorting heuristic, not a probability.
 */
internal fun identifySpecies(
    view: SpeciesView, calls: List<RecentCall>, context: FieldContext, now: Long,
): List<SpeciesSuggestion> {
    val region = view.reading.hint
    val inspection = region.source != RegionSource.DETECTOR
    val visuals = view.reading.guesses.filter { it.score in .035f..1f && ' ' in speciesKey(it.scientific) }
        .sortedByDescending { it.score }.distinctBy { speciesKey(it.scientific) }
    val first = visuals.firstOrNull() ?: return emptyList()
    val avian = first.taxon == "Aves"
    // A region alone is weak evidence. Demand two clear readings of the same subject.
    // NanoDet can also mistake a butterfly for a bird or a reptile for a mammal.
    if (!inspection && !region.bird && avian) return emptyList()
    val uncertainShape = inspection || if (region.bird) !avian else first.taxon != "Mammalia"
    val gap = first.score - (visuals.getOrNull(1)?.score ?: 0f)
    val familyOnly = cervidPair(region, first, visuals.getOrNull(1))
    val recent = calls.filter { it.useful(now) }
    val older = view.previous?.takeIf { sameSubject(it.hint, view.reading.hint) && view.reading.at - it.at in 1..4500 }
    if (uncertainShape) {
        val prior = older?.guesses?.firstOrNull() ?: return emptyList()
        if (prior.taxon != first.taxon || speciesKey(prior.scientific) != speciesKey(first.scientific) ||
            prior.score !in .45f..1f || first.score < .50f || gap < .18f) return emptyList()
    }
    val pool = if (familyOnly) visuals.take(2) else visuals
    val candidates = pool.mapNotNull { visual ->
        if (visual.taxon != first.taxon || (uncertainShape && visual != first)) return@mapNotNull null
        val key = speciesKey(visual.scientific)
        val audio = recent.filter { speciesKey(it.guess.scientific) == key }.maxByOrNull { it.at }
        val repeated = older?.guesses?.firstOrNull()?.let { speciesKey(it.scientific) == key && it.score in .18f..1f } == true
        if (visual.review == BirdReview.SPECIALIST && !repeated && !agreementFromCall(audio)) return@mapNotNull null
        val prior = context.range[key]?.takeIf { avian && it in 0f..1f }
        val nearby = key in context.history
        val environment = if (avian) null else context.wildlifeHints(visual)
        val habitat = environment?.habitat ?: context.supportsHabitat(visual.scientific)
        val seasonal = if (environment == null) prior != null && prior >= .10f
            else environment.season || environment.localPeriod
        val atypical = prior != null && prior < .01f
        // Disagreement or a scattered image distribution needs independent support.
        val strongCall = agreementFromCall(audio)
        val minimum = if (strongCall) .12f else .20f
        val agreement = audio != null && visual.score >= minimum && visual.score >= .38f * first.score
        val credible = if (avian) {
            (visual.score >= .34f && gap >= .10f) || (repeated && visual.score >= .20f) ||
                agreement || visual.score >= .58f
        } else {
            familyOnly || (visual == first && visual.score >= .55f && gap >= .15f) ||
                (visual == first && !uncertainShape && visual.score >= .48f && gap >= .15f &&
                    habitat && environment?.localPeriod == true) ||
                (repeated && visual.score >= .32f) || (agreement && visual.score >= .28f)
        }
        if (!credible && visual.score < .17f) return@mapNotNull null
        if (atypical && !agreement && !nearby && !repeated && visual.score < .55f) return@mapNotNull null
        val audioBonus = if (agreement) {
            val recency = 1f - (now - audio.at).toFloat() / RecentCall.LIFETIME
            (.10f + if (audio.repeated) .08f else .03f) * audio.guess.score * (.5f + .5f * recency)
        } else 0f
        val rangeBonus = when {
            seasonal -> .045f
            atypical -> -.10f
            else -> 0f
        }
        val contextBonus = environment?.bonus ?: (rangeBonus +
            (if (habitat) .025f else 0f) + (if (nearby) .035f else 0f))
        val rank = visual.score + audioBonus + contextBonus + (if (repeated) .07f else 0f)
        SpeciesSuggestion(visual, rank, agreement, seasonal, nearby, habitat, repeated, atypical,
            environment, familyOnly) to credible
    }.sortedByDescending { it.first.rank }
    if (candidates.firstOrNull()?.second != true) return emptyList()
    return candidates.take(3).map { it.first }
}

private fun agreementFromCall(call: RecentCall?) = call != null && call.repeated && call.guess.score >= .55f
