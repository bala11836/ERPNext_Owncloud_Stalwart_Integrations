package com.example.erp.app

import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Away-day incidents (P173) against a pretend server: the list, a decision signed with the fingerprint and sent once
 * through the Saver with one request ID (the same after a lost answer), never for the person it concerns, refusals by
 * their code, no connection, every look.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class PresenceScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    @Volatile
    private var fingerprint = true

    @Volatile
    private var me = "hr@example.com"

    @Volatile
    private var list: Reply = Reply.Answer(
        200,
        fields = mapOf(
            "value" to """[{"name": "PI-1", "user": "worker@example.com", "employee": "Worker One", "site": "Site A", "day": "2026-12-02", "why": "absent",
                "state": "Open", "suspended": 0, "actions": 2, "decided_by": null, "decided_at": null, "decision_reason": null, "version": "v1"},
                {"name": "PI-2", "user": "hr@example.com", "employee": "HR One", "site": "Office", "day": "2026-12-02", "why": "on_leave",
                "state": "Open", "suspended": 0, "actions": 1, "decided_by": null, "decided_at": null, "decision_reason": null, "version": "v1"},
                {"name": "PI-3", "user": "other@example.com", "employee": "Worker Three", "site": "Site A", "day": "2026-12-01", "why": "absent",
                "state": "Suspended", "suspended": 1, "actions": 4, "decided_by": "hr@example.com", "decided_at": "2026-12-01 12:00:00", "decision_reason": "Signed in while absent.", "version": "v2"}]""",
        ),
    )

    private val reader = Transport { method, _, _ ->
        if (method == ServerAttendance.BOOTSTRAP) Reply.Answer(200, fields = mapOf("user" to me)) else list
    }
    private val writer = Transport { method, args, id -> sent += Sent(method, args, id); answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to "PI-1", "state" to "Cleared", "version" to "v3")) }
    private val server = ServerPresence(reader, writer, Tracer())

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) { PresenceScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun reason(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)

    private fun walk(palette: Palette) {
        show(palette)
        shown("Worker One")
        shown("Absent today, 2 Dec 2026, Site A.")
        shown("Key suspended")
        tap("Worker One")
        shown("Suspend the key with your fingerprint")
        shown("Clear: it was legitimate with your fingerprint")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test
    fun aDecisionIsSignedAndSentOnceWithItsReasonVersionAndRequestId() {
        show()
        tap("Worker One")
        reason("Worked from home, agreed by phone.")
        tap("Clear: it was legitimate")
        shown("Cleared. The rest of the day passes.")
        val one = sent.single()
        assertEquals(Presence.DECIDE, one.method)
        assertEquals("PI-1", one.args["name"])
        assertEquals("Clear", one.args["decision"])
        assertEquals("Worked from home, agreed by phone.", one.args["reason"])
        assertEquals("v1", one.args["version"])
        // The request ID is also the tracking number (X-Request-ID): one value (P157).
        assertEquals(one.id, one.args["request_id"])
        assertTrue(signed.single().startsWith("Clear: Worker One"))
    }

    @Test
    fun aLostAnswerIsSentAgainUnderTheSameRequestId() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        absent("The key is suspended.")
        tap("Suspend the key")
        shown("The key is suspended.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
    }

    @Test
    fun aShortReasonOrAMissedFingerprintSendsNothing() {
        show()
        tap("Worker One")
        reason("ok")
        tap("Clear: it was legitimate")
        shown("Give the reason in at least 5 characters.")
        assertEquals(0, signed.size)
        fingerprint = false
        reason(" and more")
        tap("Clear: it was legitimate")
        shown("Not recognised.")
        assertTrue(sent.isEmpty())
    }

    @Test
    fun neverForThePersonItConcerns() {
        show()
        tap("HR One")
        shown("This is about you. HR or the admin decides it.")
        absent("with your fingerprint")
    }

    @Test
    fun aSuspensionIsLiftedAndRefusalsSayWhy() {
        answers += Reply.Answer(417, fields = mapOf("code" to "decided"))
        show()
        tap("Worker Three")
        shown("Reason given: Signed in while absent.")
        absent("Suspend the key")
        reason("HR confirmed it was a mistake.")
        tap("Lift the suspension")
        shown("This incident is already decided. Refresh the list.")
        answers += Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        tap("Lift the suspension")
        shown("Decide this on your key phone.")
    }

    @Test
    fun noConnectionAndADamagedList() {
        list = Reply.NoConnection("timeout")
        show()
        shown(Why.NO_CONNECTION.sentence)
        list = Reply.Answer(200, fields = mapOf("value" to """[{"name": "PI-9"}]"""))
        tap("Try again")
        shown(Why.UNREADABLE.sentence)
        absent("No incidents.")
    }
}
