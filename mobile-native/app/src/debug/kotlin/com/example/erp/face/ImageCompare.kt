package com.example.erp.face

import android.graphics.Bitmap
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfDouble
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
        return listOf(quality()).joinToString("\n")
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
}
