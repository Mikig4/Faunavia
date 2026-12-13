package it.faunavia.app

import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Keep the initial detail and its neighbours immutable, even during a temporary occlusion. */
internal class DigiscopingSubject private constructor(
    val width: Int, val height: Int, start: ImageShift, offset: ImageShift, selectedAt: Long,
    private val primary: Patch, private val neighbours: List<Patch>,
) {
    var position = start
        private set
    var confirmed = false
        private set
    private var acquireFrom = selectedAt
    var expiresAt = selectedAt + ACQUISITION_MS
        private set
    private val anchor = ImageShift(start.x / width + offset.x, start.y / height + offset.y)
    private var beyondSince: Long? = null
    val desiredOffset get() = ImageShift(anchor.x - position.x / width, anchor.y - position.y / height)

    // A JPEG burst or DNG write may stall the preview. Keep the template, not proof of stillness.
    fun resumeAfterCapture(at: Long) {
        acquireFrom = at
        expiresAt = at + ACQUISITION_MS
        confirmed = false
        beyondSince = null
    }

    /** Called by the owner of the selection. Travel uses the same 144-pixel units as the exposure gate. */
    fun observe(match: ImageShift?, at: Long, continuous: Boolean, ageMs: Long = 0): ImageShift? {
        if (at < acquireFrom) return null
        val fresh = ageMs in 0..100
        // Delayed matches can preserve the selection, but never move the marker or allow a shot.
        if (match != null && ageMs in 0..300) {
            expiresAt = if (fresh) at + LOSS_MS else maxOf(expiresAt, at + LOSS_MS)
        }
        val factor = 144f / maxOf(width, height)
        val raw = if (match != null && fresh && confirmed && continuous) {
            ImageShift((match.x - position.x) * factor, (match.y - position.y) * factor)
        } else null
        confirmed = match != null && fresh
        if (match != null && fresh) position = match else beyondSince = null
        return raw
    }

    fun leavingFrame(at: Long, margin: Float, turning: Boolean): Boolean {
        val desired = desiredOffset
        val outside = maxOf(abs(desired.x), abs(desired.y)) > margin * (if (turning) 0.85f else 1.25f)
        beyondSince = if (outside) beyondSince ?: at else null
        return beyondSince?.let { at - it >= 150 } == true
    }

    private enum class Template { AREA, DARK_MARK, EYE }

    // Offsets already include the distance from the subject centre.
    private class Patch(private val offsets: IntArray, private val values: IntArray, val template: Template) {
        private val sum = values.sum()
        private val energy = values.size * values.sumOf { it * it } - sum * sum
        // A faint look-alike can have excellent normalised correlation with a dark mark.
        private val minimum = maxOf(values.size * values.size * 6 * 6, if (template == Template.AREA) 0 else energy / 4)
        val textured get() = energy >= minimum

        fun correlation(frame: IntArray, centre: Int): Float {
            var total = 0
            var squares = 0
            var dot = 0
            for (k in offsets.indices) {
                val v = frame[centre + offsets[k]]
                total += v
                squares += v * v
                dot += v * values[k]
            }
            val variance = values.size * squares - total * total
            if (variance < minimum) return -1f
            return ((values.size * dot - sum * total) / sqrt(energy.toDouble() * variance)).toFloat()
        }
    }

    private val search = (maxOf(width, height) * 0.15f).roundToInt()
    private val side = 2 * search + 1
    private val scores = FloatArray(side * side)
    private val filtered = IntArray(width * height)

    fun locate(frame: IntArray, near: ImageShift): ImageShift? {
        if (frame.size < width * height) return null
        val cx = near.x.roundToInt()
        val cy = near.y.roundToInt()
        val reach = search + SUPPORT_RADIUS
        val firstX = (cx - reach).coerceAtLeast(1)
        val lastX = (cx + reach).coerceAtMost(width - 2)
        for (y in (cy - reach).coerceAtLeast(1)..(cy + reach).coerceAtMost(height - 2)) {
            for (x in firstX..lastX) {
                val i = y * width + x
                filtered[i] = smooth(frame, width, i)
            }
        }
        val direct = match(primary, cx, cy, BORDER, .80f)
        // The surroundings of a very small mark can all be stationary background.
        // In that case the four outer votes alone could keep a lost point alive indefinitely.
        if (primary.template == Template.EYE) return direct?.takeIf {
            eyeDetail(frame, width, height, it.x.roundToInt(), it.y.roundToInt()) > 0f
        }
        if (primary.template == Template.DARK_MARK) return direct?.takeIf {
            darkSpot(frame, width, it.y.roundToInt() * width + it.x.roundToInt())
        }
        if (neighbours.size < 3) return direct
        if (direct != null) {
            // Validate nearby detail cheaply at the proposed displacement before searching more widely.
            val x = direct.x.roundToInt()
            val y = direct.y.roundToInt()
            if (x !in SUPPORT_BORDER until width - SUPPORT_BORDER ||
                y !in SUPPORT_BORDER until height - SUPPORT_BORDER) return direct
            val index = y * width + x
            if (neighbours.count { it.correlation(filtered, index) >= .70f } >= 2 ||
                primary.correlation(filtered, index) >= .90f) return direct
        }
        // A single surviving detail can be background. Recover only with three independent,
        // unambiguous votes for the same translation, never by training on the current frame.
        val votes = neighbours.mapNotNull { match(it, cx, cy, SUPPORT_BORDER, .85f) }
        if (votes.size < 3) return null
        for (vote in votes) {
            val agreed = votes.filter { abs(it.x - vote.x) <= 1.5f && abs(it.y - vote.y) <= 1.5f }
            if (agreed.size >= 3) {
                return ImageShift(agreed.sumOf { it.x.toDouble() }.toFloat() / agreed.size,
                    agreed.sumOf { it.y.toDouble() }.toFloat() / agreed.size)
            }
        }
        return null
    }

    private fun match(patch: Patch, cx: Int, cy: Int, border: Int, minimum: Float): ImageShift? {
        scores.fill(-1f)
        var best = -1f
        var index = -1
        for (dy in -search..search) {
            val y = cy + dy
            if (y !in border until height - border) continue
            for (dx in -search..search) {
                val x = cx + dx
                if (x !in border until width - border) continue
                val score = patch.correlation(filtered, y * width + x)
                val at = (dy + search) * side + dx + search
                scores[at] = score
                if (score > best) { best = score; index = at }
            }
        }
        if (best < minimum) return null
        val x = index % side
        val y = index / side
        if (x !in 1 until side - 1 || y !in 1 until side - 1) return null
        if (scores.indices.any { (abs(it % side - x) > 2 || abs(it / side - y) > 2) && scores[it] > best - 0.065f }) return null
        fun fraction(step: Int): Float {
            val l = scores[index - step]
            val r = scores[index + step]
            return ((r - l) / (2 * (2 * best - l - r)).coerceAtLeast(0.001f)).coerceIn(-0.5f, 0.5f)
        }
        return ImageShift(cx + x - search + fraction(1), cy + y - search + fraction(side))
    }

    companion object {
        // Give the initial AF sweep and analysis-size change time to deliver the first usable frame.
        private const val ACQUISITION_MS = 2500L
        const val LOSS_MS = 450L
        private const val RADIUS = 6
        private const val BORDER = RADIUS + 1
        private const val SUPPORT_RADIUS = 8
        private const val SUPPORT_BORDER = SUPPORT_RADIUS + 1

        // A 3x3 Gaussian reduces aliasing when fine detail moves by a fraction of an analysis pixel.
        private fun smooth(pixels: IntArray, w: Int, i: Int): Int {
            val sides = pixels[i - w] + pixels[i + w] + pixels[i - 1] + pixels[i + 1]
            val corners = pixels[i - w - 1] + pixels[i - w + 1] + pixels[i + w - 1] + pixels[i + w + 1]
            return (pixels[i] * 4 + sides * 2 + corners + 8) shr 4
        }

        /** Choose a trackable detail near the illuminated centre. Confirmation requires a later frame. */
        fun autoSelect(pixels: IntArray, width: Int, height: Int, center: FramePoint,
            offset: ImageShift, at: Long): DigiscopingSubject? {
            if (center.x !in 0f..1f || center.y !in 0f..1f || pixels.size < width * height) return null
            val cx = (center.x * width).roundToInt()
            val cy = (center.y * height).roundToInt()
            val radius = (minOf(width, height) * .15f).roundToInt()
            var best = 0f
            var target = -1
            for (y in maxOf(SUPPORT_BORDER, cy - radius)..minOf(cy + radius, height - SUPPORT_BORDER - 1)) {
                for (x in maxOf(SUPPORT_BORDER, cx - radius)..minOf(cx + radius, width - SUPPORT_BORDER - 1)) {
                    val distance = (x - cx) * (x - cx) + (y - cy) * (y - cy)
                    if (distance > radius * radius) continue
                    val index = y * width + x
                    val score = detail(pixels, width, index) / (1f + 3f * distance / (radius * radius))
                    if (score > best) {
                        target = index
                        best = score
                    }
                }
            }
            if (target < 0) return null
            val template = if (darkSpot(pixels, width, target)) Template.DARK_MARK else Template.AREA
            return acquire(pixels, width, height, target, offset, at, template)
        }

        /** Refine a detector landmark only on its own frame, in untransformed analysis coordinates. */
        fun selectEye(pixels: IntArray, width: Int, height: Int, point: FramePoint, at: Long): DigiscopingSubject? {
            if (point.x !in 0f..1f || point.y !in 0f..1f || minOf(width, height) <= 2 * SUPPORT_BORDER ||
                pixels.size < width.toLong() * height) return null
            val cx = (point.x * width).roundToInt()
            val cy = (point.y * height).roundToInt()
            val radius = (maxOf(width, height) / 72f).roundToInt().coerceIn(1, 3)
            var best = 0f
            var target = -1
            for (dy in -radius..radius) for (dx in -radius..radius) {
                val distance = dx * dx + dy * dy
                if (distance > radius * radius) continue
                val score = eyeDetail(pixels, width, height, cx + dx, cy + dy) / (1f + .12f * distance)
                if (score > best) {
                    best = score
                    target = (cy + dy) * width + cx + dx
                }
            }
            if (target < 0) return null
            return acquire(pixels, width, height, target, ImageShift(0f, 0f), at, Template.EYE)
        }

        private fun eyeDetail(pixels: IntArray, width: Int, height: Int, x: Int, y: Int): Float {
            if (x !in SUPPORT_BORDER until width - SUPPORT_BORDER ||
                y !in SUPPORT_BORDER until height - SUPPORT_BORDER) return 0f
            val index = y * width + x
            // A detector may localise a dark pupil or a bright reflection on dark plumage.
            val contrast = abs(spotContrast(pixels, width, index, 12, 6))
            if (contrast < 18) return 0f
            return contrast * detail(pixels, width, index)
        }

        private fun acquire(pixels: IntArray, width: Int, height: Int, target: Int, offset: ImageShift,
            at: Long, template: Template): DigiscopingSubject? {
            val subject = extract(pixels, width, height, target % width, target / width, offset, at, template) ?: return null
            // Repeated texture can score highly yet have multiple equally good matches.
            if (subject.locate(pixels, subject.position) == null) return null
            subject.expiresAt = at + LOSS_MS
            return subject
        }

        private fun detail(pixels: IntArray, width: Int, at: Int): Float {
            // Reject the bright inner rim next to the black mask, but allow a dark centre.
            for (dy in -8..8 step 8) for (dx in -8..8 step 8) {
                if ((dx != 0 || dy != 0) && pixels[at + dy * width + dx] < 18) return 0f
            }
            // Shi–Tomasi minimum eigenvalue on a 5 x 5 window rejects flat areas and single edges.
            var xx = 0f
            var yy = 0f
            var xy = 0f
            for (dy in -2..2) for (dx in -2..2) {
                val i = at + dy * width + dx
                val gx = smooth(pixels, width, i + 1) - smooth(pixels, width, i - 1)
                val gy = smooth(pixels, width, i + width) - smooth(pixels, width, i - width)
                xx += gx * gx
                yy += gy * gy
                xy += gx * gy
            }
            val strength = (xx + yy - sqrt((xx - yy) * (xx - yy) + 4f * xy * xy)) / 2f
            if (strength < 25 * 10 * 10) return 0f
            return strength / (strength + 16000f) * (if (darkSpot(pixels, width, at)) 1.25f else 1f)
        }

        // Give a compact dark mark on light plumage a small preference without inferring anatomy.
        private fun darkSpot(pixels: IntArray, width: Int, at: Int) = spotContrast(pixels, width, at, 32, 7) >= 56f

        private fun spotContrast(pixels: IntArray, width: Int, at: Int, minimum: Int, directions: Int): Float {
            val centre = smooth(pixels, width, at)
            var lighter = 0
            var darker = 0
            var contrast = 0
            for (dy in -3..3 step 3) for (dx in -3..3 step 3) {
                if (dx == 0 && dy == 0) continue
                val difference = smooth(pixels, width, at + dy * width + dx) - centre
                if (difference >= minimum) lighter++
                if (difference <= -minimum) darker++
                contrast += difference
            }
            return if (maxOf(lighter, darker) >= directions) contrast / 8f else 0f
        }

        fun select(frame: IntArray, width: Int, height: Int, x: Int, y: Int,
            offset: ImageShift, at: Long) = extract(frame, width, height, x, y, offset, at, Template.AREA)

        private fun extract(frame: IntArray, width: Int, height: Int, x: Int, y: Int,
            offset: ImageShift, at: Long, template: Template): DigiscopingSubject? {
            if (x !in BORDER until width - BORDER || y !in BORDER until height - BORDER ||
                frame.size < width * height) return null
            val centre = y * width + x
            val compact = template != Template.AREA
            fun patch(offsets: IntArray): Patch? {
                // A compact mark has already passed both the illuminated surround and rim checks.
                if (!compact && offsets.count { frame[centre + it] < 18 } > offsets.size / 7) return null
                val values = IntArray(offsets.size) { smooth(frame, width, centre + offsets[it]) }
                return Patch(offsets, values, template).takeIf { it.textured }
            }
            val step = if (compact) 1 else 2
            val primary = patch(IntArray(49) { ((it / 7 - 3) * width + it % 7 - 3) * step }) ?: return null
            val neighbours = ArrayList<Patch>(4)
            if (!compact && x in SUPPORT_BORDER until width - SUPPORT_BORDER && y in SUPPORT_BORDER until height - SUPPORT_BORDER) {
                // Keep the 7 x 7 centre out of all four votes, including the smoothing halo.
                for (sy in -1..1 step 2) for (sx in -1..1 step 2) {
                    val offsets = IntArray(7 * 7 - 3 * 3)
                    var i = 0
                    for (dy in 2..SUPPORT_RADIUS) for (dx in 2..SUPPORT_RADIUS) {
                        if (dx >= 5 || dy >= 5) offsets[i++] = sy * dy * width + sx * dx
                    }
                    patch(offsets)?.let { neighbours.add(it) }
                }
            }
            return DigiscopingSubject(width, height, ImageShift(x.toFloat(), y.toFloat()), offset, at,
                primary, neighbours)
        }
    }
}
