package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.NewTask
import com.example.erp.core.Opened
import com.example.erp.core.Recovery
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskBook
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import com.example.erp.core.Tasks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Tasks against the real server (`team_tasks.api`, #218 ead47fb; the rules, answers and path table in core `Tasks`):
 * [reader] for `mine`, `board`, `people` and `task` (GET), [writer] for `act` and `add`, each through the one [Saver]
 * with its trace and one request ID. Every function blocks: call it off the main thread. The screen's reads are kept for
 * reading offline (b34, core OfflineCopies); nothing else is kept beyond the screen that shows it.
 */
class ServerTasks(private val reader: Transport, writer: Transport, tracer: Tracer) {
    // A refusal by the rules comes as HTTP 200 `ok: false`: read as a refusal before anything counts as saved (R78).
    private val codes = RefusalCodes(Tasks.okFirst(writer))
    private val saver = Saver(tracer, codes)

    /** One reading call and its fields, the lists and objects in them as plain values. */
    private fun read(method: String, args: Map<String, String?> = emptyMap()): Pair<Reply, Map<String, Any?>> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        val fields = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields.orEmpty()
        return reply to fields.mapValues { (name, value) -> if (name in Tasks.NESTED) ServerAttendance.nested(value) else value }
    }

    /**
     * `mine`, then `board` for supervisors and above, then `people`: the book, or null with why it cannot be read
     * (R85, `Tasks.unread`).
     */
    fun book(): Pair<TaskBook?, String> {
        val replies = mutableListOf<Pair<Reply, Map<String, Any?>>>()
        fun take(method: String) = read(method).also { replies += it }.second
        val mine = take(Tasks.MINE)
        val leads = Tasks.level(mine)?.leads
        // ponytail: `board` has no limit or paging argument (#218 ead47fb); a board over HttpTransport's 1 MB answer cap is
        // unreadable (cleanup row). Use one when sir adds it.
        val book = if (leads == null) null else Tasks.book(mine, if (leads) take(Tasks.BOARD) else null, take(Tasks.PEOPLE))
        return book to if (book == null) Tasks.unread(replies) else ""
    }

    /**
     * `mine` alone: the person's own lists and the server's day, which is all that the bar's number and Cockpit's
     * "Tasks Today" count (B51: overdue, due today, to confirm). Never `board` or `people`: the book it answers has no
     * team list and nobody to give a task to, so it is for counting only. Null: `mine` could not be read.
     */
    fun own(): TaskBook? = Tasks.book(read(Tasks.MINE).second, null, mapOf("ok" to "true", "people" to emptyList<Any?>()))

    /** `task`: the task's own page with its history and the actions allowed now (R86). */
    fun open(name: String): Opened = read(Tasks.TASK, mapOf("name" to name)).let { (reply, fields) -> Tasks.opened(reply, fields) }

    /**
     * `act`: one request ID per request (the same task, version, action and input), kept while the answer is missing,
     * so Try again is the same request and the server does it once (R80, R81).
     */
    fun act(name: String, revision: Int, action: TaskAction, input: TaskInput, names: Map<String, String>): TaskResult {
        val key = Tasks.actKey(name, revision, action, input)
        val id = TaskIds.of(key)
        val result = saver.save(id, action.label, Tasks.ACT, Tasks.actArgs(name, revision, action, input, id))
        val nested = ServerAttendance.nested(result.fields["task"])
        return Tasks.written(result, codes.take(id), nested) { Tasks.saved(action, it, names + it?.names.orEmpty()) }.also { if (!keeps(it)) TaskIds.forget(key) }
    }

    /** `add`: the task's own request ID, the same for every try of it (the draft keeps it). */
    fun add(task: NewTask, names: Map<String, String>): TaskResult {
        val result = saver.save(task.requestId, "Add a task", Tasks.ADD, Tasks.addArgs(task))
        return Tasks.written(result, codes.take(task.requestId), null) { Tasks.added(task, names) }
    }

    private fun keeps(result: TaskResult) = result is TaskResult.Lost || result == TaskResult.NoConnection
}

/**
 * The request ID of each task action not yet answered for good, in memory only: a retry after a lost answer, or after
 * "still being carried out", is the same request, so the server does it once. Wiped at sign-out.
 */
internal object TaskIds {
    private val ids = HashMap<String, String>()

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    @Synchronized
    fun clear() = ids.clear()
}

/** The real build's unsent new task, kept while the person is in another place; wiped at sign-out. */
internal val ServerTaskDraft = TaskDraft()

/** Sign-out, and a different person signing in: every unsent task request and its ID go. */
internal fun forgetServerTasks() {
    TaskIds.clear()
    ServerTaskDraft.done()
}

/**
 * Tasks in a real build: the lists from the server, a task's page, its actions and new tasks, each signed with the
 * fingerprint where the handbook says. Dates follow the phone's clock moved to the server's day (`today` of `mine`),
 * so "overdue" turns at midnight and a phone set to the wrong day does not change it.
 *
 * @param user the signed-in person's user (never shown).
 * @param onCount the number on the bar (B51), from the lists the server sent.
 */
@Composable
fun ServerTasksScreen(server: ServerTasks, user: String, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings, onCount: (Int) -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf(false) }
    // The last book read stays on screen while it is read again; [online] says whether the last reading worked.
    var book by remember { mutableStateOf<TaskBook?>(null) }
    var online by remember { mutableStateOf(false) }
    var why by remember { mutableStateOf("") }
    var days by remember { mutableStateOf(0L) }
    var tick by remember { mutableIntStateOf(0) }
    // b34: the book (or a task's page) came from the copy kept on the phone: its time; read-only, the actions need a connection.
    var asOf by remember { mutableStateOf<Long?>(null) }
    var reading by remember { mutableStateOf(false) }
    LaunchedEffect(version) {
        reading = true
        val kept = OfflineReads.read({ it.first != null }) { server.book() }
        reading = false
        val (read, failed) = kept.value
        why = failed
        if (read != null) {
            book = read
            // The server's day only from a live read: a copy's day is the day it was kept (b34, second review of ff253f9a).
            if (kept.asOf == null) days = ChronoUnit.DAYS.between(LocalDate.now(), read.today)
            asOf = kept.asOf
        }
        online = read != null && kept.asOf == null
        loaded = true
    }
    // The clock moves on while the place is open: "due today" turns into "late" at midnight without a new reading.
    LaunchedEffect(Unit) {
        while (true) {
            delay(60_000)
            tick++
        }
    }
    // ponytail: the server's day is taken at each reading; a phone and server on two sides of midnight at that moment
    // are one day apart until the next reading. Read the server's time (`bootstrap.server_now`) if that ever matters.
    val now = remember(tick, days) { LocalDateTime.now().plusDays(days) }
    val shown = book
    // The bar's number never from a kept copy (the frame's rule: never an older number).
    LaunchedEffect(shown, now.toLocalDate(), settings.tasksCount) { if (shown != null && asOf == null) onCount(Tasks.count(shown.lists, now.toLocalDate(), settings.tasksCount)) }
    val scope = rememberCoroutineScope()
    when {
        !loaded -> Column(Modifier.fillMaxSize().padding(Look.Gap)) { Status(StatusKind.WAIT, "Reading your tasks from the server.") }
        // The design's sizes, as the screen itself has them.
        shown == null -> CockpitType {
            Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Tasks", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                // b42: read again by itself (a reading only), with the quiet "Try again" once the tries slowed down.
                AutoRecover(true) { loaded = false; version++ }
                Notice(StatusKind.NONE, "$why ${Recovery.BY_ITSELF}")
                QuietRetry { loaded = false; version++ }

            }
        }
        else -> {
            val names = shown.names
            val actions = TasksActions(
                sign = sign,
                act = { name, revision, action, input, done ->
                    scope.launch {
                        val answer = withContext(Dispatchers.IO) { server.act(name, revision, action, input, names) }
                        done(answer)
                        // Saved or refused: the lists and the task's version may have changed.
                        if (answer is TaskResult.Saved || answer is TaskResult.Refused) version++
                    }
                },
                add = { task, done ->
                    scope.launch {
                        val answer = withContext(Dispatchers.IO) {
                            // Set until the call itself ends, also when the place was left and its answer will never be read.
                            ServerTaskDraft.inFlight = true
                            try { server.add(task, names) } finally { ServerTaskDraft.inFlight = false }
                        }
                        done(answer)
                        if (answer is TaskResult.Saved) version++
                    }
                },
                open = { name, done ->
                    scope.launch {
                        val kept = OfflineReads.read({ it is Opened.Task }) { server.open(name) }
                        // A task's page from the kept copy, when the screen takes it (never an older answer that came
                        // late): the screen is read-only from here, with the copy's time.
                        if (done(kept.value)) kept.asOf?.let { at -> online = false; asOf = minOf(asOf ?: at, at) }
                    }
                },
            )
            // b42: the lists on screen are from an earlier reading (the last one failed): read again by itself.
            AutoRecover(!online && !reading) { version++ }
            KeptCopy(asOf, { version++ }, fill = true) {
                TasksScreen(
                    TaskPerson(user, shown.level, shown.projects, shown.departments), shown.lists, names, shown.people, now, online, actions,
                    ServerTaskDraft, settings, onReload = { version++ },
                )
            }
        }
    }
}
