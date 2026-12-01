package com.example.erp.face

import kotlin.math.abs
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

/**
 * The two pieces of linear algebra the face shape used from OpenCV (MD, 1 Dec 2026: "1 a"), checked against OpenCV 5.0's
 * `eigen` and `invert(DECOMP_CHOLESKY)` within 1e-9 (FaceImageTest; about 1e-15 measured).
 */
internal object FaceMaths {
    /** The unit eigenvector of the largest eigenvalue of a symmetric 4 x 4 matrix (row by row), by Jacobi rotations (as
     *  OpenCV's eigen for a symmetric matrix), and that eigenvalue. The sign is free: q and -q are the same rotation. */
    fun topEigen(m: DoubleArray): Pair<Double, DoubleArray> {
        val a = Array(4) { r -> DoubleArray(4) { m[r * 4 + it] } }
        val v = Array(4) { r -> DoubleArray(4) { if (it == r) 1.0 else 0.0 } }
        for (sweep in 0 until 50) { // converges in about 5 sweeps
            var off = 0.0
            var all = 0.0
            for (p in 0..3) for (q in 0..3) if (p < q) off += a[p][q] * a[p][q] else if (p == q) all += a[p][p] * a[p][p]
            if (off <= 1e-34 * (all + off)) break
            for (p in 0..3) for (q in p + 1..3) {
                if (a[p][q] == 0.0) continue
                val theta = (a[q][q] - a[p][p]) / (2 * a[p][q])
                val t = (if (theta >= 0) 1.0 else -1.0) / (abs(theta) + sqrt(theta * theta + 1))
                val c = 1 / sqrt(t * t + 1)
                val s = t * c
                for (k in 0..3) { // columns p and q, then rows p and q
                    val kp = a[k][p]
                    val kq = a[k][q]
                    a[k][p] = c * kp - s * kq
                    a[k][q] = s * kp + c * kq
                }
                for (k in 0..3) {
                    val pk = a[p][k]
                    val qk = a[q][k]
                    a[p][k] = c * pk - s * qk
                    a[q][k] = s * pk + c * qk
                }
                for (k in 0..3) {
                    val kp = v[k][p]
                    val kq = v[k][q]
                    v[k][p] = c * kp - s * kq
                    v[k][q] = s * kp + c * kq
                }
            }
        }
        val top = (0..3).maxBy { a[it][it] }
        return a[top][top] to DoubleArray(4) { v[it][top] }
    }

    /** The inverse of a symmetric positive definite n x n matrix (row by row) through its Cholesky factor, as OpenCV's
     *  invert(DECOMP_CHOLESKY). A matrix that is not positive definite throws (OpenCV gave zeros and false). */
    fun choleskyInverse(m: DoubleArray, n: Int): DoubleArray {
        val l = DoubleArray(n * n)
        for (j in 0 until n) {
            var d = m[j * n + j]
            for (k in 0 until j) d -= l[j * n + k] * l[j * n + k]
            check(d > 0) { "the matrix is not positive definite" }
            val ljj = sqrt(d)
            l[j * n + j] = ljj
            for (i in j + 1 until n) {
                var s = m[i * n + j]
                for (k in 0 until j) s -= l[i * n + k] * l[j * n + k]
                l[i * n + j] = s / ljj
            }
        }
        val li = DoubleArray(n * n) // the inverse of L, lower triangular
        for (j in 0 until n) {
            li[j * n + j] = 1 / l[j * n + j]
            for (i in j + 1 until n) {
                var s = 0.0
                for (k in j until i) s -= l[i * n + k] * li[k * n + j]
                li[i * n + j] = s / l[i * n + i]
            }
        }
        val inv = DoubleArray(n * n) // (L^-1)^T L^-1
        for (i in 0 until n) for (j in 0..i) {
            var s = 0.0
            for (k in i until n) s += li[k * n + i] * li[k * n + j]
            inv[i * n + j] = s
            inv[j * n + i] = s
        }
        return inv
    }
}
