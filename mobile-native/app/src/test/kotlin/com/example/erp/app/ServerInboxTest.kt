package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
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
import com.example.erp.core.About
import com.example.erp.core.Approvals
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Slot
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The real Inbox of a real build against a pretend server (plan `inbox-plan.md`; rows of the path table in core
 * `Approvals`): an alert's tap opens that item's detail, the decision is signed with the fingerprint and sent once
 * with one request ID, a lost answer is resent with the same ID, and every kind the server cannot open offers the web.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerInboxTest {
    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val approve = "0123456789abcdef0123456789abcdef"
    private val verify = "11111111111111111111111111111111"
    private val payment = "22222222222222222222222222222222"
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true
    private var webOpened = 0

    private class Call(val method: String, val args: Map<String, String?>)

    private val read = mutableListOf<Call>()
    private val sent = mutableListOf<Call>()
    private val answers = ArrayDeque<Reply>()
    private var listReply: Reply? = null

    private fun row(mark: String, reason: String, doctype: String, name: String, about: String) =
        """{"mark": "$mark", "reason": "$reason", "about": "$about", "doctype": "$doctype", "docname": "$name", "waiting_since": "2026-12-01 08:00:00", "deadline": null}"""

    private val items = "[" + listOf(
        row(approve, "approval", Approvals.ATTENDANCE, "FAE-2", "attendance"),
        row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance"),
        row(payment, "approval", "Payment Entry", "ACC-PAY-0001", "payment"),
    ).joinToString(",") + "]"

    private fun entry(name: String, worker: String, review: Boolean, verifies: Boolean, revision: Int = 3) = Reply.Answer(
        200,
        fields = mapOf(
            "name" to name, "employee_name" to worker, "site" to "SITE-A", "attendance_date" to "2026-12-01", "shift" to "SHIFT-DAY",
            "attendance_status" to "Present", "state" to if (verifies) "Pending Verification" else "Submitted", "revision" to "$revision",
            "can_review" to "$review", "can_verify" to "$verifies", "check_in_time" to "2026-12-01 08:52:00",
        ),
    )

    private var revision = 3

    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            Approvals.WAITING -> listReply ?: Reply.Answer(200, fields = mapOf("items" to items, "count" to "3"))
            Approvals.ENTRY -> when (args["name"]) {
                "FAE-2" -> entry("FAE-2", "Worker Two", review = true, verifies = false, revision = revision)
                "FAE-3" -> entry("FAE-3", "Worker Three", review = false, verifies = true)
                else -> Reply.Answer(404)
            }
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        answers.removeFirstOrNull() ?: Reply.Answer(200, fields = mapOf("name" to args["name"], "state" to "Approved"))
    }

    private var goTo by mutableStateOf<Place?>(null)
    private var goItem by mutableStateOf<InboxJump?>(null)

    private fun show(signedIn: Boolean = true) {
        val server = ServerInbox(reader, writer, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, inbox = if (signedIn) server else null),
                    { what, done -> signed += what; done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. 4 tries left.") },
                    AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {},
                    goTo = goTo, goItem = goItem, onWent = { goTo = null; goItem = null }, onOpenWeb = { webOpened++ },
                )
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(5_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()

    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    /** The ring page's "Open" (and the banner and the list entry): the app opens on Inbox with the alert's mark. */
    private fun tapAlert(mark: String, about: About? = About.ATTENDANCE) {
        goTo = Place.INBOX
        goItem = InboxJump(mark, about = about)
        compose.waitForIdle()
    }

    private fun waitSent(n: Int) = compose.waitUntil(5_000) { sent.size >= n }

    @Test
    fun aRealBuildHasInboxOnlyWhenSignedIn() {
        show(signedIn = false)
        assertEquals(0, compose.onAllNodes(hasText("Inbox") and hasClickAction()).fetchSemanticsNodes().size)
        // A tapped alert without a sign-in says where to go, never a stand-in.
        tapAlert(approve)
        shown(WEB_FOR_NOW)
        absent("(stand-in)")
    }

    @Test
    fun w4_b1_f1_f2_a1_anAlertOpensThatItemsDetailAndTheDecisionIsSignedAndSentOnce() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        shown("Attendance to approve")
        shown("In: 08:52")
        // Nothing is signed or sent by opening it; Approve waits until the person says they looked.
        assertEquals(emptyList<String>(), signed)
        assertEquals(0, compose.onAllNodes(hasText("Approve with your fingerprint") and hasClickAction()).fetchSemanticsNodes().size)
        absent("Verify")
        reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Approved.")
        assertEquals(listOf("Approve attendance: Worker Two, 1 Dec 2026, SHIFT-DAY"), signed)
        val call = sent.single()
        assertEquals(Approvals.REVIEW, call.method)
        assertEquals("FAE-2", call.args["name"])
        assertEquals("Approve", call.args["decision"])
        assertEquals("3", call.args["revision"])
        assertTrue((call.args["request_id"]?.length ?: 0) in 16..80)
        assertNull(call.args["remarks"])
        // The list is read again: what was decided is no longer there once the server says so.
        compose.waitUntil(5_000) { read.count { it.method == Approvals.WAITING } >= 2 }
        tap("Back to the list")
        shown("Waiting for me")
    }

    @Test
    fun a10_aMissedFingerprintSendsNothing() {
        fingerprintMatches = false
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        tap("Reject with your fingerprint")
        compose.waitForIdle()
        shown("Not recognised. 4 tries left.")
        assertEquals(listOf("Reject attendance: Worker Two, 1 Dec 2026, SHIFT-DAY"), signed)
        assertEquals(0, sent.size)
    }

    @Test
    fun a2_a3_aLostAnswerAndStillInProgressAreSentAgainWithTheSameRequestId() {
        answers += Reply.NoConnection("timeout")
        answers += Reply.Answer(409, "This request is still being carried out.", mapOf("code" to "in_progress"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        // A rejection of attendance asks no reason (P155).
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("No connection")
        tap("Try again")
        waitSent(2)
        waitFor("still being carried out")
        tap("Try again")
        waitSent(3)
        waitFor("Rejected. The day is not counted")
        assertEquals(listOf("Reject", "Reject", "Reject"), sent.map { it.args["decision"] })
        assertEquals("one request for one decision", 1, sent.map { it.args["request_id"] }.toSet().size)
        assertTrue(sent.none { "remarks" in it.args })
    }

    @Test
    fun a4_aChangedEntryIsReadAgainAndDecidedAsANewRequest() {
        answers += Reply.Answer(417, "This record changed after you opened it.", mapOf("code" to "changed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("This changed after you opened it")
        revision = 4
        tap("Look at it again")
        compose.waitUntil(5_000) { read.count { it.method == Approvals.ENTRY } >= 2 }
        waitFor("Reject with your fingerprint")
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor("Rejected.")
        assertEquals("4", sent[1].args["revision"])
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    @Test
    fun b2_f3_theEngineerVerifiesOrFlagsWithARemarkAndThereIsNoReturn() {
        show()
        tapAlert(verify)
        waitFor("Worker Three")
        shown("Attendance to verify")
        absent("Return")
        absent("Approve")
        tap("Flag")
        tap("Flag with your fingerprint")
        compose.waitForIdle()
        shown("A flag needs a remark")
        assertEquals(0, sent.size)
        assertEquals(emptyList<String>(), signed)
        reach(compose.onNode(hasSetTextAction())).performTextInput("Not on site at 09:00")
        tap("Flag with your fingerprint")
        waitSent(1)
        waitFor("Flagged.")
        assertEquals(Approvals.VERIFY, sent[0].method)
        assertEquals("Flag", sent[0].args["decision"])
        assertEquals("Not on site at 09:00", sent[0].args["remarks"])
        assertEquals(listOf("Flag attendance: Worker Three, 1 Dec 2026, SHIFT-DAY"), signed)
    }

    @Test
    fun w3_aKindTheServerCannotOpenShowsWhatIsKnownAndTheWeb() {
        show()
        tapAlert(payment, About.PAYMENT)
        waitFor("Payment to approve")
        shown("Reference: ACC-PAY-0001")
        shown("cannot be opened in the app yet")
        absent("with your fingerprint")
        tap("Open it on the web")
        assertEquals(1, webOpened)
        // Nothing of a payment was read on the phone, so no amount can show.
        assertTrue(read.none { it.method == Approvals.ENTRY })
    }

    @Test
    fun w4_aMarkNoLongerListedIsSaid() {
        show()
        tapAlert("33333333333333333333333333333333", About.LEAVE)
        waitFor("That leave is already decided, or no longer waits for you.")
        shown("Attendance to verify")
    }

    @Test
    fun w1_noConnectionSaysSoAndTryAgainReadsAgainAndThenOpensTheAlertsItem() {
        listReply = Reply.NoConnection("no signal")
        show()
        tapAlert(approve)
        waitFor("Nothing could be read")
        listReply = null
        tap("Try again")
        waitFor("Worker Two")
    }

    /** The ring page and the banner of a real build offer "Open" only; their tap carries the mark and its sort. */
    @Test
    fun anAlertsTapCarriesTheMarkAndItsSortOnlyWithTheAppsOwnWord() {
        val app = RuntimeEnvironment.getApplication()
        val own = AlertCenter.openApp(app, Slot.DECIDE, approve, about = About.ATTENDANCE)
        assertEquals(InboxJump(approve, about = About.ATTENDANCE), AlertCenter.asked(app, own))
        assertNull(AlertCenter.asked(app, android.content.Intent(own).apply { removeExtra("open-token") }))
        // An unknown sort is no sort.
        assertEquals(InboxJump(approve), AlertCenter.asked(app, android.content.Intent(own).putExtra("open-about", "Pay A. Example")))
    }
}
