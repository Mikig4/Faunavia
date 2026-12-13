package it.faunavia.app

import kotlin.math.abs
import kotlin.math.ln

internal const val TELE_ZOOM = 3.5f

/** Equivalent focal lengths account for the different sensor sizes behind each rear lens. */
internal data class RearLens(val key: String, val equivalentMm: Double?, val logical: Boolean = false) {
    val normalField = equivalentMm != null && equivalentMm in 18.0..35.0

    fun ratioTo(main: RearLens): Double? = when {
        key == main.key -> 1.0
        logical || equivalentMm == null || main.equivalentMm == null -> null
        else -> equivalentMm / main.equivalentMm
    }

    companion object {
        // If Android exposes only a logical main and a physical tele, the tele is not the 1× reference.
        val mainFirst = compareByDescending<RearLens> { it.normalField }.thenBy { it.logical }
            .thenBy { abs(ln((it.equivalentMm ?: 200.0) / 24.0)) }
    }
}

/** Never select a zoom request as a substitute for a physical lens behind an aligned eyepiece. */
internal fun preferredTele(lenses: List<RearLens>): RearLens? {
    val main = lenses.minWithOrNull(RearLens.mainFirst)?.takeIf { it.normalField } ?: return null
    // Realme's advertised 84° and 30° fields imply ~3.36×; the marketed 3.5× is not an exact ratio.
    return lenses.mapNotNull { lens ->
        val ratio = lens.ratioTo(main) ?: return@mapNotNull null
        if (ratio in 3.2..3.8) lens to abs(ratio - TELE_ZOOM) else null
    }.minByOrNull { it.second }?.first
}
