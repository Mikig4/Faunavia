package it.faunavia.app

import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.sqrt

/** Times are relative to the stored clip. Keep only the best frame's coordinates, never decoded bitmaps. */
internal data class MediaSighting(
    val name: String, val scientific: String, val startMs: Long, val endMs: Long,
    val frames: Int, val bestMs: Long? = null, val area: AnimalHint? = null,
    val review: BirdReview = BirdReview.SINGLE, val heard: Boolean = false,
    val background: Boolean = false,
    val contextLabels: List<String> = emptyList(),
) {
    val key = speciesKey(scientific)
}

internal data class MediaReading(
    val at: Long, val region: AnimalHint, val guess: VisualGuess, val margin: Float, val quality: Float,
    val signature: IntArray, val alternative: VisualGuess? = null,
) {
    val family = cervidPair(region, guess, alternative)
    val key = if (family) listOf(guess, requireNotNull(alternative)).map { speciesKey(it.scientific) }.sorted().joinToString("|")
        else speciesKey(guess.scientific)
    val fallback = region.source != RegionSource.DETECTOR ||
        (if (region.bird) guess.taxon != "Aves" else guess.taxon != "Mammalia")
    // A single photo can only provide one reading, even if several tiles cover the animal.
    val clear get() = guess.score >= when {
        fallback -> .68f
        guess.review == BirdReview.SPECIALIST -> .72f
        guess.review == BirdReview.BOTH -> .42f
        else -> .55f
    } && margin >= .18f
}

/** Spatial luminance and edge energy from original pixels. Flat and defocused patches are poor votes. */
internal fun subjectDetail(crop: AnimalCrop): Pair<Float, IntArray>? {
    val w = crop.width
    val h = crop.height
    if (minOf(w, h) < 24 || maxOf(w, h) < 32 || !crop.hasTexture()) return null
    val pixels = crop.argb
    val fingerprint = IntArray(16)
    fun value(i: Int): Int {
        val c = pixels[i]
        return (77 * (c shr 16 and 255) + 150 * (c shr 8 and 255) + 29 * (c and 255)) shr 8
    }
    var energy = 0.0
    var samples = 0
    val step = maxOf(1, maxOf(w, h) / 160)
    val counts = IntArray(16)
    for (y in step until h - step step step) for (x in step until w - step step step) {
        val i = y * w + x
        val bin = (4 * y / h) * 4 + 4 * x / w
        val centre = value(i)
        fingerprint[bin] += centre
        counts[bin]++
        val laplace = 4 * centre - value(i - step) - value(i + step) - value(i - w * step) - value(i + w * step)
        energy += (laplace * laplace).coerceAtMost(16384)
        samples++
    }
    if (samples == 0 || energy < 9 * samples) return null
    for (i in fingerprint.indices) fingerprint[i] /= maxOf(1, counts[i])
    return sqrt(energy / samples).toFloat() to fingerprint
}

/** Match once per frame. Never merge sightings just because the species names coincide. */
internal class MediaTracks {
    private val tracks = mutableListOf<MutableList<MediaReading>>()

    fun addFrame(readings: List<MediaReading>) {
        val available = tracks.filter { it.isNotEmpty() }.toMutableList()
        for (next in readings.sortedByDescending { it.guess.score }) {
            val match = available.mapNotNull { track ->
                val prior = track.last()
                val a = prior.region
                val b = next.region
                if (next.at - prior.at !in 1..1600 || a.source != b.source || a.bird != b.bird ||
                    minOf(a.width, b.width) < .48f * maxOf(a.width, b.width) ||
                    minOf(a.height, b.height) < .48f * maxOf(a.height, b.height)) return@mapNotNull null
                val distance = hypot(a.point.x - b.point.x, a.point.y - b.point.y)
                val overlap = a.overlap(b)
                val appearance = next.signature.indices.sumOf { abs(next.signature[it] - prior.signature[it]) } / 16f
                if (appearance > 45f || (distance > .10f && overlap < .20f)) return@mapNotNull null
                track to (overlap - distance - appearance / 100f)
            }.maxByOrNull { it.second }?.first
            if (match == null) tracks.add(mutableListOf(next)) else {
                available.remove(match)
                match.add(next)
            }
        }
    }

    fun results(photo: Boolean, context: FieldContext = FieldContext()): List<MediaSighting> = tracks.mapNotNull { track ->
        val votes = track.groupBy { it.key }.values.maxByOrNull { it.size } ?: return@mapNotNull null
        if (votes.size * 2 <= track.size) return@mapNotNull null
        val minDetail = votes.maxOf { it.quality } * .32f
        val comparable = votes.filter { reading ->
            reading.quality >= minDetail && (reading.family ||
                (reading.guess.score >= (if (reading.fallback) .45f else .26f) && reading.margin >= .10f))
        }
        val best = comparable.maxByOrNull { it.quality * it.guess.score } ?: return@mapNotNull null
        if (!photo && (comparable.size < 2 || comparable.size * 2 <= track.size)) return@mapNotNull null
        if (best.family) {
            val alternatives = listOf(best.guess, requireNotNull(best.alternative))
                .sortedByDescending { it.score + context.wildlifeHints(it).bonus }
            val labels = alternatives.mapNotNull { guess ->
                context.wildlifeHints(guess).labels().takeIf { it.isNotEmpty() }?.let {
                    guess.name + " · " + it.joinToString(" · ")
                }
            }
            // A family has no species identity. Do not join a particular call to this group.
            return@mapNotNull MediaSighting("Possibile cervide", "Cervidae", comparable.first().at,
                comparable.last().at, comparable.size, best.at, best.region,
                contextLabels = listOf(alternatives.joinToString(" o ") { it.name }) + labels)
        }
        val hints = if (best.guess.taxon == "Aves") WildlifeHints(
            habitat = context.supportsHabitat(best.guess.scientific), nearby = best.key in context.history,
        ) else context.wildlifeHints(best.guess)
        if (photo) {
            val supported = !best.fallback && best.guess.taxon == "Mammalia" &&
                best.guess.score >= .50f && best.margin >= .18f && hints.localPeriod && hints.habitat
            if (!best.clear && !supported) return@mapNotNull null
        } else {
            if (comparable.none { it.margin >= .18f && it.guess.score >= (if (it.fallback) .50f else .34f) }) return@mapNotNull null
        }
        MediaSighting(best.guess.name, best.guess.scientific, comparable.first().at, comparable.last().at,
            comparable.size, best.at, best.region, best.guess.review, contextLabels = hints.labels())
    }
}

internal fun joinMediaSignals(visual: List<MediaSighting>, calls: List<MediaSighting>): List<MediaSighting> {
    fun agrees(a: MediaSighting, b: MediaSighting) =
        a.key == b.key && a.startMs < b.endMs && a.endMs >= b.startMs
    val combined = visual.map { seen ->
        val matches = calls.filter { agrees(seen, it) }
        seen.copy(heard = matches.isNotEmpty(), background = matches.isNotEmpty() && matches.all { it.background })
    }
    return (combined + calls.filter { call -> visual.none { agrees(it, call) } }).sortedBy { it.startMs }
}
