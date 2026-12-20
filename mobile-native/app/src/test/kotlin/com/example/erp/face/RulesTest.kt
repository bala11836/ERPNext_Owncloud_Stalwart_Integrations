package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

/** Every row of the path table on the PC, with the real stranger numbers the phone uses (no pictures). */
class RulesTest {
    // The strangers are not in this repository: they come from a models folder, passed by app/build.gradle.kts
    // (-PerpFaceModelsForTests=<folder>, else a field build's erpFaceModels). Not set: the test is skipped, and says so
    // (plan of 1 Dec). Set: the file must be there and be the pinned one, or the test fails (P309).
    private fun strangers(): Array<FloatArray> {
        val dir = System.getProperty("erpFaceModelsForTests").orEmpty()
        assumeTrue("SKIPPED: the face models folder is not set (run with -PerpFaceModelsForTests=<folder>); the 82 rule cases did not run", dir.isNotEmpty())
        val file = File(dir, "strangers.bin")
        assertTrue("strangers.bin is not in the face models folder $dir; the 82 rule cases cannot run", file.isFile)
        val bytes = file.readBytes()
        val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        assertEquals("strangers.bin in $dir is not the pinned file", STRANGERS_SHA256, sha)
        val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        val n = b.int
        val da = b.int
        val skip = 4 * b.int
        return Array(n) {
            b.get(); b.get(); b.short
            FloatArray(da) { b.float }.also { b.position(b.position() + skip) }
        }
    }

    @Test fun everyPath() {
        val cases = RulesCheck.run(strangers())
        for (c in cases) println((if (c.ok) "ok    " else "FAIL  ") + c.name + (if (c.ok) "" else ": " + c.detail))
        assertTrue(RulesCheck.summary(cases), cases.all { it.ok })
    }

    private companion object {
        // The only model file this test reads (the AuraFace numbers of the strangers; no pictures). Pinned from the
        // models folder's list of SHA-256 sums; a new strangers file needs a new pin here.
        const val STRANGERS_SHA256 = "5cab33954d3a87d39c30716c4b8bc745989fa102e9584d06d052982bca7c1f32"
    }
}
