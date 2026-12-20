package com.example.erp.face

import com.example.erp.core.FaceLimits
import com.example.erp.core.FaceNumbers
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Every row of the path table on the PC, with the real stranger numbers the phone uses (no pictures). */
class RulesTest {
    // The strangers are not in this repository: they come from the models folder (erpFaceModels), passed by
    // app/build.gradle.kts. Without it the test is skipped, and says so (plan of 1 Dec).
    private fun strangers(): Array<FloatArray> {
        val dir = System.getProperty("erpFaceModels").orEmpty()
        assumeTrue("SKIPPED: the face models folder is not set (run with -PerpFaceModels=<folder>); the 82 rule cases did not run", dir.isNotEmpty())
        val file = File(dir, "strangers.bin")
        assumeTrue("SKIPPED: strangers.bin is not in the face models folder; the 82 rule cases did not run", file.isFile)
        val b = ByteBuffer.wrap(file.readBytes()).order(ByteOrder.LITTLE_ENDIAN)
        val n = b.int
        val da = b.int
        val skip = 4 * b.int
        return Array(n) {
            b.get(); b.get(); b.short
            FloatArray(da) { b.float }.also { b.position(b.position() + skip) }
        }
    }

    /** P310: the face engine's numbers come from the stored face download (core FaceNumbers); the fixed values until one is stored. */
    @Test fun theEngineReadsTheStoredFaceNumbers() {
        val aura = FloatArray(4) { 0.5f }
        val fails = listOf(0L, 3_600_000L, 7_200_000L).map { Failure("asha", aura, it) }
        try {
            FaceNumbers.stored = null
            assertTrue(Rules.reregistrationOpen(fails))
            assertEquals(listOf(0.45, 0.05, 0.45), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(3L, 7L, 3_600_000L, 600_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            FaceNumbers.stored = FaceLimits(0.5, 0.1, 0.25, 0.8, 0.3, 4, 5, 2, 15, 5, 5, 3, 2, 7, 120, 120)
            assertEquals(listOf(0.5, 0.1, 0.5), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(4L, 5L, 7_200_000L, 900_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            // Three attempts an hour apart no longer open re-registration when the server asks for four.
            assertFalse(Rules.reregistrationOpen(fails))
        } finally {
            FaceNumbers.stored = null
        }
    }

    @Test fun everyPath() {
        val cases = RulesCheck.run(strangers())
        for (c in cases) println((if (c.ok) "ok    " else "FAIL  ") + c.name + (if (c.ok) "" else ": " + c.detail))
        assertTrue(RulesCheck.summary(cases), cases.all { it.ok })
    }
}
