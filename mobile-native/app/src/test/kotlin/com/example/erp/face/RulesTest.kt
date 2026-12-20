package com.example.erp.face

import com.example.erp.app.SettingsInUse
import com.example.erp.core.AppSettings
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

    /** P310: the face engine's numbers are the server's settings (bootstrap `settings`); today's values until they arrive. */
    @Test fun theEngineReadsTheServersSettings() {
        val before = SettingsInUse.now
        val aura = FloatArray(4) { 0.5f }
        val fails = listOf(0L, 3_600_000L, 7_200_000L).map { Failure("asha", aura, it) }
        try {
            SettingsInUse.now = AppSettings.DEFAULTS
            assertTrue(Rules.reregistrationOpen(fails))
            assertEquals(listOf(0.45, 0.05, 0.45), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(3L, 7L, 3_600_000L, 600_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            SettingsInUse.now = AppSettings.parse(mapOf("match_line" to 0.5, "match_margin" to 0.1, "reregistration_attempts" to 4,
                "reregistration_days" to 14, "reregistration_min_hours" to 2, "attempt_window_minutes" to 15)).settings
            assertEquals(listOf(0.5, 0.1, 0.5), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(4L, 14L, 7_200_000L, 900_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            // Three attempts an hour apart no longer open re-registration when the server asks for four.
            assertFalse(Rules.reregistrationOpen(fails))
        } finally {
            SettingsInUse.now = before
        }
    }

    @Test fun everyPath() {
        val cases = RulesCheck.run(strangers())
        for (c in cases) println((if (c.ok) "ok    " else "FAIL  ") + c.name + (if (c.ok) "" else ": " + c.detail))
        assertTrue(RulesCheck.summary(cases), cases.all { it.ok })
    }
}
