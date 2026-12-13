package it.faunavia.app

import kotlin.math.abs
import kotlin.math.hypot

private const val POSE_CHANNELS = 23
private const val BOX_CONFIDENCE = .35f
private const val EYE_VISIBILITY = .55f
private const val HEAD_VISIBILITY = .40f

/**
 * Decode synthet/eye-pose-v0 [1, 23, N] before NMS. The square input contains the
 * upright source with symmetric letterboxing. Both center and result use source fractions.
 */
internal fun birdEyePose(output: FloatArray, side: Int, width: Int, height: Int, center: FramePoint): FramePoint? {
    if (side <= 0 || width <= 0 || height <= 0 || output.size % POSE_CHANNELS != 0 ||
        center.x !in 0f..1f || center.y !in 0f..1f) return null
    val count = output.size / POSE_CHANNELS
    val scale = side.toFloat() / maxOf(width, height)
    val w = width * scale
    val h = height * scale
    val padX = (side - w) / 2f
    val padY = (side - h) / 2f
    val birds = ArrayList<EyeCandidate>()
    for (i in 0 until count) {
        fun channel(c: Int) = output[c * count + i]
        val confidence = channel(4)
        if (confidence !in BOX_CONFIDENCE..1f) continue
        val cx = channel(0)
        val cy = channel(1)
        val bw = channel(2)
        val bh = channel(3)
        if (cx !in padX..padX + w || cy !in padY..padY + h ||
            bw !in side * .04f..w * 1.4f || bh !in side * .04f..h * 1.4f) continue

        fun landmark(index: Int): BirdLandmark? {
            val c = 5 + index * 3
            val x = channel(c)
            val y = channel(c + 1)
            val visibility = channel(c + 2)
            if (visibility !in HEAD_VISIBILITY..1f || x !in padX..padX + w || y !in padY..padY + h ||
                abs(x - cx) > bw * .5f || abs(y - cy) > bh * .5f) return null
            return BirdLandmark(x, y, visibility)
        }

        // A plausible beak, crown or second eye must corroborate the eye. Shoulders
        // alone can survive occlusion of the entire head and cannot confirm the target.
        val beak = landmark(0)
        val left = landmark(1)
        val right = landmark(2)
        val crown = landmark(3)
        val headSpan = maxOf(bw, bh) * .68f
        fun eye(visible: BirdLandmark?, other: BirdLandmark?): EyeCandidate? {
            if (visible == null || visible.visibility < EYE_VISIBILITY) return null
            val point = FramePoint((visible.x - padX) / w, (visible.y - padY) / h)
            if (point.x !in 0.05f..0.95f || point.y !in 0.05f..0.95f) return null
            val distance = hypot(point.x - center.x, point.y - center.y)
            if (distance > .25f) return null
            fun supports(p: BirdLandmark?) = p != null && hypot(visible.x - p.x, visible.y - p.y) in 1f..headSpan
            if (!supports(beak) && !supports(crown) && !supports(other)) return null
            val score = confidence * visible.visibility * (1f - 1.5f * distance)
            return EyeCandidate(point, score, cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
        }

        val a = eye(left, right)
        val b = eye(right, left)
        val chosen = if (a == null || (b != null && b.score > a.score)) b else a
        if (chosen != null) birds.add(chosen)
    }

    // Only the best bird matters. Compare every plausible rival directly to it, so
    // multiple near-identical YOLO predictions cannot mask a distinct second subject.
    val best = birds.maxByOrNull { it.score } ?: return null
    if (birds.any { it !== best && it.score >= best.score * .85f && !best.overlaps(it) }) return null
    return best.point
}

private data class BirdLandmark(val x: Float, val y: Float, val visibility: Float)

private data class EyeCandidate(
    val point: FramePoint, val score: Float,
    val left: Float, val top: Float, val right: Float, val bottom: Float,
) {
    private val area = (right - left) * (bottom - top)

    fun overlaps(other: EyeCandidate): Boolean {
        val width = minOf(right, other.right) - maxOf(left, other.left)
        val height = minOf(bottom, other.bottom) - maxOf(top, other.top)
        if (width <= 0f || height <= 0f) return false
        val intersection = width * height
        return intersection >= .5f * (area + other.area - intersection)
    }
}
