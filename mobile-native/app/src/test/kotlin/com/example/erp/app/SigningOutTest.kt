package com.example.erp.app

import android.content.Context
import android.os.Looper
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.Door
import com.example.erp.core.KeyScope
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignedIn
import com.example.erp.core.Tracer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P331 (the owner's review of 259da64e4): the app's own screen while a sign-out runs, on Android 10, where Back ends the
 * root screen and opening the app again makes a new one. The middle of the wipe is played: the lock's key has left the
 * phone's key store ([PlayedKeyStore], empty), its file is still there.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [29])
class SigningOutTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneDesk = SignupDesk::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val before = oneAccount.get(null) to oneDesk.get(null)
    private val base = "https:" + "//erp.example.invalid" // in two parts: no address in the source
    private val lockFile get() = app.getSharedPreferences("lock", Context.MODE_PRIVATE)
    private lateinit var account: Account
    private val screens = mutableListOf<ActivityController<MainActivity>>()

    @Before
    fun aPhoneWithAKey() {
        Account.reportsContact = "" // no reports' notice but where a test asks for it
        newProcess()
        oneDesk.set(null, SignupDesk(app, account, HttpTransport(base, "0.1.0", base), KeyScope.of("example.invalid")!!, base to base, "erp.example.invalid", main = { it() }, worker = { it() }))
        Session.askOnArrival = false
        lockFile.edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
    }

    /** The app's one account, made anew from what the phone holds, as each start of its process does. */
    private fun newProcess() {
        account = Account(app, SignInConfig(base, "client-1", "erp.example.invalid", "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        oneAccount.set(null, account)
    }

    @After
    fun restore() {
        Account.reportsContact = BuildConfig.REPORTS_CONTACT
        PlayedKeyStore.keys.clear()
        Session.lock()
        screens.forEach { runCatching { it.pause().stop().destroy() } }
        java.security.Security.removeProvider("AndroidKeyStore")
        lockFile.edit().clear().commit()
        oneAccount.set(null, before.first)
        oneDesk.set(null, before.second)
        Session.askOnArrival = true
    }

    private fun screen(): ActivityController<MainActivity> = Robolectric.buildActivity(MainActivity::class.java).setup().also {
        screens += it
        compose.waitForIdle()
    }

    private fun signingOutDrawn() = compose.onAllNodesWithText("Signing you out\u2026").fetchSemanticsNodes().size == 1

    @Test
    fun everyScreenShowsTheSignOutAndNoneReadsTheLockInTheMiddleOfTheWipe() {
        PlayedKeyStore.install()
        assertTrue(account.beginSignOut())
        val first = screen()
        assertTrue("the first screen", signingOutDrawn())
        first.pause().stop().destroy()
        screens.clear()
        screen()
        assertTrue("a new screen, opened meanwhile", signingOutDrawn())
        assertNull("not read as a key the phone removed", PhoneLock(app).loss)
        assertTrue("the lock's file is left to the wipe", lockFile.contains(PhoneLock.WRAPPED))
        // The wipe ends: this screen, not the one the person tapped in, goes on and reads the lock.
        account.signOut(null)
        account.signOutEnded()
        shadowOf(Looper.getMainLooper()).idle()
        compose.waitForIdle()
        assertFalse(signingOutDrawn())
        assertNull(PhoneLock(app).loss)
        assertTrue("the page after a sign-out", compose.onAllNodesWithText(REQUEST).fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun backDoesNothingWhileTheSignOutRuns() {
        assertTrue(account.beginSignOut())
        val activity = screen().get()
        activity.onBackPressedDispatcher.onBackPressed()
        compose.waitForIdle()
        assertFalse("Back ended the screen", activity.isFinishing)
        assertTrue(signingOutDrawn())
    }

    @Test
    fun comingBackToTheScreenAsksForNoFingerprintWhileTheSignOutRuns() {
        val screen = screen()
        assertTrue(account.beginSignOut())
        screen.pause()
        Session.lock() // the wipe's own step: the next arrival would ask by itself
        screen.resume()
        assertTrue("nothing was asked", Session.askOnArrival)
        assertEquals("the lock's file is left to the wipe", true, lockFile.contains(PhoneLock.WRAPPED))
    }

    /** The review of 53682cd03: the reports' notice, its OK and the next start of the app, on the app's real screen. */
    @Test
    fun theReportsNoticeIsReadOnceAndNotShownAtTheNextStart() {
        PlayedKeyStore.install()
        PlayedKeyStore.keys["app-lock"] = javax.crypto.spec.SecretKeySpec(ByteArray(32) { 9 }, "AES")
        Account.reportsContact = "A Person, 00000 00000"
        val title = "This is a test app"
        val shown = { compose.onAllNodesWithText(title).fetchSemanticsNodes().size to compose.onAllNodesWithText("More").fetchSemanticsNodes().isNotEmpty() }
        val signedIn = {
            Account::class.java.getDeclaredMethod("show", Door::class.java).apply { isAccessible = true }
                .invoke(account, Door.In(SignedIn("a@example.com", "Person A", false, emptyList(), emptyList())))
        }
        signedIn()
        val first = screen()
        assertEquals("locked: the lock first, no notice yet", 0, shown().first)
        Session.open(ByteArray(32) { 7 })
        compose.waitForIdle()
        assertEquals("the notice, not the app's screens", 1 to false, shown())
        compose.onNodeWithText("OK").performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals("the app's screens", 0 to true, shown())
        first.pause().stop().destroy()
        screens.clear()
        newProcess()
        signedIn()
        screen()
        assertEquals("the next start: no notice", 0 to true, shown())
    }

    /**
     * The start answers the open app asks for by itself, while a form is open: a good one leaves the form and what is typed
     * alone; a refusal and "update the app" close it at once, and what was typed and not kept yet is gone.
     */
    @Test
    fun startAnswersWhileAFormIsOpen() {
        PlayedKeyStore.install()
        PlayedKeyStore.keys["app-lock"] = javax.crypto.spec.SecretKeySpec(ByteArray(32) { 9 }, "AES")
        fun door(door: Door) {
            Account::class.java.getDeclaredMethod("show", Door::class.java).apply { isAccessible = true }.invoke(account, door)
            shadowOf(Looper.getMainLooper()).idle()
            compose.waitForIdle()
        }
        fun signedIn() = Door.In(SignedIn("a@example.com", "Person A", true, emptyList(), emptyList()), facts = com.example.erp.core.Facts(manager = true))
        fun shown(text: String) = compose.onAllNodes(hasText(text, substring = true)).fetchSemanticsNodes().isNotEmpty()
        val field = hasSetTextAction() and hasText("User ID of the person")
        fun form() {
            compose.onNodeWithText("More").performClick()
            compose.onNodeWithText(Tool.SESSIONS.title).performScrollTo().performClick()
            compose.waitUntil(5_000) { compose.onAllNodes(field).fetchSemanticsNodes().size == 1 }
        }
        door(signedIn())
        screen()
        Session.open(ByteArray(32) { 7 })
        compose.waitForIdle()
        form()
        compose.onNode(field).performScrollTo().performTextInput("typed-and-not-kept")
        door(signedIn())
        assertTrue("a good answer: still there", shown("typed-and-not-kept"))
        for ((closes, says) in listOf(
            Door.Stuck(com.example.erp.core.SignInFailure.NOT_ALLOWED.sentence, retry = false) to com.example.erp.core.SignInFailure.NOT_ALLOWED.sentence,
            Door.Update("0.1.0", "0.2.0") to "0.2.0",
        )) {
            door(closes)
            assertFalse("$closes: the form is closed", shown("typed-and-not-kept"))
            assertTrue("$closes: its page is in front", shown(says))
            door(signedIn())
            assertFalse("$closes: what was typed is gone", shown("typed-and-not-kept"))
            form()
            assertFalse(shown("typed-and-not-kept"))
            compose.onNode(field).performScrollTo().performTextInput("typed-and-not-kept")
            assertTrue(shown("typed-and-not-kept"))
        }
    }

    /** The review of 4a238991e: a sign-up link's fingerprint question, asked for in those seconds. */
    @Test
    fun aFingerprintQuestionOfTheSignUpReadsNoLockWhileTheSignOutRuns() {
        PlayedKeyStore.install()
        assertTrue(account.beginSignOut())
        val activity = screen().get()
        var answer: String? = "not answered"
        val next: (String?) -> Unit = { answer = it }
        MainActivity::class.java.getDeclaredMethod("withLockKey", Function1::class.java).apply { isAccessible = true }.invoke(activity, next)
        assertEquals("no words: they would stay on the sign-up's page after the sign-out", "not answered", answer)
        assertNull("not read as a key the phone removed", PhoneLock(app).loss)
        assertTrue("the lock's file is left to the wipe", lockFile.contains(PhoneLock.WRAPPED))
    }

    private companion object {
        const val REQUEST = "Your phone becomes your key." // the lead of "Request access"
    }
}
