package com.example.erp.app

import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SheetReview
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** b72: a whole sheet approved in one signed step (core `SheetReview`) against a pretend server, with made-up data. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class SheetScreenTest {
    @get:Rule
    val compose = createComposeRule()

    private class Call(val method: String, val args: Map<String, String?>)

    private val read = CopyOnWriteArrayList<Call>()
    private val sent = CopyOnWriteArrayList<Call>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private var held: ((Boolean, String?) -> Unit)? = null
    private var hold = false

    private val sites = """[{"name": "SITE-A", "label": "Site A", "supervisor": false, "approver": true, "verifier": false, "shift_now": null, "assets": [],
        "shifts": [{"name": "SHIFT-DAY", "label": "Day", "start": "08:00", "end": "20:00", "attendance_date": "2026-12-01"}]}]"""

    private fun row(name: String, worker: String, mine: Boolean, revision: Int = 2, extra: String = "") =
        """{"name": "$name", "employee_name": "$worker", "attendance_date": "2026-12-01", "shift": "SHIFT-DAY", "attendance_status": "Present",
            "revision": $revision, "can_review": $mine$extra}"""

    private val sheet = "[" + listOf(row("FAE-1", "Worker One", true), row("FAE-2", "Worker Two", true, 5, """, "verification_flagged": 1"""), row("FAE-3", "Worker Three", false)).joinToString(",") + "]"

    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("sites" to sites))
            SheetReview.APPROVALS -> Reply.Answer(200, fields = mapOf("value" to sheet))
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("results" to "[]", "request_id" to args["request_id"]))
    }

    private fun results(vararg rows: String) = Reply.Answer(200, fields = mapOf("results" to rows.joinToString(",", "[", "]"), "request_id" to "x"))

    private fun show() {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                SheetPage(server, { what, done -> signed += what; if (hold) held = done else done(true, null) }, onBack = {}, onDecided = {})
            }
        }
        waitFor("I have looked at every entry above")
    }

    private fun waitFor(text: String) = compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun approveAll() {
        tap("I have looked at every entry above")
        tap("Approve all 2 with your fingerprint")
    }

    @Test
    fun allDoneSendsOnlyMineWithRevisionsAndOneRequestId() {
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        shown("2 to approve. 1 you cannot decide here; they are left out.")
        shown("Flagged by the engineer.")
        approveAll()
        waitFor("2 approved.")
        assertEquals(listOf("Approve 2 attendance entries: Site A"), signed)
        val call = sent.single()
        assertEquals(SheetReview.METHOD, call.method)
        assertEquals("""[{"name":"FAE-1","revision":2},{"name":"FAE-2","revision":5}]""", call.args["names"])
        assertEquals("Approve", call.args["decision"])
        assertTrue(call.args["request_id"].orEmpty().length >= 16)
        assertEquals("SITE-A", read.first { it.method == SheetReview.APPROVALS }.args["site"])
    }

    @Test
    fun partialSaysWhichWereDoneAndWhyTheOthersWereNot() {
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done"}""",
            """{"name": "FAE-2", "ok": false, "code": "refused", "rule": "attendance_exists", "error": "Attendance exists."}""",
        )
        show()
        approveAll()
        waitFor("1 approved. 1 not approved: see why below.")
        shown("HR attendance for this worker, day and shift already exists.")
        shown("Approved.")
    }

    @Test
    fun refusalCodesOnTheScreenFollowTheCodeNotTheSentence() {
        answers += results(
            """{"name": "FAE-1", "ok": false, "code": "changed", "rule": "changed", "error": "Approved."}""",
            """{"name": "FAE-2", "ok": false, "code": "not_allowed", "error": "Approved."}""",
        )
        show()
        approveAll()
        waitFor("2 not approved: see why below.")
        shown("This changed after you opened it.")
        shown("You may not decide this one.")
        assertEquals(0, compose.onAllNodesWithText("Approved.").fetchSemanticsNodes().size)
    }

    @Test
    fun offlineNothingIsSentAndItSaysSo() {
        answers += Reply.NoConnection("no signal")
        show()
        approveAll()
        waitFor("No connection. Nothing was sent.")
        // Never queued: one try, nothing kept to send later.
        assertEquals(1, sent.size)
    }

    @Test
    fun aLostAnswerIsSentAgainWithTheSameRequestId() {
        answers += Reply.NoConnection("lost", sent = true)
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done"}""", """{"name": "FAE-2", "ok": true, "code": "done"}""")
        show()
        approveAll()
        waitFor("Try again")
        tap("Try again")
        waitFor("2 approved.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
    }

    @Test
    fun aDoubleTapSignsAndSendsOnce() {
        hold = true
        show()
        tap("I have looked at every entry above")
        tap("Approve all 2 with your fingerprint")
        tap("Approve all 2 with your fingerprint")
        compose.waitForIdle()
        assertEquals(1, signed.size)
        compose.runOnIdle { held!!(true, null) }
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        compose.waitForIdle()
        assertEquals(1, sent.size)
        assertFalse(compose.onAllNodesWithText("Approve all 2 with your fingerprint").fetchSemanticsNodes().isNotEmpty())
    }
}
