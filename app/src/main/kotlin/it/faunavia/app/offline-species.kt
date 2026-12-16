package it.faunavia.app

import android.content.res.AssetManager

/** The two networks have different vocabularies. Do not compare or average their logits.
 * The detector must see a bird and the global animal / winner veto must already have passed.
 * A specialist-only answer needs support in live mode or video, or a stricter still-photo threshold.
 */
internal fun reviewBird(
    world: List<VisualGuess>, bird: Boolean, secondPass: () -> List<VisualGuess>,
): List<VisualGuess> {
    val first = world.firstOrNull() ?: return emptyList()
    val primary = world.takeIf { first.score >= .10f }.orEmpty()
    val margin = first.score - (world.getOrNull(1)?.score ?: 0f)
    if (!bird || first.taxon != "Aves" || (first.score >= .68f && margin >= .22f)) return primary
    val specialist = secondPass()
    val opinion = specialist.firstOrNull() ?: return primary
    val lead = opinion.score - (specialist.getOrNull(1)?.score ?: 0f)
    if (opinion.score < .42f || lead < .15f) return primary
    if (speciesKey(first.scientific) == speciesKey(opinion.scientific)) {
        if (first.score < .18f) return listOf(opinion.copy(review = BirdReview.SPECIALIST))
        val ranked = if (first.score >= .34f && margin >= .10f) primary else specialist
        return listOf(ranked.first().copy(review = BirdReview.BOTH)) + ranked.drop(1)
    }
    // Both models independently have a clear answer but disagree. Wait for a better view.
    if (first.score >= .34f && margin >= .10f) return emptyList()
    if (opinion.score < .60f || lead < .22f) return emptyList()
    return listOf(opinion.copy(review = BirdReview.SPECIALIST))
}

/** Single owner, sequential inference. A failed optional second pass leaves the global model usable. */
internal class OfflineSpecies(
    private val assets: AssetManager, private val onSpecialistFailure: () -> Unit,
) : VisualClassifier {
    private val world = WorldSpecies(assets, reviewBirds = true)
    private var european: OnDeviceSpecies? = null
    private var unavailable = false

    override fun classify(crop: AnimalCrop): List<VisualGuess> {
        val global = world.classify(crop).map { it.fieldName() }
        return reviewBird(global, crop.hint.bird) {
            if (unavailable) emptyList() else try {
                val model = european ?: OnDeviceSpecies(assets).also { european = it }
                model.classify(crop)
            } catch (_: Exception) {
                disableSpecialist()
            } catch (_: LinkageError) {
                disableSpecialist()
            } catch (_: OutOfMemoryError) {
                disableSpecialist()
            }
        }
    }

    private fun disableSpecialist(): List<VisualGuess> {
        unavailable = true
        val old = european
        european = null
        try { old?.close() } finally { onSpecialistFailure() }
        return emptyList()
    }

    override fun close() {
        try { european?.close() } finally { world.close() }
    }
}
