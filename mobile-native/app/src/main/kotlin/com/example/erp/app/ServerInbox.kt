package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.unit.dp
import com.example.erp.core.Approvals
import com.example.erp.core.Attendance
import com.example.erp.core.EntryPage
import com.example.erp.core.EntryState
import com.example.erp.core.Format
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Verdict
import com.example.erp.core.WaitingItem
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Inbox against the real server (Release 1, MD 1 Dec 2026; rules and path table in core `Approvals`): [reader] for
 * what waits and for one entry (GET), [writer] for a decision, through the one [Saver] with its trace. Every function
 * blocks: call it off the main thread. Nothing it reads is kept beyond the screen that shows it.
 */
class ServerInbox(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    private fun read(method: String, args: Map<String, String?> = emptyMap()): Map<String, String?>? {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        return if (reply is Reply.Answer && reply.status in 200..299) reply.fields else null
    }

    /** What waits for the person; null when it could not be read (no connection, refused, damaged). */
    fun waiting(): List<WaitingItem>? = read(Approvals.WAITING)?.let { Approvals.waiting(mapOf("items" to ServerAttendance.nested(it["items"]))) }

    fun entry(name: String): EntryPage? = read(Approvals.ENTRY, mapOf("name" to name))?.let(Attendance::entryPage)

    /** One decision, and the refusal's `code` when the server gave one. */
    fun decide(id: String, verdict: Verdict, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, "${verdict.word} attendance", verdict.method, args) to codes.take(id)
}

/**
 * The request ID of each decision not yet answered for good, in memory only: a retry after a lost answer, or after
 * "still being carried out", is the same request, so the server does it once. Wiped at sign-out.
 */
internal object InboxIds {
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

@Composable
private fun InboxPage(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/**
 * Inbox in a real build: the list from the server, one item's detail, and its decision signed with the fingerprint.
 * An alert's [jump] (the mark it carried) opens that item's detail once the list is read.
 */
@Composable
fun ServerInboxScreen(
    server: ServerInbox, sign: (String, (Boolean, String?) -> Unit) -> Unit, jump: InboxJump? = null, onJumped: () -> Unit = {},
    onOpenWeb: (() -> Unit)? = null, now: () -> LocalDateTime = LocalDateTime::now,
) {
    var version by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf(false) }
    var list by remember { mutableStateOf<List<WaitingItem>?>(null) }
    var open by remember { mutableStateOf<WaitingItem?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(version) {
        list = withContext(Dispatchers.IO) { server.waiting() }
        loaded = true
    }
    // An alert's shortcut: once the list is read, the row with its mark opens; a mark no longer listed is said.
    LaunchedEffect(jump, loaded, list) {
        val asked = jump ?: return@LaunchedEffect
        val items = list ?: return@LaunchedEffect // not read yet, or no connection: it opens after "Try again"
        val found = Approvals.find(items, asked.id)
        open = found
        note = if (found == null) "That ${asked.about?.noun?.lowercase() ?: "one"} is already decided, or no longer waits for you." else null
        onJumped()
    }
    val item = open
    if (item != null) {
        BackHandler { open = null }
        ItemView(server, item, sign, onOpenWeb, now(), onBack = { open = null }, onDecided = { version++ })
        return
    }
    InboxPage {
        Text("Inbox", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text("Waiting for me", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        note?.let { Notice(StatusKind.INFO, it) }
        val items = list
        when {
            !loaded -> Status(StatusKind.WAIT, "Reading what waits for you.")
            items == null -> {
                Notice(StatusKind.NONE, "No connection, or the server did not answer. Nothing could be read.")
                MainButton("Try again", { loaded = false; version++ })
            }
            items.isEmpty() -> Notice(StatusKind.OK, "Nothing is waiting for you.")
            else -> for (row in items) RowCard(R.drawable.ic_inbox, Approvals.heading(row), Approvals.rowLine(row, now()), onClick = { note = null; open = row })
        }
        if (loaded && items != null) OutlineButton("Read it again", { version++ })
    }
}

@Composable
private fun ItemView(
    server: ServerInbox, item: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, onOpenWeb: (() -> Unit)?, now: LocalDateTime,
    onBack: () -> Unit, onDecided: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var pageVersion by remember(item.mark) { mutableIntStateOf(0) }
    var page by remember(item.mark) { mutableStateOf<EntryPage?>(null) }
    var pageLoaded by remember(item.mark) { mutableStateOf(false) }
    // A fingerprint question is open or the answer is on its way: a second tap sends nothing.
    var busy by remember(item.mark) { mutableStateOf(false) }
    var trouble by remember(item.mark) { mutableStateOf<String?>(null) }
    var flagging by remember(item.mark) { mutableStateOf(false) }
    // In memory only, like everything a person types.
    var remark by remember(item.mark) { mutableStateOf("") }
    var said by remember(item.mark) { mutableStateOf<Pair<Verdict, Said>?>(null) }
    if (Approvals.opensHere(item)) LaunchedEffect(item.mark, pageVersion) {
        pageLoaded = false
        page = withContext(Dispatchers.IO) { server.entry(item.name) }
        pageLoaded = true
    }
    // "I have looked" belongs to one version of one entry.
    var seen by remember(item.mark, page?.revision) { mutableStateOf(false) }

    fun decide(verdict: Verdict) {
        val entry = page ?: return
        if (busy) return
        Approvals.remarkProblem(verdict, remark)?.let { trouble = it; return }
        trouble = null
        busy = true
        sign(Approvals.question(verdict, entry)) { signed, why ->
            if (!signed) {
                busy = false
                trouble = why
                return@sign
            }
            val key = Approvals.idKey(verdict, entry, remark)
            val id = InboxIds.of(key)
            val args = Approvals.args(verdict, entry, remark, id)
            scope.launch {
                val (result, code) = withContext(Dispatchers.IO) { server.decide(id, verdict, args) }
                val answer = Approvals.said(verdict, result, code)
                if (!answer.keepId) InboxIds.forget(key)
                busy = false
                said = verdict to answer
                if (answer.done) onDecided()
            }
        }
    }

    InboxPage {
        TopBar(onBack = onBack)
        Text(Approvals.heading(item), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text(Approvals.rowLine(item, now), style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        val answer = said
        val entry = page
        when {
            answer != null -> {
                val (verdict, words) = answer
                if (words.done) Notice(StatusKind.OK, words.sentence) else RefusalNotice(words.sentence)
                if (words.keepId) MainButton("Try again", { said = null; decide(verdict) })
                if (words.lookAgain) MainButton("Look at it again", { said = null; seen = false; pageVersion++ })
                OutlineButton("Back to the list", onBack)
            }
            !Approvals.opensHere(item) -> {
                Panel { Text("Reference: ${item.name}", style = MaterialTheme.typography.bodyLarge) }
                Notice(StatusKind.INFO, Approvals.notHere(item, null)!!)
                onOpenWeb?.let { OutlineButton("Open it on the web", it) }
            }
            !pageLoaded -> Status(StatusKind.WAIT, "Reading the entry.")
            entry == null -> {
                Notice(StatusKind.NONE, "This could not be read: no connection, or it no longer waits for you.")
                MainButton("Try again", { pageVersion++ })
            }
            else -> {
                Text(entry.employeeName, style = MaterialTheme.typography.titleLarge, color = Look.Ink)
                Text("${Format.date(entry.attendanceDate)}, ${entry.site}" + entry.shift?.let { ", $it" }.orEmpty(), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                val state = EntryState.of(entry.state)
                Status(attendanceKind(state.tone), state.word)
                Panel { for (line in Approvals.lines(entry)) Text(line, style = MaterialTheme.typography.bodyLarge) }
                for (caution in Approvals.cautions(entry)) Status(StatusKind.WARN, caution)
                val choices = Approvals.choices(item, entry)
                val why = Approvals.notHere(item, entry)
                when {
                    why != null -> {
                        Notice(StatusKind.INFO, why)
                        onOpenWeb?.let { OutlineButton("Open it on the web", it) }
                    }
                    flagging -> {
                        Text("What is wrong? The project manager reads this.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                        ReasonField(remark, { remark = it.take(Attendance.MAX_REMARKS + 1) }, "Your remark (needed)")
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        MainButton("Flag with your fingerprint", { decide(Verdict.FLAG) })
                        OutlineButton("Do not flag", { flagging = false; trouble = null })
                    }
                    else -> {
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        // The first decision of each pair moves the entry on: offered only after the person says they looked.
                        SwitchRow("I have looked at everything above", "Needed before you can ${choices.first().word.lowercase()}.", seen, { seen = it })
                        for (verdict in choices) when (verdict) {
                            Verdict.APPROVE, Verdict.VERIFY -> if (seen) MainButton("${verdict.word} with your fingerprint", { decide(verdict) })
                            Verdict.REJECT -> OutlineButton("Reject with your fingerprint", { decide(verdict) }, danger = true)
                            Verdict.FLAG -> OutlineButton("Flag", { trouble = null; flagging = true }, danger = true)
                        }
                    }
                }
            }
        }
    }
}
