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

    /** arcCrop()'s warpAffine and auraEmbed()'s blob: every byte and every float identical. */
    @Test
    fun faceLineUpAndBlobMatchOpenCv() {
        val cases = rows("warp_opencv.txt")
        assertEquals(300, cases.size)
        val wrong = mutableListOf<String>()
        for (p in cases) {
            val i = p[0].toInt()
            val w = p[1].toInt()
            val h = p[2].toInt()
            val (a, b, tx, ty) = p.subList(3, 7).map { it.toLong() / (1 shl 20).toDouble() }
            val face = FaceImage.warp(FasSynthetic.picture(FasSynthetic.r(i, 31), w, h), w, h, doubleArrayOf(a, -b, tx, b, a, ty))
            if (sha(face) != p[7]) wrong += "warp $i"
            val blob = java.nio.ByteBuffer.allocate(3 * 112 * 112 * 4).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            FaceImage.auraBlob(face).forEach { blob.putFloat(it) }
            if (sha(blob.array()) != p[8]) wrong += "blob $i"
        }
        assertEquals("cases that differ from OpenCV", emptyList<String>(), wrong)
    }
}
