package com.example.erp.face

import android.media.AudioManager
import androidx.compose.foundation.layout.Column
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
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
    fun theSoundOffLineShowsAndIsSaidOnce() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
        val said = mutableListOf<String>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff { said += it } } }
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
        compose.waitForIdle()
        assertEquals(listOf(Attendance.SOUND_OFF), said)
    }

    @Test
    fun noSoundOffLineWithTheSoundOn() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        assertEquals(0, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
    }
}
