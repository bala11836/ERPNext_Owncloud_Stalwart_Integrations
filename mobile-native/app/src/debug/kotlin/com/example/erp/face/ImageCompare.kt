package com.example.erp.face

import android.graphics.Bitmap
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfDouble
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.dnn.Dnn
import org.opencv.imgproc.Imgproc
import kotlin.math.abs
import kotlin.math.max

/**
 * Test builds only: each of the face's image steps rewritten in Kotlin (FaceImage) against this phone's own OpenCV,
 * the way the old code called it, on the synthetic pictures of FasSynthetic (the same cases as the computer test).
 * The phone's OpenCV build carries extensions of its own (carotene, KleidiCV) that the PC's does not, so this is
 * where a difference between the two would show.
 */
internal object ImageCompare {
    fun run(): String {
        check(OpenCVLoader.initLocal()) { "OpenCV did not load" }
        return listOf(quality(), warp()).joinToString("\n")
    }

    private fun bitmap(argb: IntArray, w: Int, h: Int) = Bitmap.createBitmap(argb, w, h, Bitmap.Config.ARGB_8888)

    private fun gap(a: Double, b: Double) = abs(a - b) / max(1.0, abs(b))

    /** quality(): grey bytes, brightness and sharpness. */
    private fun quality(): String {
        var greyDiffer = 0
        var worst = 0.0
        for (i in 0 until 300) {
            val (seed, h) = FasSynthetic.qualityCase(i)
            val argb = FasSynthetic.picture(seed, 160, h)
            val rgba = Mat()
            Utils.bitmapToMat(bitmap(argb, 160, h), rgba)
            val grey = Mat()
            Imgproc.cvtColor(rgba, grey, Imgproc.COLOR_RGBA2GRAY)
            val lap = Mat()
            Imgproc.Laplacian(grey, lap, CvType.CV_64F)
            val mean = MatOfDouble()
            val sd = MatOfDouble()
            Core.meanStdDev(lap, mean, sd)
            val theirs = ByteArray(160 * h).also { grey.get(0, 0, it) }
            if (!theirs.contentEquals(FaceImage.grey(argb))) greyDiffer++
            val (b, s) = FaceImage.quality(argb, 160, h)
            worst = maxOf(worst, gap(b, Core.mean(grey).`val`[0]), gap(s, sd.toArray()[0].let { it * it }))
            listOf(rgba, grey, lap, mean, sd).forEach { it.release() }
        }
        return "Sharpness and brightness, 300 pictures: grey differs in $greyDiffer, largest difference ${"%.3g".format(worst)}"
    }

    /** arcCrop()'s warpAffine and auraEmbed()'s blob, on matrices like the PC test's: whole numbers of 1/2^20. */
    private fun warp(): String {
        var bytesDiffer = 0
        var floatsDiffer = 0
        for (i in 0 until 100) {
            val c = FasSynthetic.case(i) // a frame size and picture of the MiniFASNet cases; its face box gives the turn
            val argb = FasSynthetic.picture(c.seed, c.width, c.height)
            val s = 112.0 / (40 + FasSynthetic.r(i, 32) % 560)
            val t = (FasSynthetic.r(i, 33) % 1601 - 800) / 1000.0
            val one = (1 shl 20).toDouble()
            val a = Math.round(s * Math.cos(t) * one) / one
            val b = Math.round(s * Math.sin(t) * one) / one
            val m = doubleArrayOf(a, -b, 56 - (a * c.box[0] - b * c.box[1]), b, a, 56 - (b * c.box[0] + a * c.box[1]))
            val rgba = Mat()
            Utils.bitmapToMat(bitmap(argb, c.width, c.height), rgba)
            val bgr = Mat()
            Imgproc.cvtColor(rgba, bgr, Imgproc.COLOR_RGBA2BGR)
            val mat = Mat(2, 3, CvType.CV_64F).apply { put(0, 0, *m) }
            val out = Mat()
            Imgproc.warpAffine(bgr, out, mat, Size(112.0, 112.0), Imgproc.INTER_LINEAR)
            val theirs = ByteArray(112 * 112 * 3).also { out.get(0, 0, it) }
            val mine = FaceImage.warp(argb, c.width, c.height, m)
            bytesDiffer += mine.indices.count { mine[it] != theirs[it] }
            val blob = Dnn.blobFromImage(out, 1 / 127.5, Size(112.0, 112.0), Scalar(127.5, 127.5, 127.5), true, false)
            val floats = FloatArray(3 * 112 * 112).also { blob.get(intArrayOf(0, 0, 0, 0), it) }
            val ours = FaceImage.auraBlob(theirs)
            floatsDiffer += floats.indices.count { floats[it] != ours[it] }
            listOf(rgba, bgr, mat, out, blob).forEach { it.release() }
        }
        return "Face line-up, 100 frames: $bytesDiffer bytes differ from this phone's warpAffine, $floatsDiffer floats from its blob"
    }
}
