package com.example.erp.face

import kotlin.math.max
import kotlin.math.sqrt

/**
 * The face's image steps rewritten without OpenCV (MD, 1 Dec 2026: "1 a"), each proven against OpenCV 5.0 itself on
 * synthetic pictures (FaceImageTest; mobile-native/tools/fas_fixture.py) before the app uses it. Pixels are ARGB, as
 * Bitmap.getPixels gives them; camera frames are opaque.
 */
internal object FaceImage {
    /** OpenCV's COLOR_RGBA2GRAY for 8 bits: 0.299 R + 0.587 G + 0.114 B in 1/32768, rounded (exact). */
    fun grey(argb: IntArray): ByteArray = ByteArray(argb.size) { i ->
        val c = argb[i]
        (((c shr 16 and 0xff) * 9798 + (c shr 8 and 0xff) * 19235 + (c and 0xff) * 3735 + (1 shl 14)) shr 15).toByte()
    }

    /**
     * Trial.kt's quality numbers: the mean grey (brightness) and the variance of the grey picture's Laplacian
     * (sharpness): OpenCV's `Laplacian(CV_64F)` with its 3 x 3 kernel and reflect-101 border, then `meanStdDev`, squared.
     * The sums are whole numbers, so they are exact; OpenCV's own arithmetic differs by about 1e-15.
     */
    fun quality(argb: IntArray, w: Int, h: Int): Pair<Double, Double> {
        val g = grey(argb)
        fun at(x: Int, y: Int) = g[reflect(y, h) * w + reflect(x, w)].toInt() and 0xff
        var sum = 0L
        var squares = 0L
        var greys = 0L
        for (y in 0 until h) for (x in 0 until w) {
            val c = at(x, y)
            val v = (at(x - 1, y) + at(x + 1, y) + at(x, y - 1) + at(x, y + 1) - 4 * c).toLong()
            sum += v
            squares += v * v
            greys += c
        }
        val n = (w * h).toDouble()
        val mean = sum / n
        val sd = sqrt(max(squares / n - mean * mean, 0.0))
        return greys / n to sd * sd
    }

    /** OpenCV's BORDER_REFLECT_101 (gfedcb|abcdefgh|gfedcba); a row or column of one pixel repeats it. */
    private fun reflect(i: Int, n: Int) = when {
        n == 1 -> 0
        i < 0 -> -i
        i >= n -> 2 * n - 2 - i
        else -> i
    }
}
