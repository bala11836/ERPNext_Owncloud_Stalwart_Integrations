package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Format
import com.example.erp.core.NewTask
import com.example.erp.core.Proof
import com.example.erp.core.RefusalCode
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskLists
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import com.example.erp.core.TaskState
import com.example.erp.core.Tasks
import com.example.erp.core.TeamTask
import com.example.erp.core.Tone
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.UUID

/** Every tap in Tasks that changes something outside the screen. All are required. */
class TasksActions(
    /** Asks for the fingerprint, showing [what] is signed; [done] gets true only after a real match. Nothing is sent without it. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /** #169 `act`: [revision] is the version the screen showed, so the server refuses an action on an older one. */
    val act: (name: String, revision: Int, action: TaskAction, input: TaskInput) -> TaskResult,
    /** #169 `add`. The task carries its request ID; a retry sends the same one (main checks it since #202). */
    val add: (NewTask) -> TaskResult,
)

/**
 * The unsent new task and its request ID, held outside the Tasks screens by whoever shows them (like HR's [HrDraft]),
 * so leaving the page or the place and coming back keeps both. A send that got no answer locks the task exactly as
 * it was sent: it can only be tried again (the same content with the same ID) or discarded, so one ID never goes
 * with two contents. A new ID is made only after the server answered: saved, or refused (then nothing was made
 * with it). In memory only. Main's `add` checks the ID since #202 (the same ID again answers the first answer); the
 * screens still run against a stand-in, so the page promises nothing yet: it says the task may already have been
 * added and to look in Mine before trying again.
 */
class TaskDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    /** What is typed on the New task page; its title and description as typed. Null: nothing typed yet. */
    var form by mutableStateOf<NewTask?>(null)

    /** Sent without an answer: it may exist on the server already. */
    var unanswered by mutableStateOf<NewTask?>(null)
        private set
    var requestId by mutableStateOf(newId())
        private set

    fun lost(sent: NewTask) {
        unanswered = sent
    }

    /** The server answered without making it: what was typed stays, with a new ID. */
    fun refused() {
        requestId = newId()
        unanswered = null
    }

    /** Saved, or discarded by the person: start again empty, with a new ID. */
    fun done() {
        refused()
        form = null
    }
}

private enum class TasksView(val word: String) { MINE("Mine"), TEAM("Team") }

private enum class TasksStep { LIST, TASK, ACTION, ADD, RESULT }

private fun kind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

/** The kinds of small step of B50. A step is small only on the person's own task (they are its responsible person): on anyone else's it is a step for someone else and is always signed (A7). */
private val SMALL_STEPS = setOf(TaskAction.START, TaskAction.WAIT)

private const val NO_CONNECTION = "No connection. This is the last copy. Changing a task needs a connection."

/**
 * Tasks: the work given to the person, and for supervisors and above their team's work (Mine | Team), as the
 * server's design in #169 defines it. The buttons on a task are exactly the server's `can` for this person; every
 * action and every new task is signed with the fingerprint, whose question says what is signed. What is missing
 * (a reason, the note a task asks for) is said before the fingerprint. Without a connection nothing is changed;
 * nothing is shown as saved before the server said so; a task changed since it was opened is refused and looked at again.
 *
 * @param me the person's level and scope as the server sends them (#169 `mine` and `board`).
 * @param names each user's name as people know it.
 * @param people the users this person may give a task to (#169 `people`).
 */
@Composable
fun TasksScreen(
    me: TaskPerson, lists: TaskLists, names: Map<String, String>, people: List<String>, now: LocalDateTime, online: Boolean, actions: TasksActions,
    draft: TaskDraft = remember { TaskDraft() },
    settings: AppSettings = AppSettings.DEFAULTS,
) {
    val today = now.toLocalDate()
    var view by rememberSaveable { mutableStateOf(TasksView.MINE) }
    var step by rememberSaveable { mutableStateOf(TasksStep.LIST) }
    var openName by rememberSaveable { mutableStateOf<String?>(null) }
    var action by rememberSaveable { mutableStateOf<TaskAction?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<TaskResult?>(null) }
    var resultTitle by remember { mutableStateOf("") }
    // A fingerprint question is open: a second tap asks and sends nothing, and the button shows it (same words, switched off).
    var busy by remember { mutableStateOf(false) }

    // Small steps (start, waiting, a task for oneself) are signed only where the setting asks for it (B50); every other
    // step, and every one for someone else, always is.
    val signs = { small: Boolean -> !small || settings.tasksSmallStepFingerprint }
    fun signed(what: String, small: Boolean, go: () -> Unit) {
        if (busy) return
        if (!signs(small)) return go()
        busy = true
        actions.sign(what) { signed, why -> busy = false; if (signed) go() else trouble = why }
    }
    val forMe = { new: NewTask -> me.user.isNotEmpty() && new.responsible != null && new.responsible == me.user }
    val smallStep = { target: TeamTask, step: TaskAction -> step in SMALL_STEPS && me.user.isNotEmpty() && target.responsible != null && target.responsible == me.user }

    val task = lists.all().firstOrNull { it.name == openName }
    val toAdd = { trouble = null; step = TasksStep.ADD }
    val toList = { step = TasksStep.LIST; openName = null; action = null; result = null; trouble = null }
    val toTask = { step = TasksStep.TASK; action = null; result = null; trouble = null }
    val open = { name: String -> openName = name; toTask() }

    fun send(target: TeamTask, chosen: TaskAction, input: TaskInput) {
        // A second tap that was already on its way when the first one was answered: the page it came from is gone.
        if (busy || step != TasksStep.ACTION) return
        val missing = Tasks.missing(chosen, target, input)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.question(chosen, target, input, names), small = smallStep(target, chosen)) {
            resultTitle = target.title
            result = actions.act(target.name, target.revision, chosen, input)
            step = TasksStep.RESULT
        }
    }

    // "Try again" of an unanswered task: a second tap close to the last one, or to the lost answer, is the same tap twice,
    // also when no fingerprint is asked (a task for oneself, B50 off), so it is never sent twice (second review, 30 Nov).
    val gap = remember { RetryGap() }

    fun add(new: NewTask, again: Boolean = false) {
        // A second tap: while the fingerprint is asked, after the page was left, or on "Add" once the task is locked as sent.
        if (busy || step != TasksStep.ADD || (draft.unanswered != null && !again)) return
        if (again && gap.tooSoon()) return
        // "Try again" sends what was sent, unchecked: a task due "today" retried after midnight is the server's to answer.
        val missing = if (again) null else Tasks.missingNew(me.level, new, today)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.questionNew(new, names), small = forMe(new)) {
            gap.mark()
            when (val answer = actions.add(new)) {
                is TaskResult.Saved -> {
                    draft.done()
                    resultTitle = new.title
                    result = answer
                    step = TasksStep.RESULT
                }
                is TaskResult.Refused -> {
                    draft.refused()
                    trouble = answer.refusal.sentence + " Nothing was added."
                }
                // No answer (a timeout too): it may exist. The page locks it as sent until it is tried again or discarded.
                TaskResult.NoConnection -> {
                    draft.lost(new)
                    gap.mark()
                    trouble = null
                }
            }
        }
    }

    val chosen = action
    val shown = result
    when {
        step == TasksStep.RESULT && shown != null -> {
            BackHandler(onBack = toList)
            ResultPage(resultTitle, shown, stillThere = task != null, onBack = toList, onTask = toTask)
        }
        // Without a connection an open action falls back to the task, which says that nothing can be changed now.
        step == TasksStep.ACTION && task != null && chosen != null && online && chosen in task.can -> {
            BackHandler(onBack = toTask)
            ActionPage(task, chosen, people, names, today, trouble, signs(smallStep(task, chosen)), busy, onBack = toTask) { send(task, chosen, it) }
        }
        // The page stays without a connection too; what was typed and its request ID are in the draft.
        step == TasksStep.ADD -> {
            BackHandler(onBack = toList)
            val unanswered = draft.unanswered
            if (unanswered != null) {
                UnansweredPage(unanswered, me, names, online, trouble, signs(forMe(unanswered)), busy, onBack = toList, onRetry = { add(unanswered, again = true) }, onDiscard = { draft.done(); toList() })
            } else {
                AddPage(me, people, names, today, online, draft, trouble, busy, signs = { signs(forMe(it)) }, onBack = toList) { add(it) }
            }
        }
        (step == TasksStep.TASK || step == TasksStep.ACTION) && task != null -> {
            BackHandler(onBack = toList)
            TaskPage(task, names, now, online, onBack = toList) { trouble = null; action = it; step = TasksStep.ACTION }
        }
        else -> TasksPage {
            Text("Tasks", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val team = lists.team
            if (team != null) ViewSwitch(view) { view = it }
            if (!online) Notice(StatusKind.NONE, NO_CONNECTION)
            // A task that left the list while it was open (finished, given away, no longer mine to see).
            if (openName != null && task == null) Notice(StatusKind.INFO, "That task is no longer in your list.")
            if (view == TasksView.TEAM && team != null) {
                Notice(StatusKind.INFO, "As ${me.level.label.lowercase()} you see ${me.level.sees}, besides your own.")
                if (team.isEmpty()) Notice(StatusKind.OK, "Nothing is open in your team.")
                for (row in team) TaskRow(row, today, names, withPerson = true) { open(row.name) }
            } else {
                val sections = Tasks.sections(lists, today)
                if (sections.isEmpty()) {
                    val empty = "Nothing is given to you now. Work given to you appears here, overdue first."
                    if (online) ActionMessage(StatusKind.OK, empty, "New task", toAdd) else Notice(StatusKind.OK, empty)
                } else if (online) {
                    OutlineButton("New task", toAdd)
                }
                for (section in sections) {
                    Eyebrow(section.heading)
                    for (row in section.tasks) TaskRow(row, today, names, withPerson = row.responsible != me.user) { open(row.name) }
                }
            }
        }
    }
}

/** Every Tasks screen is one scrolling page in one readable column, so nothing is squeezed at any size. */
@Composable
private fun TasksPage(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/** Mine | Team, side by side; one under the other with large text. */
@Composable
private fun ViewSwitch(current: TasksView, onChoose: (TasksView) -> Unit) {
    @Composable
    fun button(view: TasksView, modifier: Modifier) {
        if (view == current) MainButton(view.word, { onChoose(view) }, modifier) else OutlineButton(view.word, { onChoose(view) }, modifier)
    }
    if (LocalDensity.current.fontScale > 1.3f) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { for (view in TasksView.entries) button(view, Modifier) }
    } else {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { for (view in TasksView.entries) button(view, Modifier.weight(1f)) }
    }
}

@Composable
private fun TaskRow(task: TeamTask, today: LocalDate, names: Map<String, String>, withPerson: Boolean, onOpen: () -> Unit) {
    val (tone, word) = Tasks.badge(task, today)
    RowCard(R.drawable.ic_today, task.title, Tasks.rowLine(task, today, names, withPerson), pill = kind(tone) to word, onClick = onOpen)
}

@Composable
internal fun Fact(label: String, value: String) {
    Text(label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Text(value, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
}

@Composable
private fun TaskPage(task: TeamTask, names: Map<String, String>, now: LocalDateTime, online: Boolean, onBack: () -> Unit, onAction: (TaskAction) -> Unit) = TasksPage {
    val today = now.toLocalDate()
    TopBar(onBack = onBack)
    Text(task.title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    val (tone, word) = Tasks.badge(task, today)
    val due = Tasks.dueLine(task, today)
    Status(kind(tone), if (due == word) word else "$word · $due")
    task.description?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    task.waitingReason?.takeIf { task.state == TaskState.WAITING }?.let { Notice(StatusKind.WAIT, "Waiting for: $it") }
    Panel {
        Fact("State", task.state.wire)
        Fact("Responsible", Tasks.name(task.responsible, names))
        Fact("Given by", Tasks.name(task.assignedBy, names))
        Fact("Project", task.project ?: "None (head-office work)")
        Fact("Department", task.department ?: "None")
        Fact("Kind and priority", "${task.kind} · ${task.priority}")
        Fact("To finish it", listOfNotNull(task.needsProof.words ?: "Nothing more is needed.", "A second person confirms it.".takeIf { task.needsCheck }).joinToString(" "))
        task.completedBy?.let { Fact("Finished by", Tasks.name(it, names) + task.completionNote?.let { note -> ": $note" }.orEmpty()) }
        task.checkedBy?.let { Fact("Confirmed by", Tasks.name(it, names)) }
    }
    Eyebrow("What happened so far")
    Panel {
        Tasks.historyNote(task)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
        if (!task.trailHidden) for (line in task.trail) {
            Text(Tasks.stepLine(line, names, now), style = MaterialTheme.typography.bodyLarge)
            line.reason?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        }
    }
    // The buttons are the server's list for this person now, in a fixed order; a file cannot be attached in the app yet.
    val can = TaskAction.entries.filter { it in task.can && !(it == TaskAction.DONE && task.needsProof == Proof.FILE) }
    when {
        !online -> Notice(StatusKind.NONE, "Needs a connection. Nothing can be changed now.")
        else -> {
            if (TaskAction.DONE in task.can && task.needsProof == Proof.FILE) Notice(StatusKind.INFO, "Finishing this task needs a file or a photo. Adding one is not in the app yet; finish it on the web.")
            if (can.isEmpty()) Notice(StatusKind.INFO, "You can follow this task. Its person and the people who manage it change it.")
            val main = can.firstOrNull { it != TaskAction.CANCEL }
            for (each in can) {
                when (each) {
                    main -> MainButton(each.label, { onAction(each) })
                    TaskAction.CANCEL -> OutlineButton(each.label, { onAction(each) }, danger = true)
                    else -> OutlineButton(each.label, { onAction(each) })
                }
            }
        }
    }
}

@Composable
private fun ActionPage(task: TeamTask, action: TaskAction, people: List<String>, names: Map<String, String>, today: LocalDate, trouble: String?, signs: Boolean, busy: Boolean, onBack: () -> Unit, onSend: (TaskInput) -> Unit) {
    // In memory only, like everything a person types.
    var text by remember(task.name, action) { mutableStateOf("") }
    var toUser by remember(task.name, action) { mutableStateOf<String?>(null) }
    var due by remember(task.name, action) { mutableStateOf(maxOf(task.dueDate ?: today, today)) }
    // The person who has it now is not a choice, so "nobody" is said of what is left, and then nothing can be signed.
    val choices = people.filter { it != task.responsible }
    val nothingToSign = action == TaskAction.ASSIGN && choices.isEmpty()
    TasksPage {
        TopBar(onBack = onBack)
        Text(action.label, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text(task.title, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Notice(StatusKind.INFO, Tasks.explain(action))
        when (action) {
            TaskAction.DONE -> ReasonField(text, { text = it.take(Tasks.MAX_TEXT) }, if (task.needsProof == Proof.NOTE) "What was done (needed)" else "What was done (optional)")
            TaskAction.ASSIGN -> {
                Eyebrow("Who does it")
                if (choices.isEmpty()) Notice(StatusKind.INFO, "There is nobody else you may give this task to.")
                for (user in choices) Choice(Tasks.name(user, names), user == toUser, { toUser = user })
            }
            TaskAction.MOVE_DUE -> Stepper("New due date", Format.date(due), "1 day earlier", "1 day later", { if (due.isAfter(today)) due = due.minusDays(1) }, { due = due.plusDays(1) })
            else -> Unit
        }
        if (action.needsReason) ReasonField(text, { text = it.take(Tasks.MAX_TEXT) }, "Reason (needed)")
        if (trouble != null) Notice(StatusKind.WARN, trouble)
        if (!nothingToSign) MainButton(if (signs) "${action.label} with your fingerprint" else action.label, {
            val typed = Tasks.clean(text)
            onSend(
                TaskInput(
                    reason = typed.takeIf { action.needsReason },
                    note = typed.takeIf { action == TaskAction.DONE },
                    toUser = toUser.takeIf { action == TaskAction.ASSIGN },
                    dueDate = due.takeIf { action == TaskAction.MOVE_DUE },
                ),
            )
        }, enabled = !busy)
        OutlineButton("Back to the task", onBack)
    }
}

@Composable
private fun AddPage(
    me: TaskPerson, people: List<String>, names: Map<String, String>, today: LocalDate, online: Boolean, draft: TaskDraft, trouble: String?, busy: Boolean,
    signs: (NewTask) -> Boolean, onBack: () -> Unit, onAdd: (NewTask) -> Unit,
) {
    // What is typed lives in the draft, so it survives leaving the page; title and description are kept as typed.
    val form = draft.form ?: NewTask("", today.plusDays(Tasks.SOON_DAYS), me.user.takeIf { it in people } ?: people.firstOrNull(), requestId = draft.requestId)
    val edit = { changed: NewTask -> draft.form = changed }
    val places = me.projects.isNotEmpty() || me.departments.isNotEmpty()
    // A new task always has a due date, today or later: the server's rule (#169 `check_due_for_new`), not a setting.
    val due = form.dueDate ?: today
    TasksPage {
        TopBar(onBack = onBack)
        Text("New task", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        OutlinedTextField(form.title, { edit(form.copy(title = it.take(140))) }, Modifier.fillMaxWidth(), label = { Text("What is to be done (needed)") }, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
        ReasonField(form.description.orEmpty(), { edit(form.copy(description = it.take(Tasks.MAX_TEXT))) }, "More about it (optional)")
        Stepper("Due date", Format.date(due), "1 day earlier", "1 day later", { if (due.isAfter(today)) edit(form.copy(dueDate = due.minusDays(1))) }, { edit(form.copy(dueDate = due.plusDays(1))) })
        Eyebrow("Who does it")
        for (user in people) Choice(if (user == me.user) "You" else Tasks.name(user, names), form.responsible == user, { edit(form.copy(responsible = user)) })
        // Only supervisors and above leave a task without a person, and then it needs a place where someone sees it.
        if (me.level.leads && places) Choice("No person yet", form.responsible == null, { edit(form.copy(responsible = null)) })
        if (me.projects.isNotEmpty()) {
            Eyebrow("Project")
            Choice("None (head-office work)", form.project == null, { edit(form.copy(project = null)) })
            for (each in me.projects.sorted()) Choice(each, form.project == each, { edit(form.copy(project = each)) })
        }
        if (me.departments.isNotEmpty()) {
            Eyebrow("Department")
            Choice("None", form.department == null, { edit(form.copy(department = null)) })
            for (each in me.departments.sorted()) Choice(each, form.department == each, { edit(form.copy(department = each)) })
        }
        Eyebrow("To finish it")
        Choice("Nothing more", form.needsProof == Proof.NONE, { edit(form.copy(needsProof = Proof.NONE)) })
        Choice("A note of what was done", form.needsProof == Proof.NOTE, { edit(form.copy(needsProof = Proof.NOTE)) })
        Choice("A file or a photo", form.needsProof == Proof.FILE, { edit(form.copy(needsProof = Proof.FILE)) })
        SwitchRow("A second person confirms it", "Someone who manages the task checks it after it is done.", form.needsCheck, { edit(form.copy(needsCheck = it)) })
        if (trouble != null) Notice(StatusKind.WARN, trouble)
        if (online) {
            MainButton(if (signs(form)) "Add with your fingerprint" else "Add", {
                onAdd(form.copy(title = Tasks.clean(form.title).orEmpty(), description = form.description?.let { Tasks.clean(it) }, dueDate = due, requestId = draft.requestId))
            }, enabled = !busy)
        } else {
            Notice(StatusKind.NONE, "No connection: you can add it when you have signal.")
        }
        OutlineButton("Do not add", onBack)
    }
}

/**
 * A new task sent without an answer: shown as it was sent, locked, so trying again sends exactly it with its ID.
 * Until the screens talk to main's `add` (which checks the ID since #202), the page does not say that a second try
 * is safe: it says where to look first.
 */
@Composable
private fun UnansweredPage(sent: NewTask, me: TaskPerson, names: Map<String, String>, online: Boolean, trouble: String?, signs: Boolean, busy: Boolean, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text("New task", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Notice(StatusKind.WARN, "No answer from the server, so this task may already have been added. Look in Mine before you try again: if it is there, discard this one.")
    Panel {
        Fact("What is to be done", sent.title)
        Fact("Who does it", if (sent.responsible == me.user) "You" else Tasks.name(sent.responsible, names))
        Fact("Due date", sent.dueDate?.let { Format.date(it) } ?: "No due date")
    }
    if (trouble != null) Notice(StatusKind.WARN, trouble)
    if (online) MainButton(if (signs) "Try again with your fingerprint" else "Try again", onRetry, enabled = !busy) else Notice(StatusKind.NONE, "No connection: you can try again when you have signal.")
    Text("Discarding drops it from this phone only. The first try may already have added it: look in your list before you add it again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    OutlineButton("Discard", onDiscard, danger = true)
}

@Composable
private fun ResultPage(title: String, result: TaskResult, stillThere: Boolean, onBack: () -> Unit, onTask: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    when (result) {
        is TaskResult.Saved -> Notice(StatusKind.OK, result.sentence)
        is TaskResult.Refused -> {
            val changed = result.refusal.code == RefusalCode.CHANGED
            // "Changed" may follow a retry whose first try was saved, so it never claims that nothing was saved.
            if (changed) Notice(StatusKind.WARN, result.refusal.sentence) else RefusalNotice(result.refusal.sentence + " Nothing was changed.")
            if (changed && stillThere) MainButton("Look at it again", onTask)
        }
        // A timeout is "no connection" too: the step may have reached the server.
        TaskResult.NoConnection -> Notice(StatusKind.NONE, "No connection, so it may not have been saved. Look at the task again when you have signal.")
    }
    if (stillThere && !(result is TaskResult.Refused && result.refusal.code == RefusalCode.CHANGED)) OutlineButton("Back to the task", onTask)
    OutlineButton("Back to the list", onBack)
}
