package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/*
 * Tasks: the work a person was given, and for supervisors and above their team's work (the owner's decision of
 * 29 November 2026: the phone's bar has a Tasks place with Mine | Team). The rules follow the server's design in
 * the owner's draft pull request #169 (P121 step 1, module `team_tasks`, `rules.py`) word for word, so the phone
 * and the Desk cannot disagree. The server decides; these rules let the stand-in behave like it and let a screen
 * say what is missing before anything is sent. A screen shows only the actions the server lists in `can`.
 *
 * PATH TABLE (every way in; one test per row in TasksTest.kt, `TasksPathTest`).
 * The people: A Worker A (team member, responsible); C Supervisor C (gave the task, nobody reports to C);
 * B Supervisor B (A and A2 report to B); D Department head D (Civil); D2 Department head D2 (Electrical);
 * P Project manager P (Project 1); T Top management T; O Worker O (team member, not related: the different person);
 * M Worker M (team member with Civil in their scope, which opens nothing below the management levels);
 * N Worker N (no login). The task: Open, Project 1, Civil, responsible A, given by C, revision 3.
 *
 * | Row | Who                                   | Action, state, input                  | Expected                   |
 * |-----|---------------------------------------|---------------------------------------|----------------------------|
 * | R01 | A (responsible)                       | sees it                               | yes                        |
 * | R02 | C (gave it)                           | sees it                               | yes                        |
 * | R03 | B (A reports to B)                    | sees it                               | yes                        |
 * | R04 | D (head of its department)            | sees it                               | yes                        |
 * | R05 | P (manager of its project)            | sees it                               | yes                        |
 * | R06 | T                                     | sees it                               | yes                        |
 * | R07 | O (different person)                  | sees it                               | no                         |
 * | R08 | D2 (head of another department)       | sees it                               | no                         |
 * | R09 | M (Civil in scope, team member)       | sees it                               | no                         |
 * | R10 | N (no login), even as responsible     | sees it                               | no                         |
 * | R11 | P, head-office task of Electrical     | sees it                               | no                         |
 * | R12 | A                                     | start, Open                           | In progress                |
 * | R13 | A                                     | start, Waiting                        | In progress                |
 * | R14 | B (manages through the team)          | start, Open                           | In progress                |
 * | R15 | O                                     | start                                 | not_allowed                |
 * | R16 | A                                     | start, Done                           | wrong_state                |
 * | R17 | D                                     | start, no person yet                  | unassigned                 |
 * | R18 | A                                     | wait, no reason                       | reason_needed              |
 * | R19 | A                                     | wait, with reason                     | Waiting                    |
 * | R20 | A                                     | wait, Waiting                         | wrong_state                |
 * | R21 | O                                     | wait, with reason                     | not_allowed                |
 * | R22 | A                                     | done, needs a note, none              | proof_needed               |
 * | R23 | A                                     | done, needs a note, with note         | Done                       |
 * | R24 | A                                     | done, needs a file, none              | proof_needed               |
 * | R25 | D (manager, for A)                    | done                                  | Done                       |
 * | R26 | O                                     | done                                  | not_allowed                |
 * | R27 | D                                     | confirm, Done by A, check asked       | Done (confirmed)           |
 * | R28 | A (finished it, does not manage it)   | confirm                               | not_allowed                |
 * | R29 | D, who finished it himself            | confirm                               | not_allowed                |
 * | R30 | O                                     | confirm                               | not_allowed                |
 * | R31 | D                                     | confirm, no check asked               | wrong_state                |
 * | R32 | D                                     | confirm, already confirmed            | wrong_state                |
 * | R33 | D                                     | confirm, Open                         | wrong_state                |
 * | R34 | C                                     | reopen, Done, with reason             | Open                       |
 * | R35 | T                                     | reopen, Cancelled, with reason        | Open                       |
 * | R36 | C                                     | reopen, no reason                     | reason_needed              |
 * | R37 | A                                     | reopen, with reason                   | not_allowed                |
 * | R38 | O                                     | reopen, with reason                   | not_allowed                |
 * | R39 | C                                     | reopen, Open                          | wrong_state                |
 * | R40 | C                                     | cancel, with reason                   | Cancelled                  |
 * | R41 | A                                     | cancel, with reason                   | not_allowed                |
 * | R42 | O                                     | cancel, with reason                   | not_allowed                |
 * | R43 | C                                     | cancel, Done                          | wrong_state                |
 * | R44 | C                                     | cancel, no reason                     | reason_needed              |
 * | R45 | D                                     | assign to O (anyone with a login)     | Open (state kept)          |
 * | R46 | B                                     | assign to A2 (B's team)               | Open                       |
 * | R47 | B                                     | assign to O (not B's team)            | not_allowed                |
 * | R48 | D                                     | assign to N (no login)                | not_allowed                |
 * | R49 | A                                     | assign to themselves (did not give)   | not_allowed                |
 * | R50 | O                                     | assign to themselves                  | not_allowed                |
 * | R51 | C                                     | move_due, date and reason             | Open (state kept)          |
 * | R52 | B (manages)                           | move_due                              | Open                       |
 * | R53 | A (responsible, did not give it)      | move_due                              | not_allowed                |
 * | R54 | A, who gave the task to themselves    | move_due                              | Open                       |
 * | R55 | T, responsible for it                 | move_due                              | Open                       |
 * | R56 | C                                     | move_due, no date                     | date_needed                |
 * | R57 | O                                     | move_due                              | not_allowed                |
 * | R69 | D, responsible for a Civil task C gave| move_due (D manages it, is not top)   | not_allowed                |
 * | R58 | A                                     | start, older revision                 | changed                    |
 * | R59 | O                                     | start, older revision                 | not_allowed (access first) |
 * | R60 | O                                     | add for themselves                    | ok                         |
 * | R61 | O                                     | add for A                             | not_allowed                |
 * | R62 | O                                     | add with no person                    | not_allowed                |
 * | R63 | B                                     | add for A (team)                      | ok                         |
 * | R64 | B                                     | add for O (not the team)              | not_allowed                |
 * | R65 | D                                     | add, no person, department Civil      | ok                         |
 * | R66 | D                                     | add, no person, no place              | place_needed               |
 * | R67 | D                                     | add, no title                         | title_needed               |
 * | R68 | N                                     | add for themselves                    | not_allowed                |
 * | R70 | O                                     | add for themselves, no due date       | date_needed                |
 * | R71 | O                                     | add for themselves, due yesterday     | date_needed                |
 * | R72 | O                                     | add for themselves, due today         | ok                         |
 * | R73 | D                                     | add, no title and no due date         | title_needed (date last)   |
 * | R74 | O (whom `trace_visible_to` leaves out)| opens a task: `trail_hidden: true`     | "The history of this task  |
 * |     |                                       | with an empty trail (1dd261c8)        | is not shown to you."      |
 * | R75 | A (whom it names)                     | opens the same task                   | the trail's lines          |
 *
 * The lists, the clock, the offered actions and the server's refusal codes have their own tests in `TasksTest`.
 * Restart, damaged records and two people at once are the server's (revision check, `changed`); a phone holds no
 * task between starts in step 1 (no offline store for tasks yet).
 *
 * THE CALLS (#169 `api.py`, all for the signed-in person only; path
 * `/api/method/erpnext_drive_integrations.team_tasks.api.<name>`):
 * - GET `mine`: ok, level, today, counts {open, due_soon, overdue, to_confirm}, groups {overdue, today, this_week,
 *   later, to_confirm}, given_by_me. Every task carries days_late, due_soon, waits_for_check and `can`.
 * - GET `board(project, department, person)`: level, numbers, grid, by_person, tasks, scope {projects, departments}.
 * - GET `task(name)`: one task with its trail (step, by, at, reason, from_value, to_value) and `can`; since #218
 *   1dd261c8 the trail only for the people `trace_visible_to` names, everyone else an empty one with `trail_hidden`.
 * - GET `people`: the people I may give a task to (user, label, department).
 * - POST `add(title, description, kind, priority, due_date, project, department, responsible, needs_proof,
 *   needs_check, chat_room, chat_event)`: ok, name. The due date is always needed, today or later (`date_needed`;
 *   owner, 30 November 2026). With `chat_room` and `chat_event` the task is made from that chat message: managers
 *   only, one task per message (a second call answers with the first), and the task links back to the message.
 * - POST `act(name, action, reason, note, proof_file, to_user, due_date, revision)`: ok, task.
 * A refusal is an answer `{ok: false, code, message}`; the app shows its own fixed sentence for the code (and says that nothing was changed).
 */

/** The six levels, from the person's designation (#169). [wire] is the server's code. */
enum class Level(val wire: String, val label: String, val sees: String) {
    TOP("top", "Top management", "every task"),
    HEAD("head", "Department head", "the tasks of your departments, in every project"),
    PM("pm", "Project manager", "the tasks of every department in your projects"),
    SUPERVISOR("supervisor", "Site supervisor or engineer", "the tasks of the people who report to you"),
    MEMBER("member", "Team member", "your own tasks and the ones you gave"),
    NO_LOGIN("none", "No login", "nothing"),
    ;

    val manager: Boolean get() = this == TOP || this == HEAD || this == PM

    /** Supervisors and above have the Mine | Team switch, and may add a task without a person yet. */
    val leads: Boolean get() = manager || this == SUPERVISOR

    companion object {
        /** An unknown level counts as team member, as on the server. */
        fun of(wire: String?): Level = entries.firstOrNull { it.wire == wire || it.label == wire } ?: MEMBER
    }
}

enum class TaskState(val wire: String) {
    OPEN("Open"), WORKING("In progress"), WAITING("Waiting"), DONE("Done"), CANCELLED("Cancelled");

    val pending: Boolean get() = this == OPEN || this == WORKING || this == WAITING

    companion object {
        /** An unknown state is no state: such a task is not shown as workable. */
        fun of(wire: String?): TaskState? = entries.firstOrNull { it.wire == wire }
    }
}

/** What finishing a task needs (#169 `needs_proof`). */
enum class Proof(val wire: String, val words: String?) {
    NONE("", null), NOTE("Note", "Finishing needs a note of what was done."), FILE("File", "Finishing needs a file or a photo.");

    companion object {
        fun of(wire: String?): Proof = entries.firstOrNull { it.wire == (wire ?: "") } ?: NONE
    }
}

private val PENDING = setOf(TaskState.OPEN, TaskState.WORKING, TaskState.WAITING)

/** The eight actions of #169: the states each is allowed from and the state it leads to (null keeps it). */
enum class TaskAction(val wire: String, val label: String, val from: Set<TaskState>, val to: TaskState?, val needsReason: Boolean = false) {
    START("start", "Start", setOf(TaskState.OPEN, TaskState.WAITING), TaskState.WORKING),
    WAIT("wait", "Set to waiting", setOf(TaskState.OPEN, TaskState.WORKING), TaskState.WAITING, needsReason = true),
    DONE("done", "Mark as done", PENDING, TaskState.DONE),
    CONFIRM("confirm", "Confirm it is done", setOf(TaskState.DONE), null),
    REOPEN("reopen", "Reopen", setOf(TaskState.DONE, TaskState.CANCELLED), TaskState.OPEN, needsReason = true),
    CANCEL("cancel", "Cancel the task", PENDING, TaskState.CANCELLED, needsReason = true),
    ASSIGN("assign", "Give to a person", PENDING, null),
    MOVE_DUE("move_due", "Move the due date", PENDING, null, needsReason = true),
}

/** The server's refusal codes (#169 `api.py`), each with the app's own sentence. */
enum class RefusalCode(val wire: String, val sentence: String) {
    NOT_ALLOWED("not_allowed", "You may not do this to this task."),
    // A retry after a lost answer also lands here (the first try raised the revision), so it must not say "nothing was saved".
    CHANGED("changed", "This task changed since you opened it; your own step may already have been saved. Look at it again."),
    WRONG_STATE("wrong_state", "This task cannot take this step now."),
    REASON_NEEDED("reason_needed", "Please give the reason."),
    PROOF_NEEDED("proof_needed", "Finishing this task needs what it asks for."),
    UNASSIGNED("unassigned", "This task has no person yet. Give it to someone first."),
    // One code for both of the server's cases: a moved date that is missing, and a new task's date missing or in the past.
    DATE_NEEDED("date_needed", "Please give the due date. A new task's due date cannot be in the past."),
    TITLE_NEEDED("title_needed", "A task needs a title."),
    PLACE_NEEDED("place_needed", "A task without a person needs a project or a department, so someone sees it."),
    BAD_VALUE("bad_value", "Something in this task is not a value the server knows."),
    UNKNOWN_ACTION("unknown_action", "The server does not know this action."),
    UNKNOWN("", "The server refused this."),
}

data class Refusal(val code: RefusalCode, val sentence: String = code.sentence)

/** One line of a task's trail: who did what, when and why (#169 `Team Task Step`). [by] is the person's user. */
data class TaskStep(val step: String, val by: String, val at: LocalDateTime, val reason: String? = null, val fromValue: String? = null, val toValue: String? = null)

/** A task as the server sends it (#169 `Team Task`). People are their users; [can] is the server's list for me now. */
data class TeamTask(
    val name: String,
    val title: String,
    val state: TaskState,
    val dueDate: LocalDate?,
    val project: String? = null,
    val department: String? = null,
    val responsible: String? = null,
    val assignedBy: String? = null,
    val needsProof: Proof = Proof.NONE,
    val needsCheck: Boolean = false,
    val completedBy: String? = null,
    val checkedBy: String? = null,
    val revision: Int = 0,
    val description: String? = null,
    val kind: String = "Request",
    val priority: String = "Medium",
    val waitingReason: String? = null,
    val completionNote: String? = null,
    val trail: List<TaskStep> = emptyList(),
    val can: Set<TaskAction> = emptySet(),
    /** `trail_hidden` (1dd261c8): the server answers the trail only to the people `trace_visible_to` names. */
    val trailHidden: Boolean = false,
)

/** The person the rules decide for (#169 `rules.person`): level, projects and departments, the users who report to them. */
data class TaskPerson(val user: String, val level: Level, val projects: Set<String> = emptySet(), val departments: Set<String> = emptySet(), val team: Set<String> = emptySet())

/** What an action carries besides the task: the fields of #169 `act`. */
data class TaskInput(val reason: String? = null, val note: String? = null, val hasFile: Boolean = false, val toUser: String? = null, val dueDate: LocalDate? = null)

/**
 * A task to add (#169 `add`). Kind and priority are left to the server's defaults (Request, Medium). The server
 * always asks for [dueDate], today or later; it is nullable here only so the rule can say that it is missing.
 * [requestId] is the one ID of this new task, and a retry after a lost answer sends the same. Main's `add` takes it
 * as `request_id` since #202 (the same ID again after a saved call answers its first answer); until the screens are connected to it,
 * they say that it may already have been added and to look before trying again, and promise nothing more.
 * [chatRoom] and [chatEvent] are the server's `chat_room` and `chat_event`: both set when the task is made from a
 * chat message (the room's ID and the message's), both null otherwise.
 */
data class NewTask(
    val title: String,
    val dueDate: LocalDate?,
    val responsible: String?,
    val project: String? = null,
    val department: String? = null,
    val needsProof: Proof = Proof.NONE,
    val needsCheck: Boolean = false,
    val description: String? = null,
    val requestId: String,
    val chatRoom: String? = null,
    val chatEvent: String? = null,
)

/** What the server said. Nothing counts as done until it said so. */
sealed interface TaskResult {
    /** [task] is the task as it is now (null after adding one). */
    data class Saved(val task: TeamTask?, val sentence: String) : TaskResult
    data class Refused(val refusal: Refusal) : TaskResult
    data object NoConnection : TaskResult
}

/** What one person's Tasks place shows: their own, what waits for their confirmation, what they gave, and the team (null below supervisor). */
data class TaskLists(val mine: List<TeamTask>, val toConfirm: List<TeamTask>, val givenByMe: List<TeamTask>, val team: List<TeamTask>?) {
    fun all(): List<TeamTask> = (mine + toConfirm + givenByMe + team.orEmpty()).distinctBy { it.name }
}

data class TaskSection(val heading: String, val tasks: List<TeamTask>)

object Tasks {
    /** "Due soon" and "this week" are the next 7 days, as on the server. */
    const val SOON_DAYS = 7L
    const val MAX_TEXT = 500
    private const val NEW_DATE = "Please give the new due date."

    // --- who sees what -----------------------------------------------------------------------------------------

    fun own(who: TaskPerson, task: TeamTask): Boolean = who.user.isNotEmpty() && (who.user == task.responsible || who.user == task.assignedBy)

    /** The part of everyone's tasks this person's level opens, their own aside (#169 `in_slice`). */
    fun inSlice(who: TaskPerson, task: TeamTask): Boolean = when {
        who.level == Level.TOP -> true
        who.level.manager && ((task.department != null && task.department in who.departments) || (task.project != null && task.project in who.projects)) -> true
        else -> who.level.leads && task.responsible != null && task.responsible in who.team
    }

    fun canSee(who: TaskPerson, task: TeamTask): Boolean = who.level != Level.NO_LOGIN && who.user.isNotEmpty() && (own(who, task) || inSlice(who, task))

    /** May this person direct the task: give it, move its date, cancel, confirm, reopen. */
    fun manages(who: TaskPerson, task: TeamTask): Boolean = who.level != Level.NO_LOGIN && (who.user == task.assignedBy || inSlice(who, task))

    /** A manager gives to anyone with a login; a supervisor to their team or themselves; anyone else only a task they gave, to themselves. */
    fun mayAssignTo(who: TaskPerson, task: TeamTask, toUser: String?, assignable: Set<String>): Boolean = when {
        toUser == null || toUser !in assignable -> false
        who.level.manager && manages(who, task) -> true
        who.level == Level.SUPERVISOR && manages(who, task) -> toUser == who.user || toUser in who.team
        else -> toUser == who.user && who.user == task.assignedBy
    }

    // --- who may do what ---------------------------------------------------------------------------------------

    /**
     * Null when this person may take this action on this task now; otherwise the refusal, in the server's order:
     * access, a stale screen, the state, the reason, then the action's own rule.
     */
    fun check(who: TaskPerson, task: TeamTask, action: TaskAction, input: TaskInput = TaskInput(), revision: Int? = null, assignable: Set<String> = emptySet()): Refusal? {
        if (!canSee(who, task)) return Refusal(RefusalCode.NOT_ALLOWED, "You do not have access to this task.")
        if (revision != null && revision != task.revision) return Refusal(RefusalCode.CHANGED)
        if (task.state !in action.from) return Refusal(RefusalCode.WRONG_STATE, "A task that is \"${task.state.wire}\" cannot take this step.")
        if (action.needsReason && input.reason.isNullOrBlank()) return Refusal(RefusalCode.REASON_NEEDED)
        val responsible = who.user == task.responsible
        return when (action) {
            TaskAction.START, TaskAction.WAIT, TaskAction.DONE -> when {
                task.responsible == null -> Refusal(RefusalCode.UNASSIGNED)
                !responsible && !manages(who, task) -> Refusal(RefusalCode.NOT_ALLOWED, "Only the responsible person or a manager of this task may do this.")
                action == TaskAction.DONE -> proof(task, input)
                else -> null
            }
            TaskAction.ASSIGN -> if (mayAssignTo(who, task, input.toUser, assignable)) null else Refusal(RefusalCode.NOT_ALLOWED, "You cannot give this task to that person.")
            TaskAction.CONFIRM -> when {
                !task.needsCheck -> Refusal(RefusalCode.WRONG_STATE, "This task needs no second check.")
                task.checkedBy != null -> Refusal(RefusalCode.WRONG_STATE, "This task was already confirmed.")
                !manages(who, task) || who.user == task.completedBy -> Refusal(RefusalCode.NOT_ALLOWED, "A second person who manages this task confirms it.")
                else -> null
            }
            TaskAction.MOVE_DUE -> when {
                input.dueDate == null -> Refusal(RefusalCode.DATE_NEEDED, NEW_DATE)
                !manages(who, task) || (responsible && who.user != task.assignedBy && who.level != Level.TOP) ->
                    Refusal(RefusalCode.NOT_ALLOWED, "The due date is moved by the person who gave the task or a manager.")
                else -> null
            }
            TaskAction.REOPEN, TaskAction.CANCEL -> if (manages(who, task)) null else Refusal(RefusalCode.NOT_ALLOWED, "Only the person who gave the task or a manager of it may do this.")
        }
    }

    private fun proof(task: TeamTask, input: TaskInput): Refusal? = when {
        task.needsProof == Proof.NOTE && input.note.isNullOrBlank() -> Refusal(RefusalCode.PROOF_NEEDED, "Finishing this task needs a note of what was done.")
        task.needsProof == Proof.FILE && !input.hasFile -> Refusal(RefusalCode.PROOF_NEEDED, "Finishing this task needs a file or a photo.")
        else -> null
    }

    /** What the person typed or chose is missing: said before the fingerprint, so nothing incomplete is signed. Who may is the server's. */
    fun missing(action: TaskAction, task: TeamTask, input: TaskInput): Refusal? = when {
        action.needsReason && input.reason.isNullOrBlank() -> Refusal(RefusalCode.REASON_NEEDED)
        action == TaskAction.DONE -> proof(task, input)
        action == TaskAction.ASSIGN && input.toUser == null -> Refusal(RefusalCode.NOT_ALLOWED, "Choose the person first.")
        action == TaskAction.MOVE_DUE && input.dueDate == null -> Refusal(RefusalCode.DATE_NEEDED, NEW_DATE)
        else -> null
    }

    /** The state after an allowed action. */
    fun next(action: TaskAction, task: TeamTask): TaskState = action.to ?: task.state

    /** The actions that will work for this person now, as the server lists them in `can` (#169 `allowed_actions`). */
    fun allowed(who: TaskPerson, task: TeamTask, assignable: Set<String>): Set<TaskAction> = TaskAction.entries.filter { action ->
        if (action == TaskAction.ASSIGN) task.state.pending && assignable.any { mayAssignTo(who, task, it, assignable) }
        else check(who, task, action, TaskInput(reason = "-", note = "-", hasFile = true, dueDate = LocalDate.of(1970, 1, 1))) == null // not LocalDate.EPOCH: Android's Java lacks it (crash on the Samsung, 30 Nov)
    }.toSet()

    /**
     * A new task always has a due date, today or later (owner, 30 November 2026; #169 `check_due_for_new`). Not a
     * setting: the server refuses anything else with `date_needed`. Null when the date is fine.
     */
    fun dueForNew(due: LocalDate?, today: LocalDate): Refusal? = when {
        due == null -> Refusal(RefusalCode.DATE_NEEDED, "Please give the due date.")
        due.isBefore(today) -> Refusal(RefusalCode.DATE_NEEDED, "The due date cannot be in the past.")
        else -> null
    }

    /** Only what the person must fill in themselves, the due date last as on the server; whether they may give it to that person is the server's. */
    fun missingNew(level: Level, task: NewTask, today: LocalDate): Refusal? = when {
        level == Level.NO_LOGIN -> Refusal(RefusalCode.NOT_ALLOWED, "You cannot add tasks.")
        task.title.isBlank() -> Refusal(RefusalCode.TITLE_NEEDED)
        task.responsible == null && !level.leads -> Refusal(RefusalCode.NOT_ALLOWED, "A task you add needs a person. Managers may leave it without one.")
        task.responsible == null && task.project == null && task.department == null -> Refusal(RefusalCode.PLACE_NEEDED)
        else -> dueForNew(task.dueDate, today)
    }

    /** May this person add this task (#169 `check_new`, then `check_due_for_new`)? Null when they may. */
    fun checkNew(who: TaskPerson, task: NewTask, assignable: Set<String>, today: LocalDate): Refusal? {
        if (who.level == Level.NO_LOGIN || who.user.isEmpty()) return Refusal(RefusalCode.NOT_ALLOWED, "You cannot add tasks.")
        if (task.title.isBlank()) return Refusal(RefusalCode.TITLE_NEEDED)
        val probe = TeamTask("", task.title, TaskState.OPEN, task.dueDate, task.project, task.department, task.responsible, who.user)
        if (task.responsible != null && !mayAssignTo(who, probe, task.responsible, assignable)) return Refusal(RefusalCode.NOT_ALLOWED, "You cannot give a task to that person.")
        return missingNew(who.level, task, today)
    }

    /** The server's refusal code as the app's own refusal: an unknown code says only that nothing was changed. */
    fun refusal(code: String?): Refusal = Refusal(RefusalCode.entries.firstOrNull { it.wire.isNotEmpty() && it.wire == code } ?: RefusalCode.UNKNOWN)

    // --- dates, by the clock passed in -------------------------------------------------------------------------

    fun daysLate(task: TeamTask, today: LocalDate): Long {
        val due = task.dueDate ?: return 0
        return if (task.state.pending && due.isBefore(today)) ChronoUnit.DAYS.between(due, today) else 0
    }

    fun dueSoon(task: TeamTask, today: LocalDate): Boolean {
        val due = task.dueDate ?: return false
        return task.state.pending && !due.isBefore(today) && due.isBefore(today.plusDays(SOON_DAYS))
    }

    fun waitsForCheck(task: TeamTask): Boolean = task.state == TaskState.DONE && task.needsCheck && task.checkedBy == null

    // --- the lists ---------------------------------------------------------------------------------------------

    /** Overdue first (the latest first), then by due date (none last), then by name. */
    fun sorted(tasks: List<TeamTask>, today: LocalDate): List<TeamTask> =
        tasks.sortedWith(compareByDescending<TeamTask> { daysLate(it, today) }.thenBy { it.dueDate ?: LocalDate.MAX }.thenBy { it.name })

    /** What this person's Tasks place shows, cut from everything the stand-in holds as the server's `mine` and `board` do. */
    fun lists(who: TaskPerson, tasks: List<TeamTask>, today: LocalDate): TaskLists {
        val counted = { t: TeamTask -> t.state.pending || waitsForCheck(t) }
        return TaskLists(
            mine = sorted(tasks.filter { who.user.isNotEmpty() && it.responsible == who.user && it.state.pending }, today),
            toConfirm = sorted(tasks.filter { waitsForCheck(it) && canSee(who, it) && manages(who, it) && it.completedBy != who.user }, today),
            givenByMe = sorted(tasks.filter { who.user.isNotEmpty() && it.assignedBy == who.user && it.responsible != who.user && counted(it) }, today),
            team = if (who.level.leads) sorted(tasks.filter { canSee(who, it) && counted(it) }, today) else null,
        )
    }

    /** "Mine" in its groups, as both screens show them: overdue, today, this week, later; then to confirm and given by me. Empty groups are left out. */
    fun sections(lists: TaskLists, today: LocalDate): List<TaskSection> {
        val weekEnd = today.plusDays(SOON_DAYS)
        val mine = sorted(lists.mine.filter { it.state.pending }, today)
        val overdue = mine.filter { daysLate(it, today) > 0 }
        val todays = mine.filter { it.dueDate == today }
        val week = mine.filter { it.dueDate != null && it.dueDate.isAfter(today) && it.dueDate.isBefore(weekEnd) }
        val later = mine - (overdue + todays + week).toSet()
        return listOf(
            TaskSection("Overdue", overdue), TaskSection("Today", todays), TaskSection("This week", week), TaskSection("Later", later),
            // One thing appears once (owner, 29 November 2026): what waits for my confirmation is not also under "Given by you".
            TaskSection("To confirm", lists.toConfirm), TaskSection("Given by you", lists.givenByMe.filter { given -> lists.toConfirm.none { it.name == given.name } }),
        ).filter { it.tasks.isNotEmpty() }.map { it.copy(heading = "${it.heading} (${it.tasks.size})") }
    }

    /** The number on the bar: my work that is overdue or due today, and what waits for my confirmation; which of them is a setting (B51). */
    fun count(lists: TaskLists, today: LocalDate, parts: List<String> = AppSettings.DEFAULTS.tasksCount): Int =
        lists.mine.count { ("overdue" in parts && daysLate(it, today) > 0) || ("today" in parts && it.state.pending && it.dueDate == today) } +
            if ("to_confirm" in parts) lists.toConfirm.size else 0

    // --- the words ---------------------------------------------------------------------------------------------

    private fun days(n: Long) = if (n == 1L) "1 day" else "$n days"

    /** The task's state in words, with how urgent it is; always a word, never a colour alone. */
    fun badge(task: TeamTask, today: LocalDate): Pair<Tone, String> {
        val late = daysLate(task, today)
        return when {
            late > 0 -> Tone.WRONG to "${days(late)} late"
            task.state.pending && task.dueDate == today -> Tone.CARE to "Due today"
            waitsForCheck(task) -> Tone.WAITING to "To confirm"
            task.state == TaskState.DONE -> Tone.GOOD to (if (task.checkedBy != null) "Confirmed" else "Done")
            task.state == TaskState.WAITING -> Tone.WAITING to "Waiting"
            else -> Tone.PLAIN to task.state.wire
        }
    }

    fun dueLine(task: TeamTask, today: LocalDate): String {
        val due = task.dueDate ?: return "No due date"
        val late = daysLate(task, today)
        return when {
            late > 0 -> "Was due ${Format.date(due)}"
            due == today -> "Due today"
            else -> "Due ${Format.date(due)}"
        }
    }

    fun name(user: String?, names: Map<String, String>): String = user?.let { names[it] ?: it } ?: "No person yet"

    fun rowLine(task: TeamTask, today: LocalDate, names: Map<String, String>, withPerson: Boolean): String =
        // The pill already says "Due today": the line does not say it again (walk F14).
        listOfNotNull(dueLine(task, today).takeIf { it != badge(task, today).second }, name(task.responsible, names).takeIf { withPerson }).joinToString(" · ")

    const val TRAIL_HIDDEN = "The history of this task is not shown to you."

    /**
     * `task`'s `trail_hidden` as the server sends it: yes/no, or "true" as the connection hands every field on (#218
     * 1dd261c8: the trail only for the people the setting `trace_visible_to` names; everyone else an empty trail).
     */
    fun trailHidden(value: Any?): Boolean = value == true || value == "true"

    /**
     * What the history part says instead of its lines: the trail is not shown to this person, or there is none yet;
     * null when there are lines to show. A hidden trail is never "Nothing yet": that would say nothing happened.
     */
    fun historyNote(task: TeamTask): String? = when {
        task.trailHidden -> TRAIL_HIDDEN
        task.trail.isEmpty() -> "Nothing yet."
        else -> null
    }

    /** One line of the trail in words. */
    fun stepLine(step: TaskStep, names: Map<String, String>, now: LocalDateTime): String {
        val what = when (step.step) {
            "added" -> "Added"
            TaskAction.ASSIGN.wire -> "Given to ${name(step.toValue, names)}"
            TaskAction.START.wire -> "Started"
            TaskAction.WAIT.wire -> "Set to waiting"
            TaskAction.DONE.wire -> "Finished"
            TaskAction.CONFIRM.wire -> "Confirmed"
            TaskAction.REOPEN.wire -> "Reopened"
            TaskAction.CANCEL.wire -> "Cancelled"
            TaskAction.MOVE_DUE.wire -> "Due date moved" + (step.fromValue?.let { " from ${dateWords(it)}" } ?: "") + (step.toValue?.let { " to ${dateWords(it)}" } ?: "")
            else -> "Changed"
        }
        return "$what by ${name(step.by, names)}, ${Format.dateTime(step.at, now)}"
    }

    /** The trail keeps dates as the server wrote them ("2026-12-03"); anything else is shown as it is, never hidden. */
    private fun dateWords(text: String): String = try {
        Format.date(LocalDate.parse(text))
    } catch (e: java.time.format.DateTimeParseException) {
        text
    }

    /** What the fingerprint question says: the touch signs exactly this, on one short line. */
    fun question(action: TaskAction, task: TeamTask, input: TaskInput, names: Map<String, String>): String {
        val what = when (action) {
            TaskAction.ASSIGN -> "Give to ${Inbox.short(name(input.toUser, names))}"
            TaskAction.MOVE_DUE -> "Move the due date to ${input.dueDate?.let { Format.date(it) } ?: "?"}"
            else -> action.label
        }
        return "$what: ${Inbox.short(task.title)}"
    }

    fun questionNew(task: NewTask, names: Map<String, String>): String =
        "Add a task for ${Inbox.short(name(task.responsible, names))}: ${Inbox.short(task.title)}"

    /** What the action will do, and whether this person can take it back, said before the fingerprint. */
    fun explain(action: TaskAction): String = when (action) {
        TaskAction.START -> "The task is shown as in progress."
        TaskAction.WAIT -> "The task waits. The reason is shown to everyone who sees it."
        TaskAction.DONE -> "The task is finished. Only the person who gave it or a manager of it can reopen it."
        TaskAction.CONFIRM -> "You confirm that it was done. This cannot be taken back here; a manager can reopen the task."
        TaskAction.REOPEN -> "The task opens again. Its finish and its confirmation are cleared."
        TaskAction.CANCEL -> "The task is cancelled with your reason. It is kept, never deleted, and a manager can reopen it."
        TaskAction.ASSIGN -> "The chosen person becomes responsible for it."
        TaskAction.MOVE_DUE -> "The new date and your reason stay on the task's history."
    }

    fun saved(action: TaskAction, after: TeamTask?, names: Map<String, String>): String = when (action) {
        TaskAction.ASSIGN -> "Given to ${name(after?.responsible, names)}."
        TaskAction.MOVE_DUE -> "The due date is now ${after?.dueDate?.let { Format.date(it) } ?: "changed"}."
        TaskAction.CONFIRM -> "Confirmed."
        else -> "Saved. The task is now ${after?.state?.wire ?: action.to?.wire ?: "changed"}."
    }

    /** A text the person typed, as it is sent: one line, limited length, null when empty. */
    fun clean(text: String): String? = Mails.oneLine(text.trim()).take(MAX_TEXT).ifEmpty { null }
}
