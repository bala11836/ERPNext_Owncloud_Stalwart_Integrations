package com.example.erp.app

import android.content.Context
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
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

    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneBefore = oneAccount.get(null)

    @After
    fun restore() {
        oneAccount.set(null, oneBefore)
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        Account.wipeStepFault = {}
        Account.eraseReady = false
        note(false)
        Session.lock()
    }

    private fun named() = listOf(NAME, "a@example.com").sumOf { compose.onAllNodesWithText(it, substring = true).fetchSemanticsNodes().size }
    private fun pages() = compose.onAllNodesWithText(EraseWords.LEAD).fetchSemanticsNodes().size

    @Test
    fun theErasePageComesFirstAndOnlyInTheBlockedState() {
        // The account's own file cannot be cleared either (step 6), so the earlier person's name is still on the phone.
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "a@example.com").putString("name", NAME).commit()
        Account.wipeStepFault = { if (it == 3 || it == 6) error("still broken") }
        note(true)
        oneAccount.set(null, null)
        val screen = Robolectric.buildActivity(MainActivity::class.java).setup()
        compose.waitForIdle()
        assertEquals("due, but before the third failed start", 0, pages())
        assertEquals("the page before it names the person, so the look below can fail", 1, named())
        Account.eraseReady = true
        compose.waitForIdle()
        compose.onNodeWithText(EraseWords.LEAD).assertIsDisplayed()
        assertEquals("nothing of the earlier person", 0, named())
        compose.onAllNodes(hasClickAction()).assertCountEquals(1) // the one button, nothing else to tap
        compose.onNodeWithText(EraseWords.BUTTON).assertHasClickAction()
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

    private companion object {
        const val NAME = "Sample Person"
    }
}
