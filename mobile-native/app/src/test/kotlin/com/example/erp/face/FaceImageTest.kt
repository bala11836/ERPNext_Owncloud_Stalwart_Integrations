package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.MessageDigest
import kotlin.math.abs
import kotlin.math.max

/**
 * The face's image steps in Kotlin against OpenCV 5.0 itself, on the synthetic pictures of FasSynthetic. OpenCV's
 * answers are in src/test/resources (mobile-native/tools/fas_fixture.py, opencv-python 5.0.0). Each test states the
 * difference it allows.
 */
class FaceImageTest {
    private fun rows(name: String) = javaClass.getResourceAsStream("/$name")!!.bufferedReader().readLines()
        .filter { !it.startsWith("#") }.map { it.split(" ") }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    /** How far apart, relative to the size of the number (never less than 1). */
    private fun gap(a: Double, b: Double) = abs(a - b) / max(1.0, abs(b))

    /** quality(): the grey bytes identical; brightness and sharpness within 1e-9 (relative). */
    @Test
    fun qualityMatchesOpenCv() {
        val cases = rows("quality_opencv.txt")
        assertEquals(300, cases.size)
        var worst = 0.0
        for ((i, h, grey, bright, sharp) in cases) {
            val (seed, height) = FasSynthetic.qualityCase(i.toInt())
            assertEquals("case $i height", h.toInt(), height)
            val argb = FasSynthetic.picture(seed, 160, height)
            assertEquals("case $i grey", grey, sha(FaceImage.grey(argb)))
            val (b, s) = FaceImage.quality(argb, 160, height)
            worst = maxOf(worst, gap(b, bright.toDouble()), gap(s, sharp.toDouble()))
        }
        assertTrue("largest difference $worst", worst < 1e-9)
    }
}
