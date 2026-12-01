package com.example.erp.face

import kotlin.math.floor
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

    /**
     * OpenCV 5.0's `warpAffine(INTER_LINEAR)` with a constant border of 0, from ARGB pixels to [side] x [side] B, G, R
     * bytes; [m] is the 2 x 3 matrix from the picture to the result, row by row. As OpenCV: the matrix is inverted in
     * double and then used in float; each source position is (m0 x + (m1 y + m2)) with a fused multiply-add, as its
     * vector code does; the two linear steps are fused multiply-adds as well; a neighbour outside the picture is 0; the
     * value is rounded to the nearest, halves to even.
     */
    fun warp(argb: IntArray, w: Int, h: Int, m: DoubleArray, side: Int = 112): ByteArray {
        var d = m[0] * m[4] - m[1] * m[3]
        d = if (d != 0.0) 1.0 / d else 0.0
        val i0 = m[4] * d
        val i4 = m[0] * d
        val i1 = -m[1] * d
        val i3 = -m[3] * d
        val m0 = i0.toFloat()
        val m1 = i1.toFloat()
        val m2 = (-i0 * m[2] - i1 * m[5]).toFloat()
        val m3 = i3.toFloat()
        val m4 = i4.toFloat()
        val m5 = (-i3 * m[2] - i4 * m[5]).toFloat()
        val out = ByteArray(side * side * 3)
        fun px(x: Int, y: Int, c: Int) = if (x < 0 || y < 0 || x >= w || y >= h) 0f else (argb[y * w + x] shr (8 * c) and 0xff).toFloat()
        for (y in 0 until side) {
            val bx = m1 * y + m2
            val by = m4 * y + m5
            for (x in 0 until side) {
                val sx = fma(m0, x.toFloat(), bx)
                val sy = fma(m3, x.toFloat(), by)
                val ix = floor(sx).toInt()
                val iy = floor(sy).toInt()
                val a = sx - ix
                val b = sy - iy
                for (c in 0..2) {
                    val p00 = px(ix, iy, c)
                    val p10 = px(ix, iy + 1, c)
                    val top = fma(a, px(ix + 1, iy, c) - p00, p00)
                    val bottom = fma(a, px(ix + 1, iy + 1, c) - p10, p10)
                    out[(y * side + x) * 3 + c] = Math.rint(fma(b, bottom - top, top).toDouble()).toInt().coerceIn(0, 255).toByte()
                }
            }
        }
        return out
    }

    /** AuraFace's input from 112 x 112 B, G, R bytes, as OpenCV's `blobFromImage(1 / 127.5, mean 127.5, swapRB)`:
     *  the R, G and B planes (NCHW) of (x - 127.5) * (float) (1 / 127.5), in float. */
    fun auraBlob(bgr: ByteArray, side: Int = 112): FloatArray {
        val n = side * side
        val scale = (1 / 127.5).toFloat()
        return FloatArray(3 * n) { k -> ((bgr[(k % n) * 3 + 2 - k / n].toInt() and 0xff) - 127.5f) * scale }
    }

    /** a * b + c rounded once, as a fused multiply-add (the product of two floats is exact in a double). */
    private fun fma(a: Float, b: Float, c: Float) = (a.toDouble() * b + c).toFloat()

    /** OpenCV's BORDER_REFLECT_101 (gfedcb|abcdefgh|gfedcba); a row or column of one pixel repeats it. */
    private fun reflect(i: Int, n: Int) = when {
        n == 1 -> 0
        i < 0 -> -i
        i >= n -> 2 * n - 2 - i
        else -> i
    }
}
