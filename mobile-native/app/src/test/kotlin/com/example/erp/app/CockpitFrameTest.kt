package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.AppSettings
import com.example.erp.core.Lead
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Screen
import com.example.erp.core.TaskBook
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import java.time.LocalDate
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Cockpit inside the frame against a pretend server (review of b8184e55): the frame reads Inbox and the person's own
 * tasks once for the bar and hands the same readings to Cockpit, so the vault card's count is the bar's Inbox number
 * and "Tasks Today" the bar's Tasks number; Cockpit reads neither itself; a person without Inbox or Tasks causes no
 * reading of them.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class CockpitFrameTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ME = "sup@example.com"
    }

    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val today: LocalDate = LocalDate.now()

    /** Every call the pretend server got, by the last part of its method. */
    private val calls = CopyOnWriteArrayList<String>()

    /** How many things wait in the server's Inbox, and how many of the person's tasks are overdue. */
    @Volatile
    private var waiting = 2

    @Volatile
    private var overdue = 2

    /** Set: the answer to `waiting` or to `mine` instead of the lists. */
    @Volatile
    private var waitingReply: Reply? = null

    @Volatile
    private var mineReply: Reply? = null

    @Volatile
    private var connected = true

    private fun task(name: String, due: LocalDate) = """
        {"name": "$name", "title": "private-title-$name", "state": "Open", "due_date": "$due", "project": null, "department": "Civil",
         "responsible": "$ME", "responsible_name": "Supervisor B", "assigned_by": "$ME", "assigned_by_name": "$ME", "needs_proof": "", "needs_check": false,
         "completed_by": null, "completed_by_name": null, "checked_by": null, "checked_by_name": null, "revision": 3, "kind": "Request",
         "priority": "Medium", "waiting_reason": null, "completion_note": null, "description": null, "proof_file": null,
         "days_late": 0, "due_soon": true, "waits_for_check": false, "can": ["start"]}"""

    private val shift = """[{"name": "DAY", "label": "Day", "start": "07:00", "end": "19:00", "attendance_date": "$today"}]"""

    private val reader = Transport { method, _, _ ->
        val name = method.substringAfterLast('.')
        calls += name
        if (!connected) return@Transport Reply.NoConnection("test")
        when (name) {
            "bootstrap" -> Reply.Answer(200, fields = mapOf(
                "user" to ME, "employee" to "ME",
                "check_in_sites" to """[{"name": "S1", "label": "Pretend Site", "shifts": $shift, "shift_now": "DAY"}]""",
                "sites" to """[{"name": "S1", "label": "Pretend Site", "supervisor": true, "shifts": $shift, "shift_now": "DAY", "assets": []}]""",
            ))
            "my_attendance", "my_records" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            "team" -> Reply.Answer(200, fields = mapOf(
                "workers" to (1..28).joinToString(",", "[", "]") { """{"employee": "W$it", "employee_name": "fake-staff$it", "state": "${if (it <= 24) "Draft" else "Not recorded"}", "can_capture": true}""" },
                "total" to "28", "missing" to "28", "attendance_date" to "$today",
            ))
            "waiting" -> waitingReply ?: Reply.Answer(200, fields = mapOf("items" to (1..waiting).joinToString(",", "[", "]") {
                """{"mark": "${"%032x".format(it)}", "reason": "returned", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "private-doc-$it", "waiting_since": "2026-11-28 21:20:00"}"""
            }))
            "mine" -> mineReply ?: Reply.Answer(200, fields = mapOf(
                "ok" to "true", "level" to "member", "today" to "$today", "counts" to "{}",
                "groups" to """{"overdue": ${(1..overdue).joinToString(",", "[", "]") { task("LATE-$it", today.minusDays(it.toLong())) }}, "today": [${task("NOW-1", today)}], "this_week": [], "later": [], "to_confirm": []}""",
                "given_by_me" to "[]",
            ))
            "people" -> Reply.Answer(200, fields = mapOf("ok" to "true", "people" to """[{"user": "$ME", "label": "Supervisor B", "department": "Civil"}]"""))
            else -> Reply.Answer(404)
        }
    }
    private val none = Transport { _, _, _ -> Reply.NoConnection("test") }

    /** The count of arrivals, as MainActivity hands it to the frame. */
    private var changed by mutableStateOf(0)

    private fun reads(name: String) = calls.count { it == name }

    private fun show(screens: Set<Screen>? = null, settings: AppSettings = AppSettings.DEFAULTS) {
        forgetServerTasks()
        val attendance = ServerAttendance(reader, none, Tracer())
        val inbox = ServerInbox(reader, none, Tracer())
        val tasks = ServerTasks(reader, none, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, settings = settings,
                        attendance = attendance, inbox = inbox, tasks = tasks to ME, screens = screens),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {}, inboxChanged = changed,
                )
            }
        }
    }

    /** One arrival while the app is open (see ServerInboxTest): the frame must see it before the clock is driven on. */
    private fun arrives() {
        compose.runOnUiThread { changed += 1 }
        compose.waitForIdle()
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun place(place: Place) = compose.onNode(hasText(place.label) and isSelectable())

    /** A place's number on the bar as it is spoken ("Inbox: 3"); null when the bar shows none. */
    private fun badge(place: Place): String? = compose.onAllNodes(
        SemanticsMatcher("${place.label}'s number") { it.config.getOrNull(SemanticsProperties.ContentDescription)?.any { d -> d.startsWith("${place.label}:") } == true },
        useUnmergedTree = true,
    ).fetchSemanticsNodes().firstOrNull()?.config?.get(SemanticsProperties.ContentDescription)?.first()

    /** Everything one card says, as a screen reader gets it (the card is one tap target). */
    private fun card(title: String) = reach(compose.onNode(hasText(title) and hasClickAction())).fetchSemanticsNode().config.toString()

    /** B2: one reading, one number. The vault card counts the list the bar's number is the size of, also after an arrival. */
    @Test
    fun theVaultCardAndTheBarSayOneNumberAlsoAfterAnArrival() {
        show()
        waitFor("2 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 2" }
        shown("Waiting for fingerprint")
        // The frame read the list once; Cockpit made no reading of its own.
        assertEquals(1, reads("waiting"))
        // One more waits on the server; an arrival while Cockpit is shown: one more reading, and both say the new number.
        waiting = 3
        arrives()
        waitFor("3 waiting")
        assertEquals("Inbox: 3", badge(Place.INBOX))
        absent("2 waiting")
        assertEquals(2, reads("waiting"))
        // Away and back: no new reading, the same number on both.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("3 waiting")
        assertEquals("Inbox: 3", badge(Place.INBOX))
        assertEquals(2, reads("waiting"))
        // Never a name of what waits.
        absent("private-doc")
        // The list goes unreadable: the bar has no number and the card claims none; said once, by the card, with its own button.
        waitingReply = Reply.NoConnection("no signal")
        arrives()
        waitFor("Could not be read")
        assertEquals(null, badge(Place.INBOX))
        shown("Approvals")
        absent("Waiting for fingerprint")
        absent("Could not check")
        absent("What waits for you")
        assertEquals(1, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        // "Try again" on the card reads again.
        waitingReply = null
        tap("Try again")
        waitFor("3 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" }
    }

    /** S1, S3: `mine` alone, once, for the bar's Tasks number and "Tasks Today"; not again on every return to Cockpit. */
    @Test
    fun tasksTodayIsTheBarsNumberFromOneLightReading() {
        show()
        waitFor("Tasks Today")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 3" }
        val tasks = card("Tasks Today")
        assertTrue(tasks, "2 tasks are past the due date." in tasks && "2 late" in tasks && "1 task to finish today." in tasks && "1 today" in tasks)
        // Counts by kind only: never a task's own words.
        absent("private-title")
        // The person's own tasks only: never the team's board, never the list of people.
        assertEquals(listOf(1, 0, 0), listOf(reads("mine"), reads("board"), reads("people")))
        // Away and back to Cockpit: nothing signalled a change, so nothing is read again.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("Tasks Today")
        assertEquals(1, reads("mine"))
        // Tasks was open (a task may have been done there): its own reading, then the frame's once it is left.
        overdue = 1
        place(Place.TASKS).performClick()
        waitFor("private-title-NOW-1")
        compose.waitForIdle()
        val before = reads("mine")
        place(Place.COCKPIT).performClick()
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 2" }
        waitFor("1 late")
        assertEquals(before + 1, reads("mine"))
        assertEquals(0, reads("board"))
        // The tasks go unreadable: said on the card and named with "Try again"; the bar shows no number.
        mineReply = Reply.NoConnection("no signal")
        arrives()
        waitFor("Your tasks could not be read just now.")
        assertEquals(null, badge(Place.TASKS))
        shown("Could not check: tasks. What is shown may be incomplete.")
        mineReply = null
        tap("Try again")
        waitFor("1 late")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 2" }
    }

    /** S2: a person without Inbox and Tasks causes no reading of them and is never told they could not be checked. */
    @Test
    fun aPersonWithoutInboxOrTasksCausesNoReadingOfThem() {
        waitingReply = Reply.NoConnection("no signal")
        mineReply = Reply.NoConnection("no signal")
        show(screens = setOf(Screen.COCKPIT, Screen.MORE, Screen.MY_ATTENDANCE, Screen.MY_TEAM))
        waitFor("Crew Attendance")
        shown("Up to date.")
        arrives()
        compose.mainClock.advanceTimeBy(2 * INBOX_BURST_MS)
        compose.waitForIdle()
        assertEquals(listOf(0, 0), listOf(reads("waiting"), reads("mine")))
        absent("Could not check")
        absent("could not be read")
        absent("Tasks Today")
        absent("Try again")
        assertEquals(0, compose.onAllNodes(hasText("Inbox") and isSelectable()).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Tasks") and isSelectable()).fetchSemanticsNodes().size)
    }

    /** The same by a module that is off (B43). */
    @Test
    fun aModuleThatIsOffCausesNoReadingEither() {
        show(settings = AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("cockpit", "inbox", "hr"))!!)
        waitFor("2 waiting")
        assertEquals(0, reads("mine"))
        absent("Tasks Today")
        absent("Could not check")
    }

    /** The crew card: the figure once, and a line that says what it counts, never the figure again. */
    @Test
    fun theCrewCardSaysTheFigureOnce() {
        show()
        waitFor("Crew Attendance")
        val crew = card("Crew Attendance")
        assertTrue(crew, "24 / 28" in crew && "Workers marked. Not sent yet." in crew)
        assertFalse(crew, "24 of 28" in crew)
        // The first row: the greeting by the clock, then the site, the date and the time; no title "Cockpit" on the page.
        reach(compose.onNode(hasText("Good ", substring = true) and !hasClickAction())).assertIsDisplayed()
        shown("Pretend Site · ${com.example.erp.core.Format.date(today)} · ")
        assertEquals(0, compose.onAllNodes(hasText("Cockpit") and !isSelectable()).fetchSemanticsNodes().size)
    }

    private fun cockpit(inbox: Reading<List<WaitingItem>>? = null, tasks: Reading<TaskBook>? = null, onOpen: (Lead) -> Unit = {}, onReload: () -> Unit = {}) {
        val attendance = ServerAttendance(reader, none, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                ServerCockpitScreen(attendance, onOpen = onOpen, open = Lead.entries.toSet(), inbox = inbox, tasks = tasks?.let { it to AppSettings.DEFAULTS.tasksCount }, onReload = onReload)
            }
        }
    }

    /** S7: the tasks card through the server's Cockpit with the book read: counts by kind, one tap to Tasks. */
    @Test
    fun theTasksCardThroughTheServersCockpitWithTheBookRead() {
        val book = ServerTasks(reader, none, Tracer()).own()
        assertNotNull(book)
        calls.clear()
        val led = mutableListOf<Lead>()
        cockpit(tasks = Reading(true, book), onOpen = { led += it })
        waitFor("Tasks Today")
        val tasks = card("Tasks Today")
        assertTrue(tasks, "Tasks Today" in tasks && "2 late" in tasks && "1 today" in tasks && "Open all tasks" in tasks)
        absent("private-title")
        // No row for a kind with nothing in it.
        absent("To confirm")
        tap("Tasks Today")
        assertEquals(listOf(Lead.TASKS), led)
        // Cockpit itself asked the server for the attendance only.
        assertEquals(emptyList<String>(), calls.filter { it in setOf("mine", "board", "people", "waiting") })
    }

    /** S7, S6: the book unreadable is said on the card and never shown as none; without a connection with the plain mark. */
    @Test
    fun theTasksCardSaysWhenTheBookCouldNotBeRead() {
        var reloads = 0
        cockpit(tasks = Reading(true, null), onReload = { reloads++ })
        waitFor("Your tasks could not be read just now.")
        val failed = card("Tasks Today")
        assertTrue(failed, StatusKind.BAD.mark in failed && "No task needs you today." !in failed)
        shown("Could not check: tasks. What is shown may be incomplete.")
        // "Try again" asks the frame to read again.
        tap("Try again")
        assertEquals(1, reloads)
    }

    @Test
    fun withoutAConnectionTheTasksCardUsesThePlainMarkNotTheFailureMark() {
        connected = false
        cockpit(tasks = Reading(true, null))
        waitFor("Your tasks could not be read just now.")
        shown("Offline")
        val offline = card("Tasks Today")
        assertTrue(offline, StatusKind.NONE.mark in offline && StatusKind.BAD.mark !in offline)
    }

    /** A reading still on its way is never shown as "could not be read"; and nobody's Inbox means no vault card. */
    @Test
    fun aReadingOnItsWayIsNotAFailureAndTheVaultIsOnlyForWhatWaits() {
        cockpit(inbox = Reading(), tasks = Reading())
        waitFor("Reading your day from the server.")
        compose.waitUntil(WAIT_MS) { reads("team") >= 1 }
        compose.waitForIdle()
        shown("Reading your day from the server.")
        absent("could not be read")
        absent("Could not be read")
    }

    /** B1: nothing waits: no vault card at all; "Up to date." covers it. */
    @Test
    fun nothingWaitingMeansNoVaultCard() {
        cockpit(inbox = Reading(true, emptyList()))
        waitFor("Crew Attendance")
        shown("Up to date.")
        absent("Waiting for fingerprint")
        absent("Nothing waiting")
        absent("Open Inbox")
        absent("Approvals")
    }
}
