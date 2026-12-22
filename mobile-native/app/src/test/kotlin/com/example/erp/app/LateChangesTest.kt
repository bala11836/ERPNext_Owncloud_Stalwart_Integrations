package com.example.erp.app

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.ClockMark
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Outbox
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SignedDecision
import com.example.erp.core.Told
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * An admin change the server refuses when it arrives late (core `SignedDecision` SD20 to SD22), in the outbox: sent again
 * only within the server's seconds; after that only `request_status` is asked, and the person is told which change was
 * not made, was made, or could not be checked. "Not made" only when that is certain.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class LateChangesTest {
    private companion object {
        const val T0 = 1_800_000_000_000L
        const val USER = "worker@example.com"
        const val QUESTION = "Block this person now: Worker One. Reason: lost the phone"
        const val NAMED = "Block this person now: Worker One"
        const val NOT_MADE = "Your change was not made: $NAMED. Do it again when there is a connection."
        const val UNKNOWN = "It could not be checked whether this was done: $NAMED. Open it and look. If it is not done, do it again."
        const val MADE = "The company system has your change: $NAMED. Open it to see how it is now."
        const val MINUTE = 60_000L
        fun status(state: String) = Reply.Answer(200, fields = mapOf("received" to "${state != "not_received"}", "state" to state, "keep_days" to "90"))
    }

    @get:Rule
    val compose = createComposeRule()
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private var clock = ClockMark(T0, 50_000, 3)
    private val asked = mutableListOf<Long>()

    /** The request ID of the change signed last ([signed] makes a new one: the app remembers the IDs that left). */
    private var id = ""

    private fun box(): OutboxStore = OutboxStore.of(app).also { it.user = { "a@example.com" }; it.phoneClock = { clock }; it.sendIn = { ms -> asked += ms } }

    /** A new process: only what the safe holds, and nothing in memory. */
    private fun newProcess(): OutboxStore {
        OutboxStoreTest.newStore()
        Session.lock()
        Session.open(ByteArray(32) { 7 })
        return box()
    }

    private fun later(ms: Long, boot: Int = clock.boot) { clock = ClockMark(clock.wallMs + ms, if (boot == clock.boot) clock.sinceBootMs + ms else ms, boot) }

    private class Server(val status: Reply, val change: Reply = Reply.Answer(200, fields = mapOf("code" to "done"))) : Transport {
        val calls = mutableListOf<String>()
        override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
            calls += method
            return if (method == Requests.STATUS) status else change
        }
        val sent get() = calls.count { it != Requests.STATUS }
    }

    private fun flush(server: Server) = box().flush(server, server, Tracer(), now = { clock.wallMs }, pause = {})

    /** The person's fingerprint for [QUESTION], the header made, and the first send's answer ([left]: it may have gone out whole). */
    private fun signed(left: Boolean, method: String = AdminLists.BLOCK, fields: Map<String, String?> = mapOf("user" to USER, "reason" to "lost the phone")) {
        id = java.util.UUID.randomUUID().toString()
        val args = fields + ("request_id" to id)
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        val header = DECISIONS.header(method, id, SignedDecision.body(args), "a@example.com", 0, null)!!
        DECISIONS.answered(id, Reply.NoConnection("x", sent = left))
        assertTrue(box().keepDecision(method, args, id, header))
    }

    @Before
    fun open() {
        SettingsInUse.windows = TestWindows.ALL
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        box().forget()
    }

    @After
    fun close() {
        box().forget()
        OutboxStoreTest.newStore()
        Session.lock()
    }

    @Test
    fun withinTheMinutes_itIsSentAgainOnce_andTheRunAfterThemIsAskedFor() {
        signed(left = true)
        assertEquals("2 minutes, not the kind's 24 hours", 2 * MINUTE, box().waiting.single().limitMs)
        assertEquals("a run right after the minutes", listOf(2 * MINUTE + 1_000), asked)
        later(MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals("asked first, then sent", listOf(Requests.STATUS, AdminLists.BLOCK), server.calls)
        assertEquals(Told(id, MADE, ok = true, AdminLists.BLOCK, USER), box().told.single())
        assertTrue(box().waiting.isEmpty())
    }

    @Test
    fun afterTheMinutes_neverSentAgain_aChangeThatNeverLeftThePhoneWasNotMade_alsoWithoutAConnection() {
        signed(left = false)
        later(2 * MINUTE)
        val server = Server(Reply.NoConnection("no signal"))
        flush(server)
        assertEquals("nothing sent, nothing to ask", emptyList<String>(), server.calls)
        assertEquals(Told(id, NOT_MADE, ok = false, AdminLists.BLOCK, USER), box().told.single())
        assertTrue(box().waiting.isEmpty())
        assertNull("done again under the same ID it is signed again", DECISIONS.made(id))
    }

    @Test
    fun afterTheMinutes_madeButItsAnswerWasLost_saysTheCompanySystemHasIt() {
        signed(left = true)
        later(2 * MINUTE)
        val server = Server(status("done"))
        flush(server)
        assertEquals("only asked", listOf(Requests.STATUS), server.calls)
        assertEquals(MADE, box().told.single().sentence)
    }

    @Test
    fun afterTheMinutes_notArrivedButItMayHaveLeft_couldNotBeChecked_andNotMadeOnlyOnceNothingCanStillRun() {
        signed(left = true)
        later(2 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals("never sent again", 0, server.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)

        box().dismiss(id)
        signed(left = true)
        later(17 * MINUTE)
        flush(server)
        assertEquals("the server's longest run is over", NOT_MADE, box().told.single().sentence)
        assertEquals(0, server.sent)
    }

    @Test
    fun afterTheMinutes_withoutAnAnswerToTheQuestion_itWaitsAndSaysSo_andPromisesNothing() {
        signed(left = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(box()) } }
        compose.onNodeWithText("$NAMED. ${SignedDecision.noAnswer()}").assertIsDisplayed()
        compose.runOnIdle { later(2 * MINUTE) }
        for (reply in listOf(Reply.NoConnection("no signal"), Reply.Answer(503), status("in_progress"))) {
            val server = Server(reply)
            flush(server)
            assertEquals("$reply", 0, server.sent)
            assertTrue("$reply", box().told.isEmpty())
            assertEquals(id, box().waiting.single().id)
        }
        compose.onNodeWithText("No answer came in time: $NAMED. The app checks whether it was done as soon as there is a connection.").assertIsDisplayed()
        compose.onNodeWithText("Saved on this phone", substring = true).assertDoesNotExist()
    }

    @Test
    fun aNewProcessAndARestart_neitherSendItAgainNorForgetIt() {
        signed(left = false)
        newProcess()
        later(2 * MINUTE)
        flush(Server(status("not_received")))
        assertEquals("the new process still knows that it never left", NOT_MADE, box().told.single().sentence)
        assertEquals("told once, kept until read", NOT_MADE, newProcess().told.single().sentence)

        box().dismiss(id)
        signed(left = true)
        newProcess()
        // Restarted at once: the time since boot says nothing any more, so it counts as over.
        later(5_000, boot = 4)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(0, server.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun aStopInTheMiddleOfTheSecondSend_isNeverCalledNotMade() {
        signed(left = false)
        later(MINUTE)
        // The second send leaves, and its answer is lost: from then on it may have been made.
        flush(Server(status("not_received"), change = Reply.NoConnection("timeout", sent = true)))
        assertFalse(box().waiting.single().unsent)
        newProcess()
        later(MINUTE)
        flush(Server(status("not_received")))
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun refusedAsTooLateOnTheSecondSend_certainOnlyWhenItNeverLeftBefore() {
        for (code in listOf("decision_too_old", "signature_expired")) for ((left, words) in listOf(false to NOT_MADE, true to UNKNOWN)) {
                signed(left)
            later(MINUTE)
            flush(Server(status("not_received"), change = Reply.Answer(417, fields = mapOf("code" to code))))
            assertEquals("$code $left", words, box().told.single().sentence)
            box().dismiss(id)
        }
    }

    @Test
    fun thePhonesWallClockMovedNeitherEndsNorLengthensTheMinutes() {
        signed(left = true)
        clock = clock.copy(wallMs = T0 + 24 * 60 * MINUTE)
        val first = Server(status("not_received"), change = Reply.Answer(503))
        flush(first)
        assertTrue("still in its minutes: sent again", first.sent > 0)
        assertTrue(box().told.isEmpty())
        clock = ClockMark(T0 - 24 * 60 * MINUTE, 50_000 + 2 * MINUTE, 3)
        val second = Server(status("not_received"))
        flush(second)
        assertEquals("over: never sent", 0, second.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun theMinutesRunFromTheFingerprint_notFromTheLostAnswer() {
        var since = 1_000L
        val made = Decisions(since = { since })
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        made.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        made.header(AdminLists.BLOCK, id, "{}", "a@example.com", 0, null)
        since += 45_000
        assertEquals(45_000L, made.ageMs(id))
        assertEquals(QUESTION, made.what(id))
        assertTrue(made.neverLeft(id))
        made.answered(id, Reply.Unsafe("cert"))
        made.answered(id, Reply.NoConnection("no signal"))
        assertTrue(made.neverLeft(id))
        made.answered(id, Reply.Answer(503))
        assertFalse("an answer came: it had left", made.neverLeft(id))
        // Told and done again under the same ID without a connection: the first send still counts.
        made.done(id)
        made.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        made.header(AdminLists.BLOCK, id, "{}", "a@example.com", 0, null)
        assertFalse(made.neverLeft(id))
    }

    @Test
    fun aDecisionThatMayArriveLate_isKeptAsBefore() {
        signed(left = true, method = OtherApprovals.DECIDE, fields = mapOf("doctype" to "Purchase Order", "name" to "PO-1"))
        val item = box().waiting.single()
        assertEquals(SignedDecision.RESEND_MS, item.limitMs)
        assertNull("its words are not kept", item.about)
        later(60 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(1, server.sent)
        assertEquals(SignedDecision.SENT, box().told.single().sentence)
        assertNull(box().told.single().method)
    }

    @Test
    fun theOpenButtonOpensThePersonOrTheSetting_andTheLineGoes() {
        signed(left = false)
        later(2 * MINUTE)
        flush(Server(Reply.NoConnection("no signal")))
        val opened = mutableListOf<Pair<Tool?, String?>>()
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { OutboxLines(box(), opens = { told -> changeTool(told.method, Tool.entries)?.let { tool -> { opened += tool to told.about } } }) }
        }
        compose.onNodeWithText(NOT_MADE).assertIsDisplayed()
        compose.onNodeWithText("Open").performClick()
        compose.waitForIdle()
        assertEquals(listOf<Pair<Tool?, String?>>(Tool.PEOPLE to USER), opened)
        compose.onNodeWithText(NOT_MADE).assertDoesNotExist()
        assertTrue(box().told.isEmpty())
        for (method in SignedDecision.NO_LATE - com.example.erp.core.SheetReview.METHOD) assertTrue(method, changeTool(method, Tool.entries) != null)
        assertEquals("no People on this server: the phone's page", Tool.PHONES, changeTool(AdminLists.BLOCK, listOf(Tool.PHONES)))
        assertNull(changeTool(AdminPhone.SETTING_SET, listOf(Tool.PHONES)))
    }

    @Test
    fun theNameIsOnlyInsideTheOpenApp_neverInTheTraceTheDiskOrTheOutboxesOwnWords() {
        signed(left = false)
        val tracer = Tracer()
        val server = Server(status("not_received"), change = Reply.Answer(503))
        box().flush(server, server, tracer, now = { clock.wallMs }, pause = {})
        assertFalse(tracer.find(id).toString(), tracer.find(id).toString().contains("Worker One"))
        val item = box().waiting.single()
        assertEquals("what the trace and the logs call it", SignedDecision.WHAT, item.what)
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).getString(OutboxStore.NAME, null)!!
        assertFalse("sealed", raw.contains("Worker One"))
        Session.lock()
        assertTrue("locked: nothing shown", box().waiting.isEmpty() && box().told.isEmpty())
        Session.open(ByteArray(32) { 7 })
        // The sign-out question, inside the open app, names it.
        assertEquals("Not sent yet, and erased by signing out: $NAMED.", unsentWords(box().waiting, list = true))
        assertEquals("1 saved on this phone not sent yet. Signing out erases them.", unsentWords(box().waiting, list = false))
        assertFalse(Outbox.line(1).contains("Worker One"))
    }

    @Test
    fun afterASignOut_nothingOfItIsLeft() {
        signed(left = true)
        assertEquals(1, box().forget())
        later(2 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(emptyList<String>(), server.calls)
        assertTrue(box().told.isEmpty())
    }
}
