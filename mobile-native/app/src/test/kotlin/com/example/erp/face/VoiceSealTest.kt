package com.example.erp.face

import com.example.erp.app.Session
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog

/**
 * b64: a sentence the voice keeps can say a worker's name, so it is sealed like every other store (L2), and a word
 * left out of the voice never reaches the phone's log (S3).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class VoiceSealTest {
    private val app = RuntimeEnvironment.getApplication()
    private val dir get() = File(app.filesDir, "voice").also { it.mkdirs() }
    private val samples = FloatArray(300) { it / 300f }
    private val clear = ByteBuffer.allocate(samples.size * 4).order(ByteOrder.LITTLE_ENDIAN).also { it.asFloatBuffer().put(samples) }.array()

    @Before
    fun open() {
        Store.wipe(app)
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun lock() = Session.lock()

    @Test
    fun aKeptSentenceIsSealedReadBackAndWipedWithTheFaces() {
        val file = File(dir, "a.f32")
        Kokoro.writeMade(file, samples)
        assertFalse("never the sound in the clear", file.readBytes().contentEquals(clear))
        assertArrayEquals(samples, Kokoro.readMade(file), 0f)
        Store.wipe(app)
        assertFalse("gone with every wipe of the face data", file.exists())
    }

    @Test
    fun lockedNothingIsKeptOrRead() {
        val file = File(dir, "b.f32")
        Kokoro.writeMade(file, samples)
        Session.lock()
        assertNull("unreadable while locked", Kokoro.readMade(file))
        assertTrue("kept for later", file.exists())
        val other = File(dir, "c.f32")
        Kokoro.writeMade(other, samples)
        assertFalse("not kept while locked: never in the clear", other.exists())
    }

    @Test
    fun anOtherKeyAClearOrAMovedFileIsDeleted() {
        val file = File(dir, "d.f32")
        Kokoro.writeMade(file, samples)
        val moved = File(dir, "e.f32").also { file.copyTo(it) }
        assertNull("the name is bound into the seal", Kokoro.readMade(moved))
        assertFalse(moved.exists())
        Session.lock()
        Session.open(ByteArray(32) { 8 }) // the key made anew
        assertNull(Kokoro.readMade(file))
        assertFalse("sealed with an erased key: deleted", file.exists())
        val old = File(dir, "f.f32").also { it.writeBytes(clear) } // kept in the clear by an older version
        assertNull(Kokoro.readMade(old))
        assertFalse(old.exists())
    }

    @Test
    fun aWordLeftOutIsCountedNeverNamed() {
        ShadowLog.clear()
        Kokoro(app).sounds("Recognised, Zyxwqa Pqrvb. Thank you.") // no dictionary loaded: every word is left out
        val logs = ShadowLog.getLogsForTag("Kokoro").map { it.msg }
        assertTrue(logs.toString(), logs.any { it.startsWith("5 word(s) not in the dictionary") })
        assertTrue("no word in the log", logs.none { it.contains("Zyxwqa") || it.contains("Pqrvb") })
    }
}
