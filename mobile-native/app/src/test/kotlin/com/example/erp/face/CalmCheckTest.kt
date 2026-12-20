package com.example.erp.face

import android.media.AudioManager
import androidx.compose.foundation.layout.Column
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.example.erp.app.ErpTheme
import com.example.erp.app.SoundOff
import com.example.erp.core.Attendance
import com.example.erp.core.Palettes
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * b136 (MD 18 Dec: calm guidance): no red cross while the face is being read or checked, nor for a capture to take
 * again; it stays only for a real refusal of a live face. The "Sound is off" line shows when the phone's sound is off,
 * and is said once; with the sound on there is no line.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CalmCheckTest {
    @get:Rule
    val compose = createComposeRule()

    private fun card(check: Check) = compose.setContent {
        ErpTheme(Palettes.LIGHT) { Column { FaceCard(check, emptyList(), face = true, run = null, onAgain = {}, onDone = {}, cue = null, stepped = true) } }
    }

    @Test
    fun noCrossWhileTheFaceIsChecked() {
        card(Check(own = true, byName = false, team = null).apply { live = true; finished = true })
        compose.onNodeWithText("Checking").assertExists()
        compose.onNodeWithText("Checking the face.").assertExists()
        assertEquals(0, compose.onAllNodesWithText("✗").fetchSemanticsNodes().size)
    }

    @Test
    fun noCrossForACaptureToTakeAgain() {
        card(Check(own = true, byName = false, team = null).apply { live = false; finished = true; good = false; headline = "Take it again" })
        compose.onNodeWithText("Take it again").assertExists()
        assertEquals(0, compose.onAllNodesWithText("✗").fetchSemanticsNodes().size)
    }

    @Test
    fun theCrossStaysForARealRefusal() {
        card(Check(own = true, byName = false, team = null).apply { live = true; finished = true; good = false; headline = "Not accepted" })
        compose.onNodeWithText("✗").assertExists()
    }

    @Test
    fun theSoundOffLineShowsWithTheMediaVolumeAtZero() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
    }

    /** Review 2: on vibrate the voice is quiet, so the line shows even with the media volume up. */
    @Test
    fun theSoundOffLineShowsOnVibrate() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        audio.ringerMode = AudioManager.RINGER_MODE_VIBRATE
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
    }

    /** Review 6a: an accepted online check-in goes on by itself (no "Use this"); team marking keeps its button. */
    @Test
    fun useThisOnlyWithoutTheStep() {
        val accepted = { Check(own = false, byName = false, team = null).apply { live = true; finished = true; good = true; headline = "Live face"; photo = "data:image/jpeg;base64,AAAA" } }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Column {
                    FaceCard(accepted(), emptyList(), face = false, run = null, onAgain = {}, onDone = {}, cue = null, stepped = true)
                    FaceCard(accepted(), emptyList(), face = false, run = null, onAgain = {}, onDone = {}, cue = null, stepped = false)
                }
            }
        }
        assertEquals("only the card without the step", 1, compose.onAllNodesWithText("Use this").fetchSemanticsNodes().size)
    }

    @Test
    fun noSoundOffLineWithTheSoundOn() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        assertEquals(0, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
    }

    /** b136b: "Hear the name" on a phone set to vibrate shows the sound-off line instead of doing nothing. */
    @Test
    fun hearTheNameOnAQuietPhoneShowsTheSoundOffLine() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        audio.ringerMode = AudioManager.RINGER_MODE_VIBRATE
        var heard = 0
        var kept = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { HearTheName(hear = { heard++ }, keep = { kept++ }) } }
        assertEquals(0, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
        compose.onNodeWithText("Hear the name").performClick()
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
        assertEquals(1, heard)
        // The line sits below the buttons: "Keep" is still there and works.
        compose.onNodeWithText("Keep").assertIsDisplayed().performClick()
        assertEquals(1, kept)
    }

    /** b136b: the phone's sound is read again on each tap: sound back on, the next tap takes the line away. */
    @Test
    fun hearTheNameReadsTheSoundAgainOnEachTap() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        audio.ringerMode = AudioManager.RINGER_MODE_SILENT
        compose.setContent { ErpTheme(Palettes.LIGHT) { HearTheName(hear = {}, keep = {}) } }
        compose.onNodeWithText("Hear the name").performClick()
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        compose.onNodeWithText("Hear the name").performClick()
        assertEquals(0, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
    }
}
