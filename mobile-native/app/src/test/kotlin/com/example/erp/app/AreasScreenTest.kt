package com.example.erp.app

import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Areas
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.ZoneId
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * "Who can see <area>" against a pretend server: whom somebody let into their area stands in the agreed words; a person is let
 * in or taken out, or the first day's question answered, signed and sent once under one request ID; a refusal is said in words
 * over the list read again; without signal nothing can be decided; no area, no call on the server: no page.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AreasScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ACCOUNTS = "Who can see Accounts"
        const val WILL_SEE = "Asha will see all tasks and chat rooms of Accounts, in every project."
        const val CAN_SEE = "Asha can now see Accounts."
        const val ANIL = "Anil. Let in by Priya on 27-Dec-26."
        const val FIRST_DAY = "These people could see Accounts until now. Who may stay?"
        const val ONLY_HEAD = "Only the head of Accounts can do this. Nothing was changed."
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private fun person(name: String, user: String = "${name.lowercase()}@example.com"): Map<String, Any?> = mapOf("user" to user, "name" to name)
    private fun guest(name: String, by: String = "Priya") = person(name) + mapOf("by" to by, "at" to 1_798_362_000L) // 27 December 2026, 14:30 at the site
    private fun choice(name: String, ownerDecides: Boolean = false, user: String = "${name.lowercase()}@example.com") = person(name, user) + ("owner_decides" to ownerDecides)

    private val accounts: Map<String, Any?> = mapOf(
        "kind" to "department", "area" to "Accounts - X", "label" to "Accounts", "people" to listOf(guest("Anil")), "waiting" to emptyList<Any>(), "placed" to emptyList<Any>(), "history" to emptyList<Any>(),
    )
    private val project = accounts + mapOf("kind" to "project", "area" to "PROJ-0001", "label" to "A", "people" to emptyList<Any>())
    private val group = accounts + mapOf("kind" to "group", "area" to "management", "label" to "Management", "people" to emptyList<Any>())
    private val firstDay = accounts + ("waiting" to listOf(person("Ravi"), person("Meena"), person("Kiran")))

    private fun list(vararg areas: Map<String, Any?>, people: List<Map<String, Any?>> = listOf(choice("Anil"), choice("Asha"), choice("Ravi")), on: String? = "true"): Reply =
        Reply.Answer(200, fields = mapOf("code" to "done", "on" to on, "areas" to jsonOf(areas.toList()).toString(), "people" to jsonOf(people).toString(), "rooms" to """[{"area": "x", "label": "A new room", "mark": "m"}]"""))
    private fun refusal(code: String, words: String = code, status: Int = 403) = Reply.Answer(status, words, mapOf("code" to code), frappe = true)
    private val noCall = Reply.Answer(417, "Failed to get method for command x.y with No module named 'x.y'", frappe = true)

    @Volatile
    private var read: Reply = list(accounts, project)

    /** What the list says once something was sent; null: as before. */
    @Volatile
    private var readAfter: Reply? = null
    private val reads = CopyOnWriteArrayList<String>()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val asked = CopyOnWriteArrayList<String>()
    private var gone = 0
    private var owner = false
    private var failing = false
    private var view: android.view.View? = null
    private val tracer = Tracer()

    private val writes = ServerAdminLists(
        Transport { _, _, _ -> error("the admin's lists are not read here") },
        Transport { method, args, id ->
            sent += Sent(method, args, id)
            readAfter?.let { read = it }
            answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done"))
        },
        tracer, openSms = { _, _ -> true }, user = { "priya@example.com" },
    )
    private val server = ServerAreas(
        Transport { method, args, _ ->
            assertEquals("asked for without any field", emptyMap<String, String?>(), args)
            reads += method
            if (failing) error("the connection broke")
            read
        },
        writes, zone = { ZoneId.of("Asia/Kolkata") }, owner = { owner },
    )
    private var sign: Sign = { what, done -> asked += what; done(true, null) }

    private fun reset() {
        AdminListIds.clear()
        AdminListIds.sending = false
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    @Before
    fun start() {
        reset()
        Recover.known(true)
    }

    @After
    fun end() = reset()

    private fun open(palette: Palette = Palettes.LIGHT) = compose.setContent {
        view = LocalView.current
        ErpTheme(palette) { AreasScreen(server, { what, done -> sign(what, done) }, onLeave = { gone++ }) }
    }

    private fun says(text: String, whole: Boolean = false) = SemanticsMatcher("says \"$text\"") { node ->
        val texts = (node.config.getOrNull(SemanticsProperties.Text).orEmpty() + listOfNotNull(node.config.getOrNull(SemanticsProperties.EditableText))).map { it.text.replace("\u200B", "") }
        texts.any { if (whole) it == text else text in it }
    }
    private fun count(matcher: SemanticsMatcher) = compose.onAllNodes(matcher).fetchSemanticsNodes().size
    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { count(says(text)) > 0 }

    /** A button or a row, by one of its texts, whole. */
    private fun button(label: String) = compose.onNode(says(label, whole = true) and hasClickAction())
    private fun tap(label: String) {
        compose.waitUntil(WAIT_MS) { count(says(label, whole = true) and hasClickAction()) == 1 }
        button(label).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    private fun type(text: String, label: String) {
        waitFor(label)
        compose.onNode(hasText(label) and hasSetTextAction()).also { runCatching { it.performScrollTo() } }.performTextReplacement(text)
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        compose.onAllNodes(says(text))[0].also { runCatching { it.performScrollTo() } }.assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, count(says(text)))
    private fun noButton(text: String) = assertEquals(text, 0, count(says(text, whole = true) and hasClickAction()))
    private fun back() {
        compose.onNodeWithContentDescription("Back").also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** Opens one area from the list of areas. */
    private fun area(title: String = ACCOUNTS) {
        tap(title)
        compose.waitUntil(WAIT_MS) { count(says(title, whole = true) and hasClickAction()) == 0 }
    }

    /** From the area to the page before the fingerprint. */
    private fun choose(person: String = "Asha") {
        tap("Let somebody in")
        tap(person)
        waitFor("$person will ")
    }

    /** "Keep" or "Take out" beside the [row]th name of the first day. */
    private fun answer(label: String, row: Int) {
        compose.waitUntil(WAIT_MS) { count(says(label, whole = true) and isSelectable()) > row }
        compose.onAllNodes(says(label, whole = true) and isSelectable())[row].also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    private fun nothingSent() = assertEquals(0, asked.size + sent.size)

    private fun settled() = compose.waitUntil(WAIT_MS) { !AdminListIds.sending && count(says("Sending. Wait for the answer.")) == 0 }
    private fun nextTry() {
        settled()
        passNow()
    }

    // ---------- the list ----------

    @Test
    fun whomSomebodyLetIn() {
        open()
        shown("Who can see project A")
        absent("Anil")
        area()
        for (words in listOf(ANIL, "People who belong to Accounts are not on this list.")) shown(words)
        // Accounts and record names are only sent; nothing is said of documents or amounts.
        for (never in listOf("@", "Accounts - X", "null", "document", "amount", FIRST_DAY)) absent(never)
        back()
        area("Who can see project A")
        shown("You have let nobody in.")
        absent("Anil")
        assertEquals("read once, never kept", listOf(Areas.LIST), reads)
        nothingSent()
    }

    /** 8125456256: `placed`, `manager`, `level` and `rooms` are held: nothing of them is shown or sent, whatever the answer carries; no act of `history` either. */
    @Test
    fun nothingOfTheHeldPartsIsShownOrSent() {
        val acts = listOf("in", "off", "no", "over", "own", "not", "something new").map { mapOf("act" to it, "name" to "Kiran", "by" to "Meena", "at" to 1_798_362_000L) }
        read = list(
            accounts + mapOf("placed" to listOf(person("Suresh")), "history" to acts), accounts + mapOf("kind" to "manager", "label" to "Tower"),
            accounts + mapOf("kind" to "level", "label" to "Top management"), group + mapOf("area" to "site:North", "label" to "North"),
        )
        open()
        waitFor(ACCOUNTS)
        for (never in listOf("Tower", "Top management", "North", "A new room", Areas.UNREAD_ROW)) absent(never)
        area()
        shown(ANIL)
        for (never in listOf("Kiran", "Meena", "Suresh", "something new", "Keep", Areas.CONFIRM)) absent(never)
        choose()
        tap("Let in")
        shown(CAN_SEE)
        assertEquals("only the agreed step", listOf(Areas.LET), sent.map { it.method })
        assertEquals(setOf("kind", "area", "user", "request_id"), sent.single().args.keys)
    }

    /** The head changed: whoever was let in stays, and the new head can take them out (8121280826 no. 7). */
    @Test
    fun theNewHeadSeesWhomTheEarlierOneLetIn() {
        read = list(accounts + ("people" to listOf(guest("Anil", by = "Suresh"))))
        open()
        area()
        shown("Anil. Let in by Suresh on 27-Dec-26.")
        button("Take out").assertExists()
    }

    // ---------- letting in ----------

    @Test
    fun somebodyIsLetInAndSignedOnce() {
        open()
        area()
        tap("Let somebody in")
        absent("Anil") // is in already
        type("ash", Areas.SEARCH)
        absent("Ravi")
        tap("Asha")
        shown(WILL_SEE)
        absent("@")
        nothingSent()
        readAfter = list(accounts + ("people" to listOf(guest("Anil"), guest("Asha"))))
        tap("Let in")
        shown(CAN_SEE)
        assertEquals("signed is what was shown", listOf(WILL_SEE), asked)
        assertEquals("looked at once more before the fingerprint", 2, reads.size)
        val one = sent.single()
        assertEquals(Areas.LET, one.method)
        assertEquals("""{"area":"Accounts - X","kind":"department","request_id":"${one.id}","user":"asha@example.com"}""", SignedDecision.body(one.args))
        tap("Back")
        shown("Asha. Let in by Priya on 27-Dec-26.")
        assertEquals(0, gone)
    }

    @Test
    fun intoAProjectAndIntoAGroup() {
        read = list(project, group)
        open()
        area("Who can see project A")
        choose()
        shown("Asha will see all tasks and chat rooms of project A.")
        tap("Let in")
        shown("Asha can now see project A.")
        tap("Back")
        back()
        area("Who can see Management")
        absent("People who belong")
        choose()
        shown("Asha will be in the chat room Management and can read its earlier messages.")
        tap("Let in")
        shown("Asha can now see Management.")
        assertEquals(listOf("project" to "PROJ-0001", "group" to "management"), sent.map { it.args["kind"] to it.args["area"] })
    }

    /** Nothing of one person or area goes over to another. */
    @Test
    fun anotherPersonOrAreaStartsAgain() {
        open()
        area()
        choose()
        back()
        waitFor(Areas.SEARCH)
        tap("Ravi")
        shown("Ravi will see all tasks and chat rooms of Accounts, in every project.")
        absent("Asha")
        tap("Cancel")
        shown(ANIL)
        back()
        area("Who can see project A")
        tap("Let somebody in")
        shown("Asha")
        absent("will see")
        nothingSent()
    }

    /** The server's rule, and no button here that it would refuse. */
    @Test
    fun nobodyLetsInThemselves() {
        val people = listOf(choice("Asha"), choice("Priya", user = "Priya@example.com"))
        read = list(accounts + mapOf("waiting" to listOf(person("Priya")), "people" to listOf(guest("Priya", by = "Suresh"))), people = people)
        open()
        area()
        shown("Priya. Let in by Suresh")
        absent(FIRST_DAY)
        noButton("Take out")
        tap("Let somebody in")
        shown("Asha")
        absent("Priya")
    }

    @Test
    fun theHrHeadDecidesAboutNoHrHead() {
        read = list(group + mapOf("waiting" to listOf(person("Meena"), person("Ravi")), "people" to listOf(guest("Meena"))), people = listOf(choice("Asha"), choice("Meena", true)))
        open()
        area("Who can see Management")
        shown("Ravi")
        assertEquals("only Ravi is asked about", 1, count(says("Keep", whole = true) and isSelectable()))
        assertEquals("nobody but Ravi can be taken out", 0, count(says("Take out", whole = true) and hasClickAction() and !isSelectable()))
        tap("Let somebody in")
        shown("Asha")
        absent("Meena")
    }

    @Test
    fun theOwnerDecidesInAGroupAboutHrHeadsOnly() {
        owner = true
        read = list(group, people = listOf(choice("Asha"), choice("Meena", true)))
        open()
        area("Who can see Management")
        tap("Let somebody in")
        shown("Meena")
        absent("Asha")
    }

    @Test
    fun twoOfOneNameAreToldApart() {
        read = list(accounts, people = listOf(choice("Asha"), choice("Asha", user = "asha.k@example.com"), choice("Ravi")))
        open()
        area()
        tap("Let somebody in")
        shown("asha@example.com")
        absent("ravi@")
        tap("asha.k@example.com")
        shown(WILL_SEE)
        shown("asha.k@example.com")
        tap("Let in")
        shown(CAN_SEE)
        assertEquals("asha.k@example.com", sent.single().args["user"])
        assertEquals(listOf("$WILL_SEE asha.k@example.com"), asked)
    }

    // ---------- taking out ----------

    @Test
    fun somebodyIsTakenOut() {
        open()
        area()
        tap("Take out")
        shown("Take Anil out of Accounts?")
        tap("Cancel")
        shown(ANIL)
        nothingSent()
        tap("Take out")
        waitFor("Take Anil out of Accounts?")
        readAfter = list(accounts + ("people" to emptyList<Any>()), project)
        tap("Take out")
        shown("Anil was taken out of Accounts.")
        assertEquals(listOf("Take Anil out of Accounts?"), asked)
        val one = sent.single()
        assertEquals(Areas.TAKE, one.method)
        assertEquals("""{"area":"Accounts - X","kind":"department","request_id":"${one.id}","user":"anil@example.com"}""", SignedDecision.body(one.args))
        tap("Back")
        shown("You have let nobody in.")
    }

    // ---------- the first day ----------

    /** Only the tapped names go; the others are asked about again. */
    @Test
    fun theFirstDaysQuestion() {
        read = list(firstDay)
        open()
        shown(FIRST_DAY) // in the row already
        area()
        shown(FIRST_DAY)
        noButton("Confirm with fingerprint")
        answer("Keep", 0)
        answer("Take out", 1)
        answer("Keep", 2)
        answer("Keep", 2) // taken back
        readAfter = list(accounts + ("waiting" to listOf(person("Kiran"))))
        tap("Confirm with fingerprint")
        shown("Your answer is saved.")
        assertEquals(listOf("$ACCOUNTS. Keep: Ravi. Take out: Meena."), asked)
        val one = sent.single()
        assertEquals(Areas.ANSWER, one.method)
        assertEquals(mapOf("kind" to "department", "area" to "Accounts - X", "yes" to """["ravi@example.com"]""", "no" to """["meena@example.com"]""", "request_id" to one.id), one.args)
        tap("Back")
        shown(FIRST_DAY)
        shown("Kiran")
        for (done in listOf("Ravi", "Meena")) absent(done)
        noButton("Confirm with fingerprint")
    }

    /** Leaving the page answers nothing, and what was tapped does not come back. */
    @Test
    fun theQuestionStaysUntilItIsAnswered() {
        read = list(firstDay, project)
        open()
        area()
        answer("Keep", 0)
        back()
        area()
        shown(FIRST_DAY)
        noButton("Confirm with fingerprint")
        nothingSent()
    }

    @Test
    fun anotherListAtTheSecondLookSignsNothing() {
        read = list(firstDay)
        open()
        area()
        answer("Keep", 0)
        read = list(accounts + ("waiting" to listOf(person("Ravi"))))
        tap("Confirm with fingerprint")
        shown(Areas.CHANGED)
        shown("Ravi")
        absent("Meena")
        noButton("Confirm with fingerprint")
        nothingSent()
    }

    // ---------- refusals ----------

    private fun refused(code: String, sentence: String, words: String) {
        answers += refusal(code, sentence)
        open()
        area()
        choose()
        tap("Let in")
        shown(words)
        absent(code)
        compose.waitUntil(WAIT_MS) { reads.size == 3 }
        shown(ANIL)
        absent(WILL_SEE)
        assertEquals(1, sent.size)
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    @Test
    fun refusedAsNotForOneself() = "Choose another person. Nothing was changed.".let { refused("area_not_for_yourself", it, it) }

    @Test
    fun refusedAsDoneAlready() = "This is already done. Nothing was changed.".let { refused("area_already", it, it) }

    @Test
    fun aCodeWithoutAgreedWords() = refused("area_already", "area_already", "This could not be done. Nothing was changed.")

    /** The system's own sentence may hold a name. */
    @Test
    fun aCodeNobodyKnowsIsNeverShown() = refused("strange_code", "User asha@example.com is locked by strange_code", "This could not be done. Nothing was changed.")

    /** Somebody else is the head by now: the agreed words with "Back", and the old list is gone for good. */
    @Test
    fun somebodyElseTries() {
        answers += refusal("area_head_only", ONLY_HEAD)
        read = list(accounts)
        readAfter = list()
        open()
        area()
        choose()
        tap("Let in")
        shown(ONLY_HEAD)
        for (old in listOf(ANIL, WILL_SEE, ACCOUNTS, "area_head_only")) absent(old)
        noButton("Let somebody in")
        assertEquals("the page stays until the words were read", 0, gone)
        tap("Back")
        assertEquals(1, gone)
    }

    /** "Not allowed" at the second look: the form goes with its words, and the old list never comes back. */
    @Test
    fun refusedAtTheSecondLookTheOldListIsGone() {
        open()
        area()
        choose()
        val words = "This needs the person who runs the server. Nothing was changed."
        read = refusal("server_only", words)
        tap("Let in")
        waitFor("Try again")
        assertEquals("said once", 1, count(says(words)))
        read = Reply.NoConnection("no signal")
        tap("Try again")
        shown(Why.NO_CONNECTION.sentence)
        for (text in listOf("As of ", WILL_SEE, ANIL, ACCOUNTS, "server_only")) absent(text)
        nothingSent()
    }

    @Test
    fun onAnotherPhoneItSaysWhere() {
        read = refusal("phone_only")
        open()
        shown("Open this on your key phone.")
    }

    // ---------- sent once, never later ----------

    /** Two taps in the same moment, before the page can draw anything new. */
    @Test
    fun aDoubleTapSendsOnce() {
        open()
        area()
        choose()
        val tapOnce = button("Let in").fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { tapOnce() } }
        shown(CAN_SEE)
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    /** The answer is lost: the same request goes again by itself with no second fingerprint; another person is a new one. */
    @Test
    fun aLostAnswerIsAskedAgainWithTheSameRequestId() {
        repeat(2) { answers += Reply.NoConnection("lost", sent = true) }
        open()
        area()
        choose()
        tap("Let in")
        shown(Areas.NO_ANSWER_YET)
        noButton("Let in")
        nextTry()
        compose.waitUntil(WAIT_MS) { sent.size == 2 }
        settled()
        assertEquals("one fingerprint", 1, asked.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
        assertEquals("the same fields", 1, sent.map { it.args }.toSet().size)
        back()
        choose("Ravi")
        tap("Let in")
        shown("Ravi can now see Accounts.")
        assertEquals("a new fingerprint", 2, asked.size)
        assertFalse("and a new request ID", sent[2].id == sent[0].id)
    }

    /** The server no longer takes the signature: nothing is sent again from here, and only the list says what became of it. */
    @Test
    fun afterTheSignaturesTimeOnlyTheListIsLeft() {
        answers += Reply.NoConnection("lost", sent = true)
        open()
        area()
        choose()
        tap("Let in")
        shown(Areas.NO_ANSWER_YET)
        val over = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
        Recover.clock = { over }
        nextTry()
        shown(SignedDecision.noAnswer())
        for (none in listOf("Try again", "Let in")) noButton(none)
        assertEquals(1, sent.size)
        tap("Back to the list")
        shown(ANIL)
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    @Test
    fun aFingerprintNotGivenSendsNothing() {
        sign = { what, done -> asked += what; done(false, null) }
        open()
        area()
        choose()
        tap("Let in")
        shown("Not signed. Nothing was sent.")
        assertEquals(1 to 0, asked.size to sent.size)
    }

    // ---------- without signal ----------

    @Test
    fun withoutSignalAtTheSecondLookSignsNothing() {
        open()
        area()
        choose()
        read = Reply.NoConnection("no signal")
        tap("Let in")
        shown(ComputerChanges.NO_SIGNAL)
        nothingSent()
    }

    /** The list read before stays readable without signal, but nobody decides anything from it, on the first day neither. */
    @Test
    fun fromAnOlderListNobodyDecides() {
        read = list(firstDay)
        open()
        area()
        compose.onAllNodes(says("Take out", whole = true) and hasClickAction() and !isSelectable())[0].also { runCatching { it.performScrollTo() } }.performClick()
        waitFor("Take Anil out of Accounts?")
        // Done, and the signal goes before the list is read again.
        readAfter = Reply.NoConnection("no signal")
        tap("Take out")
        shown("Anil was taken out of Accounts.")
        tap("Back")
        shown("As of ")
        shown(SignedDecision.NEEDS_SIGNAL)
        shown(ANIL)
        for (none in listOf("Let somebody in", "Take out", "Keep", "Confirm with fingerprint")) noButton(none)
        assertEquals(1, sent.size)
    }

    // ---------- whose page it is ----------

    /** The page goes at once, with no error line. */
    private fun thePageGoes(answer: Reply) {
        read = answer
        open()
        compose.waitUntil(WAIT_MS) { gone > 0 }
        for (text in listOf("Failed", "does not offer", "Try again", "Let somebody in")) absent(text)
        nothingSent()
    }

    @Test
    fun withoutTheCallThePageGoes() {
        thePageGoes(noCall)
        assertTrue(server.notThere)
    }

    @Test
    fun whileTheRuleIsOffThePageGoes() = thePageGoes(list(accounts, on = "false"))

    @Test
    fun withoutAnAreaThePageGoes() = thePageGoes(list())

    @Test
    fun withOnlyWhatHasNoWordsThePageGoes() = thePageGoes(list(accounts + ("kind" to "manager")))

    /** A gateway's 404 is no word of the ERP that it has no such call. */
    @Test
    fun aGateways404DoesNotTakeThePageAway() {
        read = Reply.Answer(404, null)
        open()
        shown(Why.SERVER_FAILED.sentence)
        assertFalse(server.notThere)
        assertEquals(0, gone)
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private var mine by mutableStateOf<ServerAreas?>(null)

    /** More in the app's frame, with the HR part off and no admin's part: this row hangs on neither. */
    private fun more() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, areas = mine, settings = AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("cockpit"))!!),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
    }

    private fun openRow() {
        waitFor(Areas.ROW)
        compose.onNode(says(Areas.TITLE) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** Under More only for whom the server named an area; gone once the server has no such call. */
    private fun theRowInMore() {
        more()
        absent(Areas.TITLE)
        assertEquals("the page asks nothing before it is opened", 0, reads.size)
        mine = server
        compose.waitForIdle()
        openRow()
        shown(ACCOUNTS)
        back()
        read = noCall
        openRow()
        compose.waitUntil(WAIT_MS) { server.notThere && count(says(Areas.ROW)) == 0 }
        absent("Try again")
    }

    @Test
    fun theRowInMoreOnAPhone() = theRowInMore()

    @Test @Config(qualifiers = "w1280dp-h800dp")
    fun theRowInMoreOnATablet() = theRowInMore()

    /** The right goes while a question is open: the open page goes, and its row. */
    @Test
    fun theOpenPageGoesWithTheRight() {
        mine = server
        more()
        openRow()
        area()
        choose()
        mine = null
        compose.waitForIdle()
        for (text in listOf(WILL_SEE, "Asha", Areas.ROW)) absent(text)
        nothingSent()
    }

    // ---------- the quiet call after a start answer ----------

    private var signedIn = 7
    private fun look() = server.look { signedIn }

    @Test
    fun theQuietCallAsksOnceAndKeepsOnlyAYes() {
        assertEquals(null, server.yes)
        look()
        assertEquals(listOf(Areas.LIST), reads)
        assertEquals("for this sign-in", 7, server.yes)
        // Asked too while the rule is off: the server counts who has the screen.
        read = list(accounts, on = "false")
        look()
        assertEquals(2, reads.size)
        assertEquals("the right ended", null, server.yes)
        for (none in listOf(list(), list(accounts + ("kind" to "manager")), list(accounts + ("kind" to "level")), list(group + ("area" to "site:North")))) {
            read = none
            look()
            assertEquals("nothing to draw: no row", null, server.yes)
        }
        nothingSent()
    }

    /** 8124338343 no. 3: a failure shows nothing; what the server said before stands until it says something else. */
    @Test
    fun aFailureOfTheQuietCallChangesNothing() {
        val lost = listOf(Reply.NoConnection("no signal"), Reply.Answer(500, null), Reply.Answer(502, null), Reply.Answer(401, null), Reply.Answer(404, null), Reply.Answer(200, fields = mapOf("code" to "done", "on" to "true")))
        for (answer in lost) {
            read = answer
            look()
            assertEquals("$answer: no row", null, server.yes)
        }
        read = list(accounts)
        look()
        for (answer in lost) {
            read = answer
            look()
            assertEquals("$answer: as before", 7, server.yes)
        }
        failing = true
        look()
        assertEquals("nothing is thrown", 7, server.yes)
        failing = false
        read = refusal("phone_only")
        look()
        assertEquals("the server says no", null, server.yes)
        assertFalse(server.notThere)
        read = noCall
        look()
        assertTrue(server.notThere)
    }

    /** Signed out, or somebody else signed in, while the call ran: the answer is nobody's. */
    @Test
    fun aLateAnswerOfAnEarlierSignInIsDropped() {
        var asks = 0
        server.look { if (asks++ == 0) 7 else 8 }
        assertEquals(null, server.yes)
        look()
        assertEquals("the row is for sign-in 7 only", 7, server.yes)
    }

    /** The page reads for itself that the right ended: the row goes too. */
    @Test
    fun theRowGoesWithThePage() {
        look()
        thePageGoes(list())
        assertEquals(null, server.yes)
    }

    // ---------- private, and readable ----------

    /** Who may see what is personal data: the trace that can be sent holds the names of the fields, never what stands in them. */
    @Test
    fun noNameInTheTrace() {
        answers += refusal("area_head_only", ONLY_HEAD)
        open()
        area()
        choose()
        tap("Let in")
        shown(ONLY_HEAD)
        val trace = tracer.all().single().let { it.action + it.report() }
        for (never in listOf("@", "Asha", "Accounts")) assertFalse(trace, never in trace)
    }

    private fun secure() = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun noScreenshotAndNoErrorPictureOnAnyOfItsPages() {
        read = list(firstDay)
        var on by mutableStateOf(true)
        val before = PhoneReports.payShown.get()
        compose.setContent {
            view = LocalView.current
            ErpTheme(Palettes.LIGHT) { if (on) AreasScreen(server, sign, onLeave = {}) else Text("Another page") }
        }
        everyPage { assertTrue(it, secure() && PhoneReports.payShown.get() > before) }
        on = false
        waitFor("Another page")
        assertFalse("only this screen's", secure())
        assertEquals(before, PhoneReports.payShown.get())
    }

    /** Every page in turn. */
    private fun everyPage(check: (String) -> Unit) {
        waitFor(ACCOUNTS)
        check("the areas")
        area()
        waitFor(FIRST_DAY)
        answer("Keep", 0)
        check("the first day")
        tap("Let somebody in")
        waitFor(Areas.SEARCH)
        check("who")
        tap("Asha")
        waitFor(WILL_SEE)
        check("the question")
        tap("Cancel")
        compose.waitUntil(WAIT_MS) { count(says("Take out", whole = true) and hasClickAction() and !isSelectable()) == 1 }
        compose.onNode(says("Take out", whole = true) and hasClickAction() and !isSelectable()).also { runCatching { it.performScrollTo() } }.performClick()
        waitFor("Take Anil out of Accounts?")
        check("taking out")
        tap("Cancel")
        waitFor(ANIL)
    }

    private fun targets(palette: Palette) {
        read = list(firstDay)
        open(palette)
        everyPage { page ->
            val min = with(compose.onAllNodes(isRoot()).fetchSemanticsNodes().first().layoutInfo.density) { 48.dp.toPx() }
            for (node in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("$page: a tap target is only ${node.size.height} px tall", node.size.height >= min - 1)
        }
    }

    @Test fun targetsLight() = targets(Palettes.LIGHT)

    @Test fun targetsDark() = targets(Palettes.DARK)

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp") fun targetsOutdoorWithTheLargestText() = targets(Palettes.OUTDOOR)
}
