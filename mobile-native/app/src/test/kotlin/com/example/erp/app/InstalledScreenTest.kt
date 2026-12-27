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
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Installed
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.json.JSONArray
import org.json.JSONObject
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
 * "Heads and administrators" against a pretend server: who is what stands in the agreed words; a person is chosen step by step
 * or taken off, signed and sent once under one request ID; the new owner confirms exactly the list on the screen; a refusal is
 * said in words over the list read again; without signal nothing can be decided; no flag or no call on the server: no page.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class InstalledScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val WILL_HEAD = "Asha will be the head of Accounts."
        const val DONE_HEAD = "Asha is now the head of Accounts."
        const val KNOW = "These people were chosen before you became the owner. Do you know them all?"
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val admin: Map<String, Any?> = mapOf(
        "role" to "administrator", "user" to "ravi@example.com", "full_name" to "Ravi", "department" to null, "by" to "anita@example.com", "by_name" to "Anita", "at" to "2026-12-27T10:15:00",
        "enabled" to true, "owner" to false, "unknown" to false, "both_roles" to null, "until_handover" to false, "same_name" to false, "was_hr_head" to false,
    )
    private val hr = admin + mapOf("role" to "hr_head", "user" to "meena@example.com", "full_name" to "Meena")
    private val head = admin + mapOf("role" to "department_head", "user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X")

    private val anita: Map<String, Any?> = mapOf("user" to "anita@example.com", "full_name" to "Anita", "department" to null, "sign_in_name" to "anita")
    private val asha = anita + mapOf("user" to "asha@example.com", "full_name" to "Asha", "department" to "Stores - X", "sign_in_name" to "asha")
    private val priya = anita + mapOf("user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X", "sign_in_name" to "priya")
    private val departments = listOf(mapOf("name" to "Accounts - X", "label" to "Accounts"), mapOf("name" to "Stores - X", "label" to "Stores"))

    private fun rows(rows: List<Map<String, Any?>>) = JSONArray(rows.map { row -> JSONObject().apply { row.forEach { (k, v) -> put(k, v ?: JSONObject.NULL) } } }).toString()
    private fun list(items: List<Map<String, Any?>> = listOf(admin, hr, head), vararg more: Pair<String, String?>): Reply = Reply.Answer(
        200,
        fields = mapOf(
            "code" to "done", "items" to rows(items), "to_confirm" to "false", "mark" to "m1", "no_hr_head" to "false", "handover_done" to "true", "both_until_handover" to null,
            // Never shown: a part of the server that could not be counted.
            "setup_line" to null, "setup_uncounted" to """["mailbox_access"]""", "no_top_line" to null, "ended" to "[]", *more,
        ),
    )
    private fun choices(people: List<Map<String, Any?>> = listOf(anita, asha, priya), places: List<Map<String, Any?>> = departments): Reply =
        Reply.Answer(200, fields = mapOf("code" to "done", "people" to rows(people), "departments" to rows(places)))
    private fun refusal(code: String, words: String = code, status: Int = 403) = Reply.Answer(status, words, mapOf("code" to code), frappe = true)
    private val noCall = Reply.Answer(417, "Failed to get method for command x.y with No module named 'x.y'", frappe = true)

    @Volatile
    private var read: Reply = list()

    @Volatile
    private var choose: Reply = choices()

    /** What the list says once something was sent; null: as before. */
    @Volatile
    private var readAfter: Reply? = null
    private val reads = CopyOnWriteArrayList<Map<String, String?>>()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val asked = CopyOnWriteArrayList<String>()
    private var gone = 0
    private var view: android.view.View? = null
    private val tracer = Tracer()

    private val writes = ServerAdminLists(
        Transport { _, _, _ -> error("the admin's lists are not read here") },
        Transport { method, args, id ->
            sent += Sent(method, args, id)
            readAfter?.let { read = it }
            answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "user" to args["user"], "role" to args["role"]))
        },
        tracer, openSms = { _, _ -> true }, user = { "anita@example.com" },
    )
    private val server = ServerInstalled(
        Transport { method, args, _ ->
            assertEquals("asked for without any field", emptyMap<String, String?>(), args)
            if (method == Installed.LIST) read.also { reads += args } else choose.also { assertEquals(Installed.CHOICES, method) }
        },
        writes,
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
        ErpTheme(palette) { InstalledScreen(server, { what, done -> sign(what, done) }, onLeave = { gone++ }) }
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

    /** "Take off" beside the [row]th person: the HR Head first, then the administrators, then the heads. */
    private fun takeOff(row: Int) {
        compose.waitUntil(WAIT_MS) { count(says("Take off", whole = true) and hasClickAction()) > row }
        compose.onAllNodes(says("Take off", whole = true) and hasClickAction())[row].also { runCatching { it.performScrollTo() } }.performClick()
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

    /** From the list to the page before the fingerprint, for the head of [department]. */
    private fun chooseHead(person: String = "Asha", department: String = "Accounts") {
        tap("Choose a person")
        tap(person)
        waitFor("What should $person be?")
        tap("Head of a department")
        waitFor("Which department does $person head?")
        tap(department)
        waitFor("$person will be the head of $department.")
    }

    private fun settled() = compose.waitUntil(WAIT_MS) { !AdminListIds.sending && count(says("Sending. Wait for the answer.")) == 0 }
    private fun nextTry() {
        settled()
        passNow()
    }

    // ---------- the list ----------

    @Test
    fun whoIsWhatWithoutAnyAccount() {
        read = list(items = listOf(admin + ("both_roles" to "meena@example.com"), hr + mapOf("by_name" to null, "at" to null), head + ("enabled" to false)))
        open()
        for (words in listOf("Ravi", "Meena", "Priya, Accounts", "Chosen by Anita on 27-Dec-26.", "Chosen before this list began.", "Cannot sign in at the moment.", "The same person is administrator and HR Head. Take one off.", "Sign-in name: priya")) shown(words)
        assertEquals("beside each name", 3, count(says("Take off", whole = true) and hasClickAction()))
        // Accounts and mail addresses are only sent; a part of the server is never named; no line where the server sent none.
        for (never in listOf("@", "mailbox_access", "There is no HR Head", KNOW, "Yes, confirm the list", "null")) absent(never)
        assertEquals("nothing is asked or sent by looking", 0, asked.size + sent.size)
    }

    @Test
    fun noHrHeadAndTheLinesOfTheSetUp() {
        val line = "During set-up, 3 mailboxes were opened in an emergency and 5 personal records were read."
        read = list(
            items = listOf(admin), "no_hr_head" to "true", "setup_line" to line, "no_top_line" to "Nobody can let people in here yet: project A, Stores.",
            "ended" to rows(listOf(mapOf("user" to "ravi@example.com", "full_name" to "Ravi", "department" to "Stores - X", "at" to "2026-12-27T10:15:00"))),
        )
        open()
        for (words in listOf("There is no HR Head. Choose one.", line, "Nobody can let people in here yet: project A, Stores.", "Ravi is no longer the head of Stores. It ended at the handover.")) shown(words)
        button("Choose a person").assertExists()
    }

    // ---------- choosing ----------

    @Test
    fun aHeadIsChosenStepByStepAndSignedOnce() {
        open()
        tap("Choose a person")
        type("stor", Installed.SEARCH_PERSON)
        absent("Priya")
        shown("Sign-in name: asha")
        tap("Asha")
        shown("What should Asha be?")
        for (role in listOf("Head of a department", "HR Head", "Administrator")) button(role).assertExists()
        tap("Head of a department")
        type("acc", Installed.SEARCH_DEPARTMENT)
        absent("Stores")
        tap("Accounts")
        for (words in listOf(WILL_HEAD, "Sign-in name: asha")) shown(words)
        for (never in listOf("Until the handover", "asha@example.com", "Accounts - X")) absent(never)
        assertEquals("nothing is asked or sent before the last page", 0, asked.size + sent.size)
        tap("Choose")
        shown(DONE_HEAD)
        assertEquals(listOf("$WILL_HEAD Sign-in name: asha"), asked)
        assertEquals("looked at once more before the fingerprint", 2, reads.size)
        val one = sent.single()
        assertEquals(Installed.GIVE, one.method)
        // Exactly these fields: the body is made of them alone (core SignedDecision.body), so this is what is signed.
        assertEquals("""{"department":"Accounts - X","request_id":"${one.id}","role":"department_head","user":"asha@example.com"}""", SignedDecision.body(one.args))
        readAfter = null
        read = list(items = listOf(admin, hr, head, head + mapOf("user" to "asha@example.com", "full_name" to "Asha")))
        tap("Back")
        shown("Asha, Accounts")
        assertEquals(0, gone)
    }

    @Test
    fun theHrHeadSeesEverybodysPayAndThatIsSaid() {
        open()
        tap("Choose a person")
        tap("Asha")
        tap("HR Head")
        val question = "Asha will be the HR Head. This person sees everybody's pay and personal records."
        shown(question)
        absent("Until the handover")
        tap("Choose")
        shown("Asha is now the HR Head.")
        assertEquals(listOf("$question Sign-in name: asha"), asked)
        assertEquals("""{"request_id":"${sent.single().id}","role":"hr_head","user":"asha@example.com"}""", SignedDecision.body(sent.single().args))
    }

    /** The first administrator who sets everything up, for themselves only. */
    @Test
    fun untilTheHandoverOnlyForOneself() {
        read = list(more = arrayOf("both_until_handover" to "anita@example.com"))
        open()
        tap("Choose a person")
        tap("Asha")
        tap("HR Head")
        waitFor("Asha will be the HR Head.")
        absent("Until the handover only.")
        tap("Cancel")
        tap("Choose a person")
        tap("Anita")
        tap("HR Head")
        shown("Until the handover only.")
        tap("Choose")
        shown("Anita is now the HR Head.")
        assertTrue(asked.single(), "Until the handover only." in asked.single())
    }

    /** Nothing of one person, role or department goes over to another. */
    @Test
    fun anotherPersonOrRoleStartsAgain() {
        open()
        chooseHead()
        back()
        shown("Which department does Asha head?")
        back()
        shown("What should Asha be?")
        tap("Administrator")
        waitFor("Asha will be an administrator.")
        absent("Accounts")
        back()
        shown("What should Asha be?")
        back()
        tap("Priya")
        shown("What should Priya be?")
        tap("Head of a department")
        shown("Which department does Priya head?")
        assertEquals(0, asked.size + sent.size)
        tap("Stores")
        tap("Choose")
        shown("Priya is now the head of Stores.")
        assertEquals(listOf("priya@example.com", "department_head", "Stores - X"), listOf("user", "role", "department").map { sent.single().args[it] })
    }

    @Test
    fun cancelAtAnyStepSendsNothing() {
        open()
        tap("Choose a person")
        tap("Asha")
        tap("Cancel")
        waitFor("Meena")
        chooseHead()
        tap("Cancel")
        waitFor("Meena")
        takeOff(0)
        waitFor("Take Meena off as HR Head?")
        tap("Cancel")
        waitFor("Meena")
        assertEquals(0, asked.size + sent.size + gone)
    }

    /** The worst fault of this page would be the wrong one of two. */
    @Test
    fun twoOfOneNameAreToldApart() {
        choose = choices(people = listOf(asha, asha + mapOf("user" to "asha2@example.com", "sign_in_name" to "asha.k")))
        open()
        tap("Choose a person")
        shown("Sign-in name: asha.k")
        compose.onNode(says("Sign-in name: asha.k") and hasClickAction()).performClick()
        waitFor("What should Asha be?")
        shown("Sign-in name: asha.k")
        tap("HR Head")
        shown("Sign-in name: asha.k")
        tap("Choose")
        shown("Asha is now the HR Head.")
        assertEquals("asha2@example.com", sent.single().args["user"])
        assertTrue(asked.single().endsWith("Sign-in name: asha.k"))
    }

    @Test
    fun twoWhomNothingTellsApartCannotBeChosen() {
        val new = asha + ("sign_in_name" to null)
        choose = choices(people = listOf(new, new + ("user" to "asha2@example.com")))
        open()
        tap("Choose a person")
        shown("Another person looks the same here. Choose this person after their first sign-in.")
        noButton("Asha")
    }

    // ---------- taking off ----------

    @Test
    fun aHeadIsTakenOff() {
        open()
        takeOff(2)
        shown("Take Priya off as head of Accounts?")
        assertEquals(0, asked.size + sent.size)
        readAfter = list(items = listOf(admin, hr))
        tap("Take off")
        shown("Priya is no longer the head of Accounts.")
        assertEquals(listOf("Take Priya off as head of Accounts? Sign-in name: priya"), asked)
        val one = sent.single()
        assertEquals(Installed.TAKE, one.method)
        assertEquals("""{"department":"Accounts - X","request_id":"${one.id}","role":"department_head","user":"priya@example.com"}""", SignedDecision.body(one.args))
        tap("Back")
        waitFor("Meena")
        absent("Priya")
    }

    @Test
    fun theLastAdministratorMakesTheOwnerOne() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "role" to "administrator", "owner_is_administrator" to "true"))
        open()
        takeOff(1)
        shown("Take Ravi off as administrator?")
        tap("Take off")
        shown("Ravi is no longer an administrator. You are now the administrator, because the last one left.")
    }

    // ---------- the new owner's list ----------

    @Test
    fun theNewOwnerConfirmsTheListOnTheScreen() {
        read = list(more = arrayOf("to_confirm" to "true", "mark" to "m7"))
        readAfter = list()
        open()
        shown(KNOW)
        shown("Meena")
        assertEquals(3, count(says("Take off", whole = true) and hasClickAction()))
        tap("Yes, confirm the list")
        shown("The list is confirmed.")
        assertEquals(1, asked.size)
        val one = sent.single()
        assertEquals(Installed.CONFIRM, one.method)
        assertEquals("""{"mark":"m7","request_id":"${one.id}"}""", SignedDecision.body(one.args))
        tap("Back")
        waitFor("Meena")
        absent(KNOW)
    }

    /** Somebody came meanwhile: no fingerprint, and the new list is asked about, under its own mark. */
    @Test
    fun anotherListAtTheSecondLookIsShownFirst() {
        read = list(items = listOf(admin, hr), "to_confirm" to "true")
        open()
        waitFor(KNOW)
        read = list(more = arrayOf("to_confirm" to "true", "mark" to "m2"))
        tap("Yes, confirm the list")
        shown(Installed.CHANGED)
        shown("Priya, Accounts")
        assertEquals(0, asked.size + sent.size)
        tap("Yes, confirm the list")
        shown("The list is confirmed.")
        assertEquals("m2", sent.single().args["mark"])
    }

    @Test
    fun aListTooOldIsReadAgain() {
        answers += refusal("request_too_old", "This request is too old. Start again. Nothing was changed.", 417)
        read = list(more = arrayOf("to_confirm" to "true"))
        readAfter = list(more = arrayOf("to_confirm" to "true", "mark" to "m2"))
        open()
        tap("Yes, confirm the list")
        shown("This request is too old. Start again. Nothing was changed.")
        waitFor(KNOW)
        tap("Yes, confirm the list")
        shown("The list is confirmed.")
        assertEquals(listOf("m1", "m2"), sent.map { it.args["mark"] })
        assertFalse(sent[0].id == sent[1].id)
    }

    @Test
    fun laterSendsNothingAndTheListAsksAgain() {
        read = list(more = arrayOf("to_confirm" to "true"))
        var on by mutableStateOf(true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (on) InstalledScreen(server, sign, onLeave = {}) else Text("Another page") } }
        tap("Later")
        shown("Meena")
        absent(KNOW)
        button("Choose a person").assertExists()
        on = false
        waitFor("Another page")
        on = true
        shown(KNOW)
        assertEquals(0, asked.size + sent.size)
    }

    /** A row left out would be a person the owner did not see. */
    @Test
    fun aListNotReadWholeIsNotConfirmed() {
        read = list(items = listOf(admin, hr, head - "full_name"), "to_confirm" to "true")
        open()
        shown(Installed.UNREAD_ROW)
        absent(KNOW)
        noButton("Yes, confirm the list")
    }

    // ---------- refusals ----------

    private fun refused(code: String, sentence: String, words: String) {
        answers += refusal(code, sentence)
        open()
        chooseHead()
        tap("Choose")
        shown(words)
        absent(code)
        compose.waitUntil(WAIT_MS) { reads.size == 3 }
        waitFor("Meena")
        absent(WILL_HEAD)
        absent("Asha")
        assertEquals(1, sent.size)
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    @Test
    fun refusedForTwoRoles() = refused("two_roles", "two_roles", "One person cannot be administrator and HR Head. Choose another person. Nothing was changed.")

    @Test
    fun refusedAsNotTheOwner() = "Only the owner can do this. Nothing was changed.".let { refused("owner_only", it, it) }

    @Test
    fun refusedAsNotActive() = "This person was not found or cannot sign in. Nothing was changed.".let { refused("person_inactive", it, it) }

    /** The system's own sentence may hold a name. */
    @Test
    fun aCodeNobodyKnowsIsNeverShown() = refused("strange_code", "User asha@example.com is locked by strange_code", "This could not be done. Nothing was changed.")

    @Test
    fun theLastAdministratorIsNotTakenOff() {
        val words = "This is the last administrator who can sign in. Nothing was changed."
        answers += refusal("last_admin", words)
        open()
        takeOff(1)
        tap("Take off")
        shown(words)
        shown("Ravi")
    }

    /** "Not allowed" at the second look: the form goes with its words, and the old list never comes back. */
    @Test
    fun refusedAtTheSecondLookTheOldListIsGone() {
        open()
        chooseHead()
        val words = "Only the owner can do this. Nothing was changed."
        read = refusal("owner_only", words)
        tap("Choose")
        waitFor("Try again")
        assertEquals("said once", 1, count(says(words)))
        fun gone() {
            for (text in listOf("As of ", WILL_HEAD, "Meena", "owner_only")) absent(text)
            for (none in listOf("Choose", "Choose a person", "Take off")) noButton(none)
        }
        gone()
        read = Reply.NoConnection("no signal")
        tap("Try again")
        shown(Why.NO_CONNECTION.sentence)
        gone()
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun changedAtTheSecondLookSignsNothing() {
        open()
        chooseHead()
        choose = choices(people = listOf(anita, priya))
        tap("Choose")
        shown(Installed.CHANGED)
        assertEquals(0, asked.size + sent.size)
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
        chooseHead()
        val tapOnce = button("Choose").fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { tapOnce() } }
        shown(DONE_HEAD)
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    /** The answer is lost: the same request goes again by itself with no second fingerprint; another department is a new one. */
    @Test
    fun aLostAnswerIsAskedAgainWithTheSameRequestId() {
        repeat(2) { answers += Reply.NoConnection("lost", sent = true) }
        open()
        chooseHead()
        tap("Choose")
        shown("No answer yet. The app asks again by itself.")
        absent("Reason")
        noButton("Choose")
        nextTry()
        compose.waitUntil(WAIT_MS) { sent.size == 2 }
        settled()
        assertEquals("one fingerprint", 1, asked.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
        assertEquals("the same fields", 1, sent.map { it.args }.toSet().size)
        back()
        chooseHead(department = "Stores")
        tap("Choose")
        shown("Asha is now the head of Stores.")
        assertEquals("a new fingerprint", 2, asked.size)
        assertFalse("and a new request ID", sent[2].id == sent[0].id)
    }

    /** The server no longer takes the signature: nothing is sent again from here, and only the list says what became of it. */
    @Test
    fun afterTheSignaturesTimeOnlyTheListIsLeft() {
        answers += Reply.NoConnection("lost", sent = true)
        open()
        chooseHead()
        tap("Choose")
        shown("No answer yet.")
        val over = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
        Recover.clock = { over }
        nextTry()
        shown(SignedDecision.noAnswer())
        for (none in listOf("Try again", "Choose")) noButton(none)
        assertEquals(1, sent.size)
        tap("Back to the list")
        shown("Meena")
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    @Test
    fun aFingerprintNotGivenSendsNothing() {
        sign = { what, done -> asked += what; done(false, null) }
        open()
        chooseHead()
        tap("Choose")
        shown("Not signed. Nothing was sent.")
        assertEquals(1 to 0, asked.size to sent.size)
    }

    // ---------- without signal ----------

    @Test
    fun withoutSignalAtTheSecondLookSignsNothing() {
        open()
        chooseHead()
        read = Reply.NoConnection("no signal")
        tap("Choose")
        shown(ComputerChanges.NO_SIGNAL)
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun withoutSignalNothingIsOffered() {
        read = Reply.NoConnection("no signal")
        open()
        shown(Why.NO_CONNECTION.sentence)
        for (none in listOf("Choose a person", "Take off", "Yes, confirm the list")) noButton(none)
        read = list()
        passNow()
        shown("Meena")
    }

    /** The list read before stays readable without signal, but nobody decides anything from it, the new owner neither. */
    @Test
    fun fromAnOlderListNobodyDecides() {
        read = list(more = arrayOf("to_confirm" to "true"))
        open()
        takeOff(2)
        // Done, and the signal goes before the list is read again.
        readAfter = Reply.NoConnection("no signal")
        tap("Take off")
        shown("Priya is no longer the head of Accounts.")
        tap("Back")
        shown("As of ")
        shown(SignedDecision.NEEDS_SIGNAL)
        shown("Meena")
        for (none in listOf("Choose a person", "Take off", "Yes, confirm the list", "Later")) noButton(none)
        assertEquals(1, sent.size)
    }

    // ---------- whose page it is ----------

    /** A server without one of the calls: the page goes at once, with no error line. */
    private fun withoutTheCall() {
        open()
        compose.waitUntil(WAIT_MS) { gone > 0 }
        for (text in listOf("Failed", "does not offer", "Try again", "Choose a person")) absent(text)
        assertTrue(server.notThere)
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun withoutTheListThePageGoes() {
        read = noCall
        withoutTheCall()
    }

    @Test
    fun withoutTheChoicesThePageGoes() {
        choose = noCall
        withoutTheCall()
    }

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
    private var mine by mutableStateOf<ServerInstalled?>(null)

    /** More in the app's frame, with the HR part off and no admin's part: this row hangs on neither. */
    private fun more() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, installed = mine, settings = AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("cockpit"))!!),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
    }

    private fun openRow() {
        waitFor(Installed.ROW)
        compose.onNode(says(Installed.TITLE) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** Under More only for who the server names (core Access.choosesHeads); gone once the server has no such call. */
    private fun theRowInMore() {
        more()
        absent(Installed.TITLE)
        assertEquals("nothing is asked without the flag", 0, reads.size)
        mine = server
        compose.waitForIdle()
        openRow()
        shown("Meena")
        back()
        read = noCall
        openRow()
        compose.waitUntil(WAIT_MS) { server.notThere && count(says(Installed.ROW)) == 0 }
        absent("Try again")
    }

    @Test
    fun theRowInMoreOnAPhone() = theRowInMore()

    @Test @Config(qualifiers = "w1280dp-h800dp")
    fun theRowInMoreOnATablet() = theRowInMore()

    /** The next start answer no longer names this person (the handover, a pause): the open page goes, and its row. */
    @Test
    fun theOpenPageGoesWithTheFlag() {
        mine = server
        more()
        openRow()
        chooseHead()
        mine = null
        compose.waitForIdle()
        for (text in listOf(WILL_HEAD, "Asha", Installed.ROW)) absent(text)
        assertEquals(0, asked.size + sent.size)
    }

    // ---------- private, and readable ----------

    /** Who gets which right is personal data: the trace of a step holds the names of its fields, never what stands in them. */
    @Test
    fun noNameInTheTrace() {
        answers += refusal("two_roles")
        open()
        chooseHead()
        tap("Choose")
        shown(Installed.TWO_ROLES)
        assertEquals(1, tracer.all().size)
        assertFalse(tracer.all().toString(), tracer.all().toString().let { "@" in it || "Asha" in it || "Accounts" in it })
    }

    private fun secure() = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun noScreenshotAndNoErrorPictureOnAnyOfItsPages() {
        read = list(more = arrayOf("to_confirm" to "true"))
        var on by mutableStateOf(true)
        val before = PhoneReports.payShown.get()
        compose.setContent {
            view = LocalView.current
            ErpTheme(Palettes.LIGHT) { if (on) InstalledScreen(server, sign, onLeave = {}) else Text("Another page") }
        }
        everyPage { assertTrue(it, secure() && PhoneReports.payShown.get() > before) }
        on = false
        waitFor("Another page")
        assertFalse("only this screen's", secure())
        assertEquals(before, PhoneReports.payShown.get())
    }

    /** Every page in turn, from the new owner's list on. */
    private fun everyPage(check: (String) -> Unit) {
        waitFor(KNOW)
        check("the new owner's list")
        tap("Later")
        waitFor("Meena")
        check("the list")
        tap("Choose a person")
        waitFor("Sign-in name: asha")
        check("who")
        tap("Asha")
        waitFor("What should Asha be?")
        check("what")
        tap("Head of a department")
        waitFor("Which department")
        check("which department")
        tap("Accounts")
        waitFor(WILL_HEAD)
        check("the question")
        tap("Cancel")
        takeOff(2)
        waitFor("Take Priya off")
        check("taking off")
        tap("Cancel")
        waitFor("Meena")
    }

    private fun targets(palette: Palette) {
        read = list(more = arrayOf("to_confirm" to "true"))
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
