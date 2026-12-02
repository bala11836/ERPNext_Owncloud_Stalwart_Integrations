package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import com.example.erp.core.Format
import com.example.erp.core.Inbox
import com.example.erp.core.OtherApprovals
import com.example.erp.core.OtherItem
import com.example.erp.core.OtherOpen
import com.example.erp.core.Reply
import com.example.erp.core.RequestProgress
import com.example.erp.core.RequestStatus
import com.example.erp.core.Requests
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import java.time.LocalDateTime
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What `approvals` gave, by each item's mark; [complete] false when more pages wait than the app reads. */
class OtherList(val byMark: Map<String, OtherItem>, val complete: Boolean) {
    companion object {
        /** Not read yet (or nothing to read): the rows show what `waiting` says, and no note. */
        val PENDING = OtherList(emptyMap(), complete = true)
    }
}

/** One decision's answer: the Saver's result, and a refusal's `code` and `now` (API.md `approval_decide`). */
class OtherAnswer(val result: SaveResult, val code: String?, val now: Map<*, *>?)

/**
 * The other approvals (P118; rules and path table in core `OtherApprovals`) against the real server: [reader] (GET)
 * for the list, one item and `request_status`; [writer] for `approval_decide`, through the one [Saver] with its trace.
 * Every function blocks: call it off the main thread. Nothing it reads is kept beyond the screen that shows it.
 */
class ServerApprovals(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val refusals = HashMap<String, Map<String, String?>>()

    @Synchronized
    private fun keep(id: String, fields: Map<String, String?>?) {
        if (fields == null) refusals.remove(id) else refusals[id] = fields
    }

    @Synchronized
    private fun take(id: String): Map<String, String?>? = refusals.remove(id)

    // A refusal's `code` and `now` stand beside its sentence (HttpTransport hands them on); kept by the request ID.
    private val saver = Saver(tracer) { method, args, id ->
        writer.call(method, args, id).also { keep(id, (it as? Reply.Answer)?.takeIf { a -> a.status >= 400 }?.fields) }
    }

    private fun get(method: String, args: Map<String, String?>) = reader.call(method, args, UUID.randomUUID().toString())

    /** P1, P2: every page of `approvals` (at most [OtherApprovals.MOST_PAGES]); null when any page cannot be read. */
    fun list(): OtherList? {
        val found = LinkedHashMap<String, OtherItem>()
        var next: String? = null
        repeat(OtherApprovals.MOST_PAGES) {
            val reply = get(OtherApprovals.LIST, OtherApprovals.listArgs(next))
            if (reply !is Reply.Answer || reply.status !in 200..299) return null
            val f = reply.fields
            val page = OtherApprovals.page(mapOf("items" to ServerAttendance.nested(f["items"]), "more" to f["more"], "next" to f["next"])) ?: return null
            for (item in page.items) item.mark?.let { found[it] = item }
            if (!page.more) return OtherList(found, complete = true)
            next = page.next
        }
        return OtherList(found, complete = false)
    }

    /** P21: one item, read live. */
    fun open(doctype: String, name: String): OtherOpen {
        val reply = get(OtherApprovals.ONE, mapOf("doctype" to doctype, "name" to name))
        if (reply !is Reply.Answer) return OtherOpen.Unreadable(OtherApprovals.UNREADABLE)
        if (reply.status !in 200..299) return OtherApprovals.refusal(reply.status, reply.fields["code"])
        val map = reply.fields.mapValues { (key, value) -> if (key in NESTED) ServerAttendance.nested(value) else value }
        return OtherApprovals.item(map)?.let { OtherOpen.Shown(it) } ?: OtherOpen.Unreadable(OtherApprovals.UNREADABLE)
    }

    /** P11 to P18: one decision with the request ID [id]. */
    fun decide(id: String, item: OtherItem, action: String): OtherAnswer {
        val result = saver.save(id, "Decide ${item.about?.noun?.lowercase() ?: "approval"}", OtherApprovals.DECIDE, OtherApprovals.args(item, action, id))
        val refused = take(id)
        return OtherAnswer(result, refused?.get("code"), ServerAttendance.nested(refused?.get("now")) as? Map<*, *>)
    }

    /** P19, P20: `request_status` of [id], and the first answer of the decision sent with it when the server has one. */
    fun status(id: String): Pair<RequestStatus?, Map<*, *>?> {
        val reply = get(Requests.STATUS, Requests.statusArgs(id))
        val status = Requests.status(reply)
        return status to OtherApprovals.firstAnswer(status, ServerAttendance.nested((reply as? Reply.Answer)?.fields?.get("found")))
    }

    fun firstAnswer(id: String): Map<*, *>? = status(id).second

    private companion object {
        /** `approval`'s fields that are a list or an object; every other field is read as the text it came as. */
        val NESTED = setOf("actions", "sent_by", "others")
    }
}

/** A waiting row's second line from `approvals` (title, who, how long, the amount); null when it has none there. */
internal fun OtherList?.line(row: WaitingItem, now: LocalDateTime): String? =
    this?.byMark?.get(row.mark)?.let { Inbox.short(it.title) + " · " + OtherApprovals.rowLine(it, now) }

/** Under the list: the other approvals' details could not all be read; each still opens and is read live. */
@Composable
internal fun OtherListNote(rows: List<WaitingItem>, other: OtherList?) {
    if (rows.none(OtherApprovals::opensHere)) return
    when {
        other == null -> Notice(StatusKind.NONE, "The details of payments and other approvals could not be read. Each one still opens.")
        !other.complete -> Notice(StatusKind.INFO, "More approvals wait than the list shows in detail. Each one still opens.")
    }
}

/**
 * One of the other approvals (P118), opened from Inbox: read live, the server's actions as buttons after "I have
 * looked at everything above", each signed with the fingerprint, and every answer in plain words. No "Decide later" (MD, 28 Nov): Back goes back and sends nothing.
 */
@Composable
internal fun ApprovalPage(
    server: ServerApprovals, row: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, onOpenItem: ((WaitingItem) -> Unit)?, now: LocalDateTime,
    sending: Boolean, onSending: (Boolean) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var readCount by remember(row.mark) { mutableIntStateOf(0) }
    var open by remember(row.mark) { mutableStateOf<OtherOpen?>(null) }
    var asking by remember(row.mark) { mutableStateOf(false) }
    val busy = asking || sending
    var trouble by remember(row.mark) { mutableStateOf<String?>(null) }
    var said by remember(row.mark) { mutableStateOf<Pair<String, Said>?>(null) }
    // P18: an earlier decision of this version whose answer was lost, and was not found done.
    var resumed by remember(row.mark) { mutableStateOf<String?>(null) }
    // A fingerprint answer that comes after the page went sends nothing.
    val shown = remember(row.mark) { AtomicBoolean(true) }
    DisposableEffect(row.mark) { onDispose { shown.set(false) } }
    val back = { if (!busy) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(row.mark, readCount) {
        open = null
        val got = withContext(Dispatchers.IO) { server.open(row.doctype, row.name) }
        // P18: a decision on this version whose answer was lost (its request ID is still kept): what became of it is
        // asked first, with that same ID, before any button is offered again.
        val doc = (got as? OtherOpen.Shown)?.item
        val earlier = doc?.actions?.firstOrNull { InboxIds.has(OtherApprovals.idKey(doc, it)) }
        if (doc != null && earlier != null) {
            val key = OtherApprovals.idKey(doc, earlier)
            val (status, first) = withContext(Dispatchers.IO) { server.status(InboxIds.of(key)) }
            val accepted = first?.let { OtherApprovals.accepted(earlier, it) }
            when {
                accepted != null -> {
                    InboxIds.forget(key)
                    said = earlier to accepted
                    onDecided()
                }
                status?.state == RequestProgress.IN_PROGRESS -> said = earlier to Said(Requests.sentence("in_progress")!!, false, keepId = true)
                else -> resumed = OtherApprovals.resumed(earlier)
            }
        }
        open = got
    }
    val item = (open as? OtherOpen.Shown)?.item
    // "I have looked" belongs to one version of one document.
    var seen by remember(row.mark, item?.version) { mutableStateOf(false) }

    /** [again]: Try again after an answer that may have been done: `request_status` first, then the same request. */
    fun decide(action: String, again: Boolean) {
        val doc = item ?: return
        if (busy || (!again && (OtherApprovals.notHere(doc) != null || action !in doc.actions))) return
        trouble = null
        asking = true
        sign(OtherApprovals.question(action, doc)) { signed, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            val key = OtherApprovals.idKey(doc, action)
            val id = InboxIds.of(key)
            onSending(true)
            scope.launch {
                try {
                    val answer = withContext(Dispatchers.IO) {
                        // A done first answer stands; anything else is the same call again with the same ID (the
                        // server carries it out once, or answers its first answer).
                        (if (again) server.firstAnswer(id)?.let { OtherApprovals.accepted(action, it) } else null)
                            ?: server.decide(id, doc, action).let { OtherApprovals.said(action, it.result, it.code, it.now, now) }
                    }
                    if (!answer.keepId) InboxIds.forget(key)
                    said = action to answer
                    // P15: read again and asked again.
                    if (answer.lookAgain) readCount++
                    if (answer.done || answer.reread) onDecided()
                } finally {
                    onSending(false)
                }
            }
        }
    }

    val web: @Composable () -> Unit = { onOpenItem?.let { OutlineButton("Open it on the web", { it(row) }) } }
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text(Approvals.heading(row), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val answer = said
            if (answer != null && !answer.second.lookAgain) {
                val (action, words) = answer
                if (words.done) Notice(StatusKind.OK, words.sentence) else RefusalNotice(words.sentence)
                if (words.keepId) MainButton("Try again", { said = null; decide(action, again = true) })
                if (words.web) web()
                OutlineButton("Back to the list", back)
                return@Column
            }
            when (val got = open) {
                null -> Status(StatusKind.WAIT, "Reading it.")
                is OtherOpen.Unreadable -> {
                    Notice(StatusKind.NONE, got.sentence)
                    MainButton("Try again", { readCount++ })
                    web()
                }
                is OtherOpen.Refused -> {
                    Notice(StatusKind.INFO, got.sentence)
                    if (got.web) web()
                    OutlineButton("Back to the list", back)
                }
                is OtherOpen.Shown -> Shown(got.item, now, answer?.second?.sentence ?: resumed, sending, trouble, seen, { seen = it }, { decide(it, again = false) }, web, back)
            }
        }
    }
}

@Composable
private fun Shown(
    item: OtherItem, now: LocalDateTime, changed: String?, sending: Boolean, trouble: String?, seen: Boolean, onSeen: (Boolean) -> Unit,
    onAction: (String) -> Unit, web: @Composable () -> Unit, back: () -> Unit,
) {
    changed?.let { Notice(StatusKind.WARN, it) }
    // The sender wrote the title: one short line, no hidden characters, so it cannot pose as the amount below it.
    Text(Inbox.short(item.title), style = MaterialTheme.typography.titleLarge, color = Look.Ink)
    if (OtherApprovals.amountHidden(item)) Status(StatusKind.INFO, "Amount hidden from you")
    else OtherApprovals.amount(item)?.let { Text(it, style = MaterialTheme.typography.headlineMedium, color = Look.Ink) }
    Panel {
        item.sentBy?.shown?.let { Text("From $it", style = MaterialTheme.typography.bodyLarge) }
        item.since?.let { Text("Waiting for you since ${Format.inSentence(it, now)}", style = MaterialTheme.typography.bodyLarge) }
        item.state?.let { Text("Now: ${Inbox.short(it)}", style = MaterialTheme.typography.bodyLarge) }
        Text("Reference: ${Inbox.short(item.name)}", style = MaterialTheme.typography.bodyLarge)
        OtherApprovals.othersLine(item)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    }
    val why = OtherApprovals.notHere(item)
    when {
        sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
        why != null -> {
            Notice(StatusKind.INFO, why)
            web()
        }
        else -> {
            trouble?.let { Notice(StatusKind.WARN, it) }
            Text("The whole document, with its lines, is on the web.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            web()
            SwitchRow("I have looked at everything above", "Needed before you can decide.", seen, onSeen)
            if (seen) for (action in item.actions) {
                OutlineButton("${Inbox.short(action)} with your fingerprint", { onAction(action) }, danger = action.trim().startsWith("Reject", ignoreCase = true))
            }
        }
    }
}
