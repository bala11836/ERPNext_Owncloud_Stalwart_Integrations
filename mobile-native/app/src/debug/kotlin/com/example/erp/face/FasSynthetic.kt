package com.example.erp.face

/**
 * Synthetic pictures for MiniFASNet's input, computed from a case number only: no file and no person (rule P95). The same
 * pictures as mobile-native/tools/fas_fixture.py, which records OpenCV's answers for them (src/test/resources/
 * fas_opencv.txt). Used by the computer test (FasInputTest) and by the phone's comparison in the test build (FasCompare).
 */
internal object FasSynthetic {
    const val SEED = 20261201L
    const val CASES = 600
    private val FRAMES = listOf(240 to 320, 320 to 240, 480 to 640, 640 to 480, 720 to 1280, 1280 to 720)
    val SIZES = listOf(2, 3, 7, 40, 79, 80, 81, 120, 159, 160, 161, 240, 320, 400, 641)
    val SCALES = listOf(2.7, 4.0) // MiniFASNetV2, MiniFASNetV1SE

    /** lowbias32 (Chris Wellons), on the low 32 bits; the result is 0..2^32-1. */
    fun mix(v: Long): Long {
        var h = v and M
        h = h xor (h ushr 16)
        h = (h * 0x7FEB352DL) and M
        h = h xor (h ushr 15)
        h = (h * 0x846CA68BL) and M
        return h xor (h ushr 16)
    }

    fun r(case: Int, k: Int) = mix(SEED + case * 0x9E3779B9L + k * 0x85EBCA6BL)

    /** ARGB pixels (as Bitmap.getPixels gives them), w x h. */
    fun picture(seed: Long, w: Int, h: Int): IntArray {
        val mode = seed % 4
        val out = IntArray(w * h) { -0x1000000 }
        for (c in 0..2) { // 0 red, 1 green, 2 blue
            val ax = ((seed ushr (4 + 3 * c)) % 7 + 1).toInt()
            val ay = ((seed ushr (13 + 3 * c)) % 7 + 1).toInt()
            val b = ((seed ushr 22) % 5 + 1).toInt()
            for (y in 0 until h) for (x in 0 until w) {
                val noise = mix(seed + (y.toLong() * w + x) * 3 + c).toInt()
                val grad = ((x * ax + y * ay + c * 85) shr 2) and 255
                val v = when (mode) {
                    0L -> noise and 255
                    1L -> grad
                    2L -> if ((((x shr b) + (y shr b)) and 1) == 1) 255 - 30 * c else 10 * c
                    else -> (grad + (noise and 63) - 32).coerceIn(0, 255)
                }
                out[y * w + x] = out[y * w + x] or (v shl (16 - 8 * c))
            }
        }
        return out
    }

    /** Case i: the frame's size, the face box (x, y, w, h) and the crop scale, and the picture's seed. */
    class Case(val width: Int, val height: Int, val box: FloatArray, val scale: Double, val seed: Long)

    fun case(i: Int): Case {
        val (fw, fh) = FRAMES[(r(i, 0) % FRAMES.size).toInt()]
        val side = minOf(fw, fh)
        val bw = 8 + r(i, 1) % side + (r(i, 5) % 16) / 16.0
        val bh = bw * (0.9 + (r(i, 6) % 8) / 16.0)
        val bx = -bw / 3 + r(i, 2) % fw + (r(i, 7) % 16) / 16.0
        val by = -bh / 3 + r(i, 3) % fh + (r(i, 8) % 16) / 16.0
        return Case(fw, fh, floatArrayOf(bx.toFloat(), by.toFloat(), bw.toFloat(), bh.toFloat()), SCALES[i % 2], r(i, 4))
    }

    /** The picture of the resize-only case w x h, as B, G, R bytes. */
    fun sized(w: Int, h: Int): ByteArray {
        val p = picture(mix(w * 1000L + h), w, h)
        return ByteArray(w * h * 3) { k -> (p[k / 3] shr (8 * (k % 3))).toByte() }
    }

    /** Case i of the sharpness check (Trial.kt's quality()): the picture's seed and its height; its width is 160. */
    fun qualityCase(i: Int): Pair<Long, Int> = r(i, 20) to if (i < 4) i + 1 else 1 + (r(i, 21) % 640).toInt()

    private const val M = 0xFFFFFFFFL
}
