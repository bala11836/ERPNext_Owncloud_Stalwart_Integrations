package com.example.erp.app

import android.media.AudioManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowMediaPlayer

/** The own check-in's voice without the face files: which sound belongs to which sentence, and when it is said. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CheckInVoiceTest {
    private val app = RuntimeEnvironment.getApplication()
    private val audio = app.getSystemService(AudioManager::class.java)

    @Before
    fun sounds() {
        ShadowMediaPlayer.setMediaInfoProvider { ShadowMediaPlayer.MediaInfo(1_500, 0) }
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
    }

    /** Each sound names its own sentence (its TITLE), so none can be swapped; together they stay small. */
    @Test
    fun everySentenceHasItsOwnSound() {
        val all = STEP_SOUNDS + HINT_SOUNDS
        assertEquals(15, all.size)
        assertEquals("one sound each", all.size, all.values.toSet().size)
        var bytes = 0
        for ((sentence, sound) in all) {
            val file = app.resources.openRawResource(sound).use { it.readBytes() }
            bytes += file.size
            val text = String(file, Charsets.ISO_8859_1)
            assertTrue(sentence, text.startsWith("OggS"))
            // The tag's length comes before it, so "Blink once." is never found inside "Once more. Blink once.".
            val tag = "TITLE=$sentence"
            assertTrue(sentence, text.contains(tag.length.toChar() + "\u0000\u0000\u0000" + tag))
        }
        assertTrue("$bytes bytes", bytes < 1_000_000)
    }

    @Test
    fun aStepIsSaidAtOnceAndAgainAfterEightSeconds() {
        val turns = SpokenTurns()
        assertFalse(turns.due("Hold still.", 0))
        assertTrue(turns.due("Blink once.", 100))
        assertFalse(turns.due("Blink once.", 8_000))
        assertTrue(turns.due("Blink once.", 8_100))
        // Seen and lost again at once: not said over and over; another step is said at once.
        assertFalse(turns.due("Step seen. Hold still.", 8_200))
        assertFalse(turns.due("Blink once.", 8_300))
        assertTrue(turns.due("Once more. Blink once.", 8_400))
    }

    @Test
    fun aHintIsSaidOnlyOnceItLasts() {
        val turns = SpokenTurns()
        assertFalse(turns.due("More light, please.", 1_000))
        assertFalse(turns.due("More light, please.", 3_900))
        assertTrue(turns.due("More light, please.", 4_000))
        assertFalse(turns.due("More light, please.", 7_400))
        assertTrue(turns.due("More light, please.", 7_500))
        // Hints that come and go are not said.
        for (i in 0 until 40) assertFalse(turns.due(if (i % 2 == 0) "Come a little closer." else "Move back a little.", 9_000L + i * 500))
    }

    @Test
    fun oneSentenceAtATimeAndNothingAtMediaVolumeZero() {
        val voice = CheckInVoice(app)
        voice.shown("Hold still.", 0)
        assertNull("only shown", voice.player)
        voice.shown("Blink once.", 0)
        val first = voice.player
        assertNotNull(first)
        assertTrue(first!!.isPlaying)
        voice.shown("Once more. Blink once.", 500)
        assertTrue("a newer sentence stops the older", voice.player !== first)
        voice.stop()
        assertNull(voice.player)
        // P381: silent and vibrate do not keep it quiet.
        for (mode in listOf(AudioManager.RINGER_MODE_SILENT, AudioManager.RINGER_MODE_VIBRATE)) {
            audio.ringerMode = mode
            voice.shown(if (mode == AudioManager.RINGER_MODE_SILENT) "Blink once." else "Once more. Blink once.", 600)
            assertTrue("ringer $mode", voice.player!!.isPlaying)
        }
        voice.stop()
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
        voice.shown("Turn your head to your left.", 1_000)
        assertNull("media volume 0: silent", voice.player)
        assertEquals("the phone's volume is never changed", 0, audio.getStreamVolume(AudioManager.STREAM_MUSIC))
    }
}
