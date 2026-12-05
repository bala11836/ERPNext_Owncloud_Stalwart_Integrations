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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Format
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.NewTask
import com.example.erp.core.Opened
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

/** Every tap in Tasks that reaches outside the screen. All are required; each answers through its `done`, on the main thread. */
class TasksActions(
    /** Asks for the fingerprint, showing [what] is signed; [done] gets true only after a real match. Nothing is sent without it. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /**
     * `act`: [revision] is the version the screen showed, so the server refuses an action on an older one. The same
     * task, version, action and input is one request with one request ID, so Try again is done once.
     */
    val act: (name: String, revision: Int, action: TaskAction, input: TaskInput, done: (TaskResult) -> Unit) -> Unit,
    /** `add`: the task carries its request ID; Try again sends the same task with the same ID. */
    val add: (NewTask, done: (TaskResult) -> Unit) -> Unit,
    /** `task`: the task's own page, with its history and the actions the server allows now. */
    val open: (name: String, done: (Opened) -> Unit) -> Unit,
)

/**
 * The unsent new task and its request ID, held outside the Tasks screens by whoever shows them (like HR's [HrDraft]),
 * so leaving the page or the place and coming back keeps both. A send locks the task exactly as it was sent from the
 * moment it leaves until the server answered (also when the place is left meanwhile and the answer never read): it can
 * only be tried again (the same content with the same ID, which the server does once, P157) or
 * discarded, so one ID never goes with two contents. A new ID is made only after the server answered: saved, or
 * refused (then nothing was made with it). In memory only, wiped at sign-out.
 */
class TaskDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    /** What is typed on the New task page; its title and description as typed. Null: nothing typed yet. */
    var form by mutableStateOf<NewTask?>(null)

    /** Sent without an answer: it may exist on the server already. */
    var unanswered by mutableStateOf<NewTask?>(null)
        private set

    /** Why the last send got no answer, said on the locked page. */
    var why by mutableStateOf<String?>(null)
        private set
    var requestId by mutableStateOf(newId())
        private set

    /** A send of it is still running (its answer may never be read): Discard waits, as the server may be adding it now. */
    var inFlight by mutableStateOf(false)

    fun lost(sent: NewTask, sentence: String) {
        unanswered = sent
        why = sentence
    }

    /** The server answered without making it: what was typed stays, with a new ID. */
    fun refused() {
        requestId = newId()
        unanswered = null
        why = null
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
private const val TASK_SENDING = "Sending. Wait for the answer."

/** A refusal's sentence, saying once that nothing was done. */
private fun nothingDone(sentence: String, words: String = "Nothing was changed.") = if (sentence.contains("nothing was", ignoreCase = true)) sentence else "$sentence $words"

/** One action as it was sent, for Try again: exactly the same again. */
private class Sent(val task: TeamTask, val action: TaskAction, val input: TaskInput)

/**
 * Tasks: the work given to the person, and for supervisors and above their team's work (Mine | Team), as the
 * server's design defines it (#218 `team_tasks`). The buttons on a task are exactly the server's `can` for this person,
 * read when the task is opened (`task`); every action and every new task is signed with the fingerprint, whose question
 * says what is signed. What is missing (a reason, the note a task asks for) is said before the fingerprint. Without a
 * connection nothing is changed; nothing is shown as saved before the server said so; a lost answer is tried again as
 * the same request; a task changed since it was opened is refused and looked at again.
 *
 * @param me the person's user, level and scope as the server sends them (`mine` and `board`).
 * @param names each user's name as people know it.
 * @param people the users this person may give a task to (`people`).
 * @param onReload reads the lists again (the real server); null for the stand-in.
 */
@Composable
fun TasksScreen(
    me: TaskPerson, lists: TaskLists, names: Map<String, String>, people: List<String>, now: LocalDateTime, online: Boolean, actions: TasksActions,
    draft: TaskDraft = remember { TaskDraft() },
    settings: AppSettings = AppSettings.DEFAULTS,
    onReload: (() -> Unit)? = null,
) {
    val today = now.toLocalDate()
    var view by rememberSaveable { mutableStateOf(TasksView.MINE) }
    var step by rememberSaveable { mutableStateOf(TasksStep.LIST) }
    var openName by rememberSaveable { mutableStateOf<String?>(null) }
    var action by rememberSaveable { mutableStateOf<TaskAction?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<TaskResult?>(null) }
    var resultTitle by remember { mutableStateOf("") }
    // The open task's page as `task` answered it, and a count that reads it again.
    var detail by remember { mutableStateOf<Opened?>(null) }
    var detailVersion by remember { mutableIntStateOf(0) }
    var sent by remember { mutableStateOf<Sent?>(null) }
    // A fingerprint question is open: a second tap asks and sends nothing, and the button shows it (same words, switched off).
    var busy by remember { mutableStateOf(false) }
    // A request is on its way: nothing else is sent, and Back waits for the answer.
    var sending by remember { mutableStateOf(false) }

    // Small steps (start, waiting, a task for oneself) are signed only where the setting asks for it (B50); every other
    // step, and every one for someone else, always is.
    val signs = { small: Boolean -> !small || settings.tasksSmallStepFingerprint }
    fun signed(what: String, small: Boolean, go: () -> Unit) {
        if (busy || sending) return
        if (!signs(small)) return go()
        busy = true
        actions.sign(what) { signed, why -> busy = false; if (signed) go() else trouble = why }
    }
    val forMe = { new: NewTask -> me.user.isNotEmpty() && new.responsible != null && new.responsible == me.user }
    val smallStep = { target: TeamTask, step: TaskAction -> step in SMALL_STEPS && me.user.isNotEmpty() && target.responsible != null && target.responsible == me.user }

    val task = (detail as? Opened.Task)?.task?.takeIf { it.name == openName }
    LaunchedEffect(openName, detailVersion) {
        val name = openName ?: return@LaunchedEffect
        detail = null
        // Opened twice quickly: only the answer to the last reading is shown, never an older one that came later.
        val asked = detailVersion
        actions.open(name) { if (openName == name && detailVersion == asked) detail = it }
    }
    val toAdd = { trouble = null; step = TasksStep.ADD }
    val toList = { if (!sending) { step = TasksStep.LIST; openName = null; action = null; result = null; trouble = null } }
    val toTask = { if (!sending) { step = TasksStep.TASK; action = null; trouble = null } }
    // The task's page read again: after an answer, its version and its buttons may have changed.
    val reread = { if (!sending) { toTask(); result = null; detailVersion++ } }
    val open = { name: String -> openName = name; toTask(); detailVersion++ }

    // "Try again" of a request without its answer: a second tap close to the last one, or to the lost answer, is the same
    // tap twice, also when no fingerprint is asked (B50 off), so it is never sent twice (second review, 30 Nov).
    val gap = remember { RetryGap() }

    fun go(each: Sent) {
        sent = each
        resultTitle = each.task.title
        sending = true
        actions.act(each.task.name, each.task.revision, each.action, each.input) { answer ->
            sending = false
            if (answer is TaskResult.Lost || answer == TaskResult.NoConnection) gap.mark()
            result = answer
            step = TasksStep.RESULT
        }
    }

    fun send(target: TeamTask, chosen: TaskAction, input: TaskInput) {
        // A second tap that was already on its way when the first one was answered: the page it came from is gone.
        if (busy || sending || step != TasksStep.ACTION) return
        val missing = Tasks.missing(chosen, target, input)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.question(chosen, target, input, names), small = smallStep(target, chosen)) { go(Sent(target, chosen, input)) }
    }

    /** Try again: exactly what was sent, so the server knows it by its request ID and does it once. */
    fun again() {
        val each = sent ?: return
        if (busy || sending || step != TasksStep.RESULT || gap.tooSoon()) return
        signed(Tasks.question(each.action, each.task, each.input, names), small = smallStep(each.task, each.action)) { gap.mark(); go(each) }
    }

    fun add(new: NewTask, again: Boolean = false) {
        // A second tap: while the fingerprint is asked, after the page was left, or on "Add" once the task is locked as sent.
        // Also while a send from before the place was left still runs: a second one beside it would clear its flag early.
        if (busy || sending || draft.inFlight || step != TasksStep.ADD || (draft.unanswered != null && !again)) return
        if (again && gap.tooSoon()) return
        // "Try again" sends what was sent, unchecked: a task due "today" retried after midnight is the server's to answer.
        val missing = if (again) null else Tasks.missingNew(me.level, new, today)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.questionNew(new, names), small = forMe(new)) {
            gap.mark()
            sending = true
            // Locked as sent before it leaves: leaving the place ends the screen's work with it, and the answer is then
            // never read. Back in the place, the task comes back locked, so only the same content with the same ID can
            // follow. The lock is in memory only: after a crash or kill, retyping it makes a second task (cleanup 2.69).
            draft.lost(new, NO_ANSWER)
            actions.add(new) { answer ->
                sending = false
                when (answer) {
                    is TaskResult.Saved -> {
                        draft.done()
                        resultTitle = new.title
                        result = answer
                        step = TasksStep.RESULT
                    }
                    is TaskResult.Refused -> {
                        draft.refused()
                        trouble = nothingDone(answer.refusal.sentence, "Nothing was added.")
                    }
                    // No answer (a timeout too): it may exist. The page locks it as sent until it is tried again or discarded.
                    is TaskResult.Lost -> { draft.lost(new, answer.sentence); gap.mark(); trouble = null }
                    TaskResult.NoConnection -> { draft.lost(new, NOT_SENT); gap.mark(); trouble = null }
                }
            }
        }
    }

    val chosen = action
    val shown = result
    when {
        step == TasksStep.RESULT && shown != null -> {
            BackHandler(onBack = toList)
            val each = sent
            ResultPage(
                resultTitle, shown, signs(each != null && smallStep(each.task, each.action)), busy || sending, online,
                onBack = toList, onTask = reread, onRetry = ::again,
            )
        }
        // Without a connection an open action falls back to the task, which says that nothing can be changed now.
        step == TasksStep.ACTION && task != null && chosen != null && online && chosen in task.can -> {
            BackHandler(onBack = toTask)
            ActionPage(task, chosen, people, names, today, trouble, signs(smallStep(task, chosen)), busy, sending, onBack = toTask) { send(task, chosen, it) }
        }
        // The page stays without a connection too; what was typed and its request ID are in the draft.
        step == TasksStep.ADD -> {
            BackHandler(onBack = toList)
            val unanswered = draft.unanswered
            // A send still running after the place was left counts as sending: read here, so the page redraws when it ends.
            val adding = sending || draft.inFlight
            if (unanswered != null) {
                UnansweredPage(unanswered, draft.why ?: NO_ANSWER, me, names, online, trouble, signs(forMe(unanswered)), busy, adding, onBack = toList, onRetry = { add(unanswered, again = true) }, onDiscard = { if (!adding) { draft.done(); toList() } })
            } else {
                AddPage(me, people, names, today, online, draft, trouble, busy, adding, signs = { signs(forMe(it)) }, onBack = toList) { add(it) }
            }
        }
        (step == TasksStep.TASK || step == TasksStep.ACTION) && openName != null -> {
            BackHandler(onBack = toList)
            when (val page = detail) {
                null -> TasksPage {
                    TopBar(onBack = toList)
                    Status(StatusKind.WAIT, "Reading the task.")
                }
                is Opened.Failed -> TasksPage {
                    TopBar(onBack = toList)
                    Notice(StatusKind.NONE, page.sentence)
                    if (page.retry) MainButton("Try again", { detailVersion++ })
                    OutlineButton("Back to the list", toList)
                }
                is Opened.Task -> TaskPage(page.task, names + page.task.names, now, online, onBack = toList) { trouble = null; action = it; step = TasksStep.ACTION }
            }
        }
        else -> TasksPage {
            Text("Tasks", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val team = lists.team
            if (team != null) ViewSwitch(view) { view = it }
            if (!online) Notice(StatusKind.NONE, NO_CONNECTION)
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
            onReload?.let { OutlineButton("Read it again", it) }
        }
    }
}

/** A new task that could not be sent because no connection opened. */
private const val NOT_SENT = "No connection, so it was not sent. Try again when you have signal: it is the same request, so it is added once."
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
private fun ActionPage(task: TeamTask, action: TaskAction, people: List<String>, names: Map<String, String>, today: LocalDate, trouble: String?, signs: Boolean, busy: Boolean, sending: Boolean, onBack: () -> Unit, onSend: (TaskInput) -> Unit) {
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
        if (sending) Status(StatusKind.WAIT, TASK_SENDING)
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
        }, enabled = !busy && !sending)
        OutlineButton("Back to the task", onBack)
    }
}

@Composable
private fun AddPage(
    me: TaskPerson, people: List<String>, names: Map<String, String>, today: LocalDate, online: Boolean, draft: TaskDraft, trouble: String?, busy: Boolean, sending: Boolean,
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
        if (sending) Status(StatusKind.WAIT, TASK_SENDING)
        if (online) {
            MainButton(if (signs(form)) "Add with your fingerprint" else "Add", {
                onAdd(form.copy(title = Tasks.clean(form.title).orEmpty(), description = form.description?.let { Tasks.clean(it) }, dueDate = due, requestId = draft.requestId))
            }, enabled = !busy && !sending)
        } else {
            Notice(StatusKind.NONE, "No connection: you can add it when you have signal.")
        }
        OutlineButton("Do not add", onBack)
    }
}

/** A new task sent without an answer: shown as it was sent, locked, so Try again sends exactly it with its request ID. */
@Composable
private fun UnansweredPage(sent: NewTask, why: String, me: TaskPerson, names: Map<String, String>, online: Boolean, trouble: String?, signs: Boolean, busy: Boolean, sending: Boolean, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text("New task", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!sending) Notice(StatusKind.WARN, why)
    Panel {
        Fact("What is to be done", sent.title)
        Fact("Who does it", if (sent.responsible == me.user) "You" else Tasks.name(sent.responsible, names))
        Fact("Due date", sent.dueDate?.let { Format.date(it) } ?: "No due date")
    }
    if (trouble != null) Notice(StatusKind.WARN, trouble)
    if (sending) Status(StatusKind.WAIT, TASK_SENDING)
    if (online) MainButton(if (signs) "Try again with your fingerprint" else "Try again", onRetry, enabled = !busy && !sending) else Notice(StatusKind.NONE, "No connection: you can try again when you have signal.")
    Text("Discarding drops it from this phone only. The first try may already have added it: look in your list before you add it again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    OutlineButton("Discard", onDiscard, danger = true)
}

@Composable
private fun ResultPage(title: String, result: TaskResult, signs: Boolean, busy: Boolean, online: Boolean, onBack: () -> Unit, onTask: () -> Unit, onRetry: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    val changed = result is TaskResult.Refused && result.refusal.code == RefusalCode.CHANGED
    when (result) {
        is TaskResult.Saved -> Notice(StatusKind.OK, result.sentence)
        // "Changed" may follow a step taken again after a lost answer, so it never claims that nothing was saved.
        is TaskResult.Refused -> if (changed) Notice(StatusKind.WARN, result.refusal.sentence) else RefusalNotice(nothingDone(result.refusal.sentence))
        is TaskResult.Lost -> Notice(StatusKind.WARN, result.sentence)
        TaskResult.NoConnection -> Notice(StatusKind.NONE, "No connection, so it was not sent. Try again when you have signal: it is the same request, so it is done once.")
    }
    if (result is TaskResult.Lost || result == TaskResult.NoConnection) {
        if (busy) Status(StatusKind.WAIT, TASK_SENDING)
        if (online) MainButton(if (signs) "Try again with your fingerprint" else "Try again", onRetry, enabled = !busy)
    }
    if (changed) MainButton("Look at it again", onTask) else OutlineButton("Back to the task", onTask)
    OutlineButton("Back to the list", onBack)
}
