package com.example.erp.app

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P323: the app's own screen shows the erase page, before every other, only while a wipe is due and its third start failed. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class EraseRouteTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private fun note(due: Boolean) = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().putBoolean(Account.WIPE_STARTED, due).commit()

    @After
    fun restore() {
        Account.wipeStepFault = {}
        Account.eraseReady = false
        note(false)
        Session.lock()
    }

    private fun pages() = compose.onAllNodesWithText(EraseWords.LEAD).fetchSemanticsNodes().size

    @Test
    fun theErasePageComesFirstAndOnlyInTheBlockedState() {
        Account.wipeStepFault = { if (it == 3) error("still broken") }
        note(true)
        val screen = Robolectric.buildActivity(MainActivity::class.java).setup()
        compose.waitForIdle()
        assertEquals("due, but before the third failed start", 0, pages())
        Account.eraseReady = true
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.LEAD).assertIsDisplayed()
        Session.open(ByteArray(32)) // the lock's question answered on the blocked phone: still this page only
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.LEAD).assertIsDisplayed()
        screen.recreate()
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.LEAD).assertIsDisplayed()
        note(false) // no wipe due: gone, whatever the flag says
        screen.recreate()
        compose.waitForIdle()
        assertEquals(0, pages())
        screen.pause().stop().destroy()
    }
}
