package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

/** The people and the task of the path table at the top of Tasks.kt. */
private object Cast {
    val A = TaskPerson("a", Level.MEMBER)
    val C = TaskPerson("c", Level.SUPERVISOR)
    val B = TaskPerson("b", Level.SUPERVISOR, team = setOf("a", "a2"))
    val D = TaskPerson("d", Level.HEAD, departments = setOf("Civil"))
    val D2 = TaskPerson("d2", Level.HEAD, departments = setOf("Electrical"))
    val P = TaskPerson("p", Level.PM, projects = setOf("Project 1"))
    val T = TaskPerson("t", Level.TOP)
    val O = TaskPerson("o", Level.MEMBER)
    val M = TaskPerson("m", Level.MEMBER, departments = setOf("Civil"))
    val N = TaskPerson("n", Level.NO_LOGIN)

    /** Everyone with a login; N has none. */
    val assignable = setOf("a", "a2", "b", "c", "d", "d2", "p", "t", "o", "m")

    val task = TeamTask("TASK-00001", "Clear the drain", TaskState.OPEN, LocalDate.of(2026, 12, 3), "Project 1", "Civil", responsible = "a", assignedBy = "c", revision = 3)
    val done = task.copy(state = TaskState.DONE, needsCheck = true, completedBy = "a")
    val reason = TaskInput(reason = "Supplier is late")
    val newDate = TaskInput(reason = "Supplier is late", dueDate = LocalDate.of(2026, 12, 10))
}

/** One test per row of the path table (R01 to R73), each named by its row. */
@RunWith(Parameterized::class)
class TasksPathTest(private val row: String, private val run: () -> Any?, private val expected: Any?) {
    @Test
    fun row() = assertEquals(row, expected, run())

    companion object {
        private fun act(who: TaskPerson, task: TeamTask, action: TaskAction, input: TaskInput = TaskInput(), revision: Int? = null): Any =
            Tasks.check(who, task, action, input, revision, Cast.assignable)?.code ?: Tasks.next(action, task)

        private val today = LocalDate.of(2026, 11, 30)

        private fun add(who: TaskPerson, task: NewTask): Any = Tasks.checkNew(who, task, Cast.assignable, today)?.code ?: "ok"

        private fun r(row: String, expected: Any?, run: () -> Any?) = arrayOf(row, run, expected)

        @JvmStatic
        @Parameterized.Parameters(name = "{0}")
        fun rows(): List<Array<Any?>> = with(Cast) {
            val x = RefusalCode.NOT_ALLOWED
            val headOffice = task.copy(project = null, department = "Electrical", responsible = "o", assignedBy = "o")
            val new = NewTask("Order helmets", LocalDate.of(2026, 12, 5), responsible = "o", requestId = "req-new-1")
            listOf(
                r("R01 the responsible person sees it", true) { Tasks.canSee(A, task) },
                r("R02 who gave it sees it", true) { Tasks.canSee(C, task) },
                r("R03 the supervisor of the responsible person sees it", true) { Tasks.canSee(B, task) },
                r("R04 the head of its department sees it", true) { Tasks.canSee(D, task) },
                r("R05 the manager of its project sees it", true) { Tasks.canSee(P, task) },
                r("R06 top management sees it", true) { Tasks.canSee(T, task) },
                r("R07 someone else does not", false) { Tasks.canSee(O, task) },
                r("R08 the head of another department does not", false) { Tasks.canSee(D2, task) },
                r("R09 a team member with a department in scope does not", false) { Tasks.canSee(M, task) },
                r("R10 no login sees nothing, even as responsible", false) { Tasks.canSee(N, task.copy(responsible = "n")) },
                r("R11 a project manager does not see head-office work of another department", false) { Tasks.canSee(P, headOffice) },
                r("R12 start from Open", TaskState.WORKING) { act(A, task, TaskAction.START) },
                r("R13 start from Waiting", TaskState.WORKING) { act(A, task.copy(state = TaskState.WAITING), TaskAction.START) },
                r("R14 the supervisor starts it", TaskState.WORKING) { act(B, task, TaskAction.START) },
                r("R15 someone else cannot start it", x) { act(O, task, TaskAction.START) },
                r("R16 a Done task cannot be started", RefusalCode.WRONG_STATE) { act(A, done, TaskAction.START) },
                r("R17 a task without a person cannot be started", RefusalCode.UNASSIGNED) { act(D, task.copy(responsible = null), TaskAction.START) },
                r("R18 waiting needs a reason", RefusalCode.REASON_NEEDED) { act(A, task, TaskAction.WAIT) },
                r("R19 waiting with a reason", TaskState.WAITING) { act(A, task, TaskAction.WAIT, reason) },
                r("R20 a waiting task cannot wait again", RefusalCode.WRONG_STATE) { act(A, task.copy(state = TaskState.WAITING), TaskAction.WAIT, reason) },
                r("R21 someone else cannot set it waiting", x) { act(O, task, TaskAction.WAIT, reason) },
                r("R22 a note is needed and missing", RefusalCode.PROOF_NEEDED) { act(A, task.copy(needsProof = Proof.NOTE), TaskAction.DONE) },
                r("R23 a note is needed and given", TaskState.DONE) { act(A, task.copy(needsProof = Proof.NOTE), TaskAction.DONE, TaskInput(note = "Cleared")) },
                r("R24 a file is needed and missing", RefusalCode.PROOF_NEEDED) { act(A, task.copy(needsProof = Proof.FILE), TaskAction.DONE, TaskInput(note = "Cleared")) },
                r("R25 a manager finishes it for the person", TaskState.DONE) { act(D, task, TaskAction.DONE) },
                r("R26 someone else cannot finish it", x) { act(O, task, TaskAction.DONE) },
                r("R27 a manager confirms what another finished", TaskState.DONE) { act(D, done, TaskAction.CONFIRM) },
                r("R28 who finished it cannot confirm it", x) { act(A, done, TaskAction.CONFIRM) },
                r("R29 a manager who finished it himself cannot confirm it", x) { act(D, done.copy(completedBy = "d"), TaskAction.CONFIRM) },
                r("R30 someone else cannot confirm it", x) { act(O, done, TaskAction.CONFIRM) },
                r("R31 no second check asked", RefusalCode.WRONG_STATE) { act(D, done.copy(needsCheck = false), TaskAction.CONFIRM) },
                r("R32 already confirmed", RefusalCode.WRONG_STATE) { act(D, done.copy(checkedBy = "t"), TaskAction.CONFIRM) },
                r("R33 an Open task cannot be confirmed", RefusalCode.WRONG_STATE) { act(D, task.copy(needsCheck = true), TaskAction.CONFIRM) },
                r("R34 who gave it reopens it", TaskState.OPEN) { act(C, done, TaskAction.REOPEN, reason) },
                r("R35 top management reopens a cancelled one", TaskState.OPEN) { act(T, task.copy(state = TaskState.CANCELLED), TaskAction.REOPEN, reason) },
                r("R36 reopening needs a reason", RefusalCode.REASON_NEEDED) { act(C, done, TaskAction.REOPEN) },
                r("R37 the responsible person cannot reopen it", x) { act(A, done, TaskAction.REOPEN, reason) },
                r("R38 someone else cannot reopen it", x) { act(O, done, TaskAction.REOPEN, reason) },
                r("R39 an Open task cannot be reopened", RefusalCode.WRONG_STATE) { act(C, task, TaskAction.REOPEN, reason) },
                r("R40 who gave it cancels it", TaskState.CANCELLED) { act(C, task, TaskAction.CANCEL, reason) },
                r("R41 the responsible person cannot cancel it", x) { act(A, task, TaskAction.CANCEL, reason) },
                r("R42 someone else cannot cancel it", x) { act(O, task, TaskAction.CANCEL, reason) },
                r("R43 a Done task cannot be cancelled", RefusalCode.WRONG_STATE) { act(C, done, TaskAction.CANCEL, reason) },
                r("R44 cancelling needs a reason", RefusalCode.REASON_NEEDED) { act(C, task, TaskAction.CANCEL) },
                r("R45 a manager gives it to anyone with a login", TaskState.OPEN) { act(D, task, TaskAction.ASSIGN, TaskInput(toUser = "o")) },
                r("R46 a supervisor gives it to their team", TaskState.OPEN) { act(B, task, TaskAction.ASSIGN, TaskInput(toUser = "a2")) },
                r("R47 a supervisor cannot give it outside their team", x) { act(B, task, TaskAction.ASSIGN, TaskInput(toUser = "o")) },
                r("R48 nobody gives it to a person without a login", x) { act(D, task, TaskAction.ASSIGN, TaskInput(toUser = "n")) },
                r("R49 the responsible person cannot take it over themselves", x) { act(A, task, TaskAction.ASSIGN, TaskInput(toUser = "a")) },
                r("R50 someone else cannot take it", x) { act(O, task, TaskAction.ASSIGN, TaskInput(toUser = "o")) },
                r("R51 who gave it moves the date", TaskState.OPEN) { act(C, task, TaskAction.MOVE_DUE, newDate) },
                r("R52 the supervisor moves the date", TaskState.OPEN) { act(B, task, TaskAction.MOVE_DUE, newDate) },
                r("R53 the responsible person cannot move their own date", x) { act(A, task, TaskAction.MOVE_DUE, newDate) },
                r("R54 a task I gave myself, I may move", TaskState.OPEN) { act(A, task.copy(assignedBy = "a"), TaskAction.MOVE_DUE, newDate) },
                r("R55 top management may move its own date", TaskState.OPEN) { act(T, task.copy(responsible = "t"), TaskAction.MOVE_DUE, newDate) },
                r("R56 moving needs the new date", RefusalCode.DATE_NEEDED) { act(C, task, TaskAction.MOVE_DUE, reason) },
                r("R57 someone else cannot move the date", x) { act(O, task, TaskAction.MOVE_DUE, newDate) },
                // D manages every Civil task, so only the "own date" clause refuses this one.
                r("R69 a department head responsible for a task someone else gave cannot move its date", x) { act(D, task.copy(responsible = "d"), TaskAction.MOVE_DUE, newDate) },
                r("R58 a screen older than the task is refused", RefusalCode.CHANGED) { act(A, task, TaskAction.START, revision = 2) },
                r("R59 someone else learns nothing, not even that it changed", x) { act(O, task, TaskAction.START, revision = 2) },
                r("R60 anyone adds a task for themselves", "ok") { add(O, new) },
                r("R61 a team member cannot give a task to another", x) { add(O, new.copy(responsible = "a")) },
                r("R62 a team member cannot add one without a person", x) { add(O, new.copy(responsible = null, department = "Civil")) },
                r("R63 a supervisor gives one to their team", "ok") { add(B, new.copy(responsible = "a")) },
                r("R64 a supervisor cannot give one outside their team", x) { add(B, new) },
                r("R65 a manager adds one without a person for a department", "ok") { add(D, new.copy(responsible = null, department = "Civil")) },
                r("R66 without a person it needs a place", RefusalCode.PLACE_NEEDED) { add(D, new.copy(responsible = null)) },
                r("R67 a task needs a title", RefusalCode.TITLE_NEEDED) { add(D, new.copy(title = "  ")) },
                r("R68 no login adds nothing", x) { add(N, new.copy(responsible = "n")) },
                // The server always asks for a due date, today or later (#169 `check_due_for_new`), after its other checks.
                r("R70 a new task needs a due date", RefusalCode.DATE_NEEDED) { add(O, new.copy(dueDate = null)) },
                r("R71 a new task's due date cannot be in the past", RefusalCode.DATE_NEEDED) { add(O, new.copy(dueDate = today.minusDays(1))) },
                r("R72 a new task may be due today", "ok") { add(O, new.copy(dueDate = today)) },
                r("R73 the due date is checked last", RefusalCode.TITLE_NEEDED) { add(D, new.copy(title = "  ", dueDate = null)) },
                // 1dd261c8: `trail_hidden` as the connection hands it on ("true") and as a yes/no.
                r("R74 a hidden trail says so, never 'Nothing yet'", Tasks.TRAIL_HIDDEN) { Tasks.historyNote(Cast.task.copy(trail = emptyList(), trailHidden = Tasks.trailHidden("true"))) },
                r("R75 a trail shown to the person has its lines", null) {
                    Tasks.historyNote(Cast.task.copy(trail = listOf(TaskStep("added", "c", java.time.LocalDateTime.of(2026, 11, 30, 9, 0))), trailHidden = Tasks.trailHidden(false)))
                },
            )
        }
    }
}

class TasksTest {
    private val today = LocalDate.of(2026, 11, 30)
    private val now = LocalDateTime.of(2026, 11, 30, 9, 15)
    private fun t(name: String, due: LocalDate?, state: TaskState = TaskState.OPEN, responsible: String? = "a", by: String = "b") =
        TeamTask(name, "Task $name", state, due, "Project 1", "Civil", responsible, by)

    @Test
    fun mineIsGroupedOverdueTodayThisWeekLaterAndOnlyWhatStillWaits() {
        val tasks = listOf(
            t("late-2", today.minusDays(2)), t("late-5", today.minusDays(5)), t("today", today, TaskState.WORKING),
            t("week", today.plusDays(6)), t("next-week", today.plusDays(7)), t("none", null, TaskState.WAITING),
            t("finished", today.minusDays(9), TaskState.DONE), t("cancelled", today, TaskState.CANCELLED), t("other", today, responsible = "o"),
        )
        val sections = Tasks.sections(Tasks.lists(Cast.A, tasks, today), today)
        assertEquals(listOf("Overdue (2)", "Today (1)", "This week (1)", "Later (2)"), sections.map { it.heading })
        assertEquals(listOf("late-5", "late-2"), sections[0].tasks.map { it.name }) // the latest first
        assertEquals(listOf("next-week", "none"), sections[3].tasks.map { it.name }) // no date last
        assertEquals(emptyList<TaskSection>(), Tasks.sections(Tasks.lists(Cast.O, emptyList(), today), today))
    }

    @Test
    fun toConfirmIsForAnotherPersonWhoManagesItAndGivenByMeIsWhatOthersStillDo() {
        val finished = t("fixed", today, TaskState.DONE).copy(needsCheck = true, completedBy = "a")
        val tasks = listOf(finished, finished.copy(name = "self", completedBy = "b"), finished.copy(name = "checked", checkedBy = "d"), t("given", today))
        val b = Tasks.lists(Cast.B, tasks, today)
        assertEquals(listOf("fixed"), b.toConfirm.map { it.name })
        assertEquals(listOf("fixed", "given", "self"), b.givenByMe.map { it.name })
        // On the screen one thing appears once: "fixed" waits for my confirmation, so it is not also under "Given by you".
        assertEquals(listOf("To confirm (1)" to listOf("fixed"), "Given by you (2)" to listOf("given", "self")), Tasks.sections(b, today).map { it.heading to it.tasks.map { t -> t.name } })
        // The person who finished it never confirms it.
        assertEquals(emptyList<TeamTask>(), Tasks.lists(Cast.A, tasks, today).toConfirm)
        // Given to myself is mine, not "given by me".
        assertEquals(emptyList<TeamTask>(), Tasks.lists(Cast.B, listOf(t("own", today, responsible = "b")), today).givenByMe)
    }

    @Test
    fun teamIsForSupervisorsAndAboveOnlyTheirSliceOverdueFirstThenByDate() {
        val tasks = listOf(
            t("soon", today.plusDays(1)), t("late", today.minusDays(1)), t("later", today.plusDays(20), responsible = null),
            t("electrical", today.minusDays(3), responsible = "o", by = "o").copy(project = null, department = "Electrical"),
            t("cancelled", today, TaskState.CANCELLED),
        )
        assertNull("a team member has no Team view", Tasks.lists(Cast.A, tasks, today).team)
        assertEquals(listOf("late", "soon", "later"), Tasks.lists(Cast.D, tasks, today).team!!.map { it.name })
        assertEquals(listOf("electrical", "late", "soon", "later"), Tasks.lists(Cast.T, tasks, today).team!!.map { it.name })
        // B sees the team's work and the one B gave without a person yet.
        assertEquals(listOf("late", "soon", "later"), Tasks.lists(Cast.B, tasks, today).team!!.map { it.name })
    }

    @Test
    fun overdueAndDueSoonFollowTheClockPassedIn() {
        val due = t("x", today)
        assertEquals(0, Tasks.daysLate(due, today))
        assertEquals(1, Tasks.daysLate(due, today.plusDays(1)))
        assertTrue(Tasks.dueSoon(due, today))
        assertTrue(Tasks.dueSoon(due, today.minusDays(6)))
        assertFalse(Tasks.dueSoon(due, today.minusDays(7)))
        // A finished task is never late, a task without a date never due.
        assertEquals(0, Tasks.daysLate(due.copy(state = TaskState.DONE), today.plusDays(9)))
        assertFalse(Tasks.dueSoon(due.copy(dueDate = null), today))
        assertEquals(Tone.WRONG to "3 days late", Tasks.badge(due, today.plusDays(3)))
        assertEquals(Tone.WRONG to "1 day late", Tasks.badge(due, today.plusDays(1)))
        assertEquals(Tone.CARE to "Due today", Tasks.badge(due, today))
        assertEquals(Tone.PLAIN to "In progress", Tasks.badge(due.copy(state = TaskState.WORKING), today.minusDays(1)))
        assertEquals(Tone.WAITING to "To confirm", Tasks.badge(due.copy(state = TaskState.DONE, needsCheck = true), today))
        assertEquals(Tone.GOOD to "Confirmed", Tasks.badge(due.copy(state = TaskState.DONE, needsCheck = true, checkedBy = "d"), today))
        assertEquals("Was due 30 Nov 2026 · Worker A", Tasks.rowLine(due, today.plusDays(1), mapOf("a" to "Worker A"), withPerson = true))
        assertEquals("No due date · No person yet", Tasks.rowLine(due.copy(dueDate = null, responsible = null), today, emptyMap(), withPerson = true))
        // Walk F14: "Due today" once per card (the pill says it; the line does not).
        assertEquals("Worker A", Tasks.rowLine(due, today, mapOf("a" to "Worker A"), withPerson = true))
    }

    @Test
    fun theNumberOnTheBarIsMyLateAndTodaysWorkAndWhatWaitsForMyConfirmation() {
        val finished = t("fixed", today, TaskState.DONE, responsible = "a2").copy(needsCheck = true, completedBy = "a2")
        val tasks = listOf(t("late", today.minusDays(1), responsible = "b"), t("today", today, responsible = "b"), t("week", today.plusDays(2), responsible = "b"), finished)
        assertEquals(3, Tasks.count(Tasks.lists(Cast.B, tasks, today), today))
        assertEquals(0, Tasks.count(Tasks.lists(Cast.O, tasks, today), today))
    }

    @Test
    fun theOfferedActionsAreExactlyTheOnesThatWillWork() {
        val task = Cast.task
        assertEquals(setOf(TaskAction.START, TaskAction.WAIT, TaskAction.DONE), Tasks.allowed(Cast.A, task, Cast.assignable))
        assertEquals(setOf(TaskAction.START, TaskAction.WAIT, TaskAction.DONE, TaskAction.CANCEL, TaskAction.ASSIGN, TaskAction.MOVE_DUE), Tasks.allowed(Cast.D, task, Cast.assignable))
        assertEquals(emptySet<TaskAction>(), Tasks.allowed(Cast.O, task, Cast.assignable))
        assertEquals(setOf(TaskAction.CONFIRM, TaskAction.REOPEN), Tasks.allowed(Cast.D, Cast.done, Cast.assignable))
        assertEquals(emptySet<TaskAction>(), Tasks.allowed(Cast.A, Cast.done, Cast.assignable))
    }

    @Test
    fun whatIsMissingIsSaidBeforeTheFingerprint() {
        val task = Cast.task
        assertEquals(RefusalCode.REASON_NEEDED, Tasks.missing(TaskAction.CANCEL, task, TaskInput(reason = "  "))?.code)
        assertEquals("Finishing this task needs a note of what was done.", Tasks.missing(TaskAction.DONE, task.copy(needsProof = Proof.NOTE), TaskInput())?.sentence)
        assertEquals(RefusalCode.NOT_ALLOWED, Tasks.missing(TaskAction.ASSIGN, task, TaskInput())?.code)
        assertEquals(RefusalCode.DATE_NEEDED, Tasks.missing(TaskAction.MOVE_DUE, task, Cast.reason)?.code)
        assertNull(Tasks.missing(TaskAction.START, task, TaskInput()))
        assertEquals(RefusalCode.TITLE_NEEDED, Tasks.missingNew(Level.MEMBER, NewTask("", today, "a", requestId = "r1"), today)?.code)
        assertEquals(RefusalCode.PLACE_NEEDED, Tasks.missingNew(Level.SUPERVISOR, NewTask("Helmets", today, null, requestId = "r1"), today)?.code)
        assertNull(Tasks.missingNew(Level.SUPERVISOR, NewTask("Helmets", today, null, department = "Civil", requestId = "r1"), today))
    }

    @Test
    fun aNewTaskAlwaysHasADueDateTodayOrLaterAndTheSentenceSaysWhichIsWrong() {
        val new = NewTask("Helmets", today, "a", requestId = "r1")
        assertNull(Tasks.dueForNew(today, today))
        assertNull(Tasks.dueForNew(today.plusDays(400), today))
        assertEquals(Refusal(RefusalCode.DATE_NEEDED, "Please give the due date."), Tasks.dueForNew(null, today))
        assertEquals(Refusal(RefusalCode.DATE_NEEDED, "The due date cannot be in the past."), Tasks.dueForNew(today.minusDays(1), today))
        // Said before the fingerprint too, and by the same clock: yesterday's "today" is in the past tomorrow.
        assertEquals("Please give the due date.", Tasks.missingNew(Level.MEMBER, new.copy(dueDate = null), today)?.sentence)
        assertEquals("The due date cannot be in the past.", Tasks.missingNew(Level.MEMBER, new, today.plusDays(1))?.sentence)
        assertEquals("The due date cannot be in the past.", Tasks.checkNew(Cast.A, new, Cast.assignable, today.plusDays(1))?.sentence)
        // The server's code, whichever case it meant, and a moved date that is missing.
        assertEquals("Please give the due date. A new task's due date cannot be in the past.", Tasks.refusal("date_needed").sentence)
        assertEquals("Please give the new due date.", Tasks.missing(TaskAction.MOVE_DUE, Cast.task, Cast.reason)?.sentence)
        assertEquals("Please give the new due date.", Tasks.check(Cast.C, Cast.task, TaskAction.MOVE_DUE, Cast.reason)?.sentence)
    }

    @Test
    fun theFingerprintQuestionSaysWhatIsSignedOnOneSafeLine() {
        val names = mapOf("a" to "Worker A")
        val task = Cast.task.copy(title = "Clear the drain\n‮now")
        assertEquals("Mark as done: Clear the drain now", Tasks.question(TaskAction.DONE, task, TaskInput(), names))
        assertEquals("Give to Worker A: Clear the drain now", Tasks.question(TaskAction.ASSIGN, task, TaskInput(toUser = "a"), names))
        assertEquals("Move the due date to 10 Dec 2026: Clear the drain now", Tasks.question(TaskAction.MOVE_DUE, task, Cast.newDate, names))
        assertEquals("Add a task for No person yet: Helmets", Tasks.questionNew(NewTask("Helmets", today, null, requestId = "r1"), names))
        assertEquals("T".repeat(80), Tasks.question(TaskAction.START, task.copy(title = "T".repeat(300)), TaskInput(), names).substringAfter(": "))
    }

    @Test
    fun theServersRefusalCodesGetTheAppsOwnSentenceAndAnUnknownOneChangesNothing() {
        for (code in RefusalCode.entries.filter { it.wire.isNotEmpty() }) assertEquals(code, Tasks.refusal(code.wire).code)
        assertEquals(RefusalCode.UNKNOWN, Tasks.refusal("something_new").code)
        assertEquals(RefusalCode.UNKNOWN, Tasks.refusal("").code)
        assertEquals(RefusalCode.UNKNOWN, Tasks.refusal(null).code)
        assertEquals("The server refused this.", Tasks.refusal("x").sentence)
        // The server's words for levels, states and proofs.
        assertEquals(Level.HEAD, Level.of("head"))
        assertEquals(Level.HEAD, Level.of("Department head"))
        assertEquals(Level.MEMBER, Level.of("chief"))
        assertEquals(TaskState.WORKING, TaskState.of("In progress"))
        assertNull(TaskState.of("Paused"))
        assertEquals(Proof.NONE, Proof.of(null))
        assertEquals(Proof.FILE, Proof.of("File"))
        assertEquals(listOf("start", "wait", "done", "confirm", "reopen", "cancel", "assign", "move_due"), TaskAction.entries.map { it.wire })
    }

    @Test
    fun theTrailSaysWhoDidWhatWhen() {
        val names = mapOf("b" to "Supervisor B", "a" to "Worker A")
        assertEquals("Given to Worker A by Supervisor B, Today, 08:15", Tasks.stepLine(TaskStep("assign", "b", now.minusHours(1), toValue = "a"), names, now))
        assertEquals("Due date moved from 3 Dec 2026 to 10 Dec 2026 by Supervisor B, Today, 08:15", Tasks.stepLine(TaskStep("move_due", "b", now.minusHours(1), "Late", "2026-12-03", "2026-12-10"), names, now))
        assertEquals("Due date moved from soon to 10 Dec 2026 by x, Today, 08:15", Tasks.stepLine(TaskStep("move_due", "x", now.minusHours(1), "Late", "soon", "2026-12-10"), names, now))
        assertEquals("Changed by Worker A, Today, 08:15", Tasks.stepLine(TaskStep("rename", "a", now.minusHours(1)), names, now))
        assertEquals(Tasks.MAX_TEXT, Tasks.clean("x".repeat(900))!!.length)
        assertNull(Tasks.clean("  \n "))
    }
}
