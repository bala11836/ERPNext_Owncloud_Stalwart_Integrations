package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import com.example.erp.core.Ended
import com.example.erp.core.HrRead
import com.example.erp.core.OtherSession
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Sessions
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The kill switch against the server (P183; rules in core `Sessions`): [reader] for `my_sessions` (GET), [writer] for
 * `end_other_sessions` and the admin's `tablet_allow` through the one [Saver] with its trace and request ID. Blocks:
 * off the main thread. Nothing is kept.
 */
class ServerSessions(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    fun sessions(): Part<List<OtherSession>> {
        val reply = reader.call(Sessions.LIST, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val list = Sessions.sessions(mapOf("sessions" to ServerAttendance.nested((reply as Reply.Answer).fields["sessions"]))) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(list)
    }

    /** KS3 to KS5: ends every other session under the request ID [id]; the answer read, and the refusal's code. */
    fun end(id: String): Said {
        val result = saver.save(id, "End other sessions", Sessions.END, Sessions.endArgs(id))
        val done: Ended? = result.fields.takeIf { it.isNotEmpty() }?.let { f -> Sessions.ended(f.mapValues { (key, value) -> if (key in NESTED) ServerAttendance.nested(value) else value }) }
        return Sessions.said(result, codes.take(id), done)
    }

    /** KS6, KS7: the admin allows a tablet again, under the request ID [id]. */
    fun allowTablet(id: String, args: Map<String, String?>): Said {
        val result: SaveResult = saver.save(id, "Allow a tablet again", Sessions.TABLET_ALLOW, args)
        return Sessions.tabletSaid(result, codes.take(id))
    }

    private companion object {
        val NESTED = setOf("ended", "not_ended")
    }
}

private const val END_KEY = "sessions\nend"

/**
 * More, "Sign out other devices": the person's other sign-ins by device in plain words, one button that ends them all
 * (signed with the fingerprint, once per request ID; Try again sends the same request), and for the admin "Allow a
 * tablet again" (user ID, a reason of 5 to 1,000 characters, signed). The phone stays signed in. Every answer is a
 * fixed sentence; nothing the server wrote is shown.
 */
@Composable
fun SessionsScreen(server: ServerSessions, sign: (String, (Boolean, String?) -> Unit) -> Unit, admin: Boolean, onLeave: () -> Unit, now: () -> LocalDateTime = LocalDateTime::now, zone: ZoneId = ZoneId.systemDefault()) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<List<OtherSession>>?>(null) }
    LaunchedEffect(version) {
        read = null
        read = withContext(Dispatchers.IO) { server.sessions() }
    }
    // A fingerprint question is open, or a request is on its way: a second tap does nothing and Back waits.
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    val gap = remember { RetryGap() }
    var answer by remember { mutableStateOf<Said?>(null) }
    var tabletAnswer by remember { mutableStateOf<Said?>(null) }
    var user by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var trouble by remember { mutableStateOf<String?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false) } }
    fun busy() = asking || sending
    val back = { if (!busy()) onLeave() }
    BackHandler(onBack = back)

    /** One signed request: the fingerprint, then [send] under the request ID of [key]; the ID is kept while the answer may still come. */
    fun signed(question: String, key: String, send: (String) -> Said, tell: (Said) -> Unit) {
        if (busy() || gap.tooSoon()) return
        asking = true
        sign(question) { ok, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!ok) {
                trouble = why ?: "Not signed. Nothing was sent."
                return@sign
            }
            trouble = null
            sending = true
            gap.mark()
            val id = InboxIds.of(key)
            scope.launch {
                try {
                    val said = withContext(Dispatchers.IO) { send(id) }
                    if (!said.keepId) InboxIds.forget(key)
                    if (said.keepId) gap.mark()
                    tell(said)
                    // Something was ended: the list is read again.
                    if (said.done) version++
                } finally {
                    sending = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text("Sign out other devices", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text("Every other sign-in of your account: computers signed in by this phone's QR code, tablets and Apple sign-ins. This phone stays signed in.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            when (val got = read) {
                null -> Status(StatusKind.WAIT, "Reading your other sign-ins.")
                is Part.Missing -> ActionMessage(if (got.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, got.why.sentence, "Try again", onAct = { version++ })
                is Part.Shown -> {
                    if (got.value.isEmpty()) Notice(StatusKind.OK, Sessions.NONE_OPEN)
                    for (row in got.value) RowCard(R.drawable.ic_computer, row.device.words, Sessions.line(row, now(), zone))
                }
            }
            trouble?.let { Notice(StatusKind.WARN, it) }
            answer?.let { if (it.done) Notice(StatusKind.OK, it.sentence) else RefusalNotice(it.sentence) }
            when {
                sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
                answer?.keepId == true -> MainButton("Try again", { signed(Sessions.END_QUESTION, END_KEY, server::end) { answer = it } })
                read is Part.Shown -> OutlineButton("End other sessions with your fingerprint", { answer = null; signed(Sessions.END_QUESTION, END_KEY, server::end) { answer = it } }, danger = true)
            }
            if (admin) {
                SectionHeader("Allow a tablet again")
                Text("For the admin: a tablet whose key the kill switch blocked. Give the person's user ID and the reason.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                val problem = Sessions.tabletProblem(user, reason)
                tabletAnswer?.let { if (it.done) Notice(StatusKind.OK, it.sentence) else RefusalNotice(it.sentence) }
                when {
                    sending -> Unit
                    tabletAnswer?.keepId == true -> MainButton("Try again", {
                        val args = Sessions.tabletArgs(user, reason, "") ?: return@MainButton
                        signed(Sessions.tabletQuestion(user, reason), Sessions.tabletKey(user, reason), { id -> server.allowTablet(id, args + ("request_id" to id)) }) { tabletAnswer = it }
                    })
                    else -> {
                        OutlinedTextField(user, { user = it.take(200) }, Modifier.fillMaxWidth(), label = { Text("User ID of the person") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
                        ReasonField(reason, { reason = Presence.limit(it) }, "Reason (5 to 1,000 characters)")
                        if (problem != null && (user.isNotEmpty() || reason.isNotEmpty())) Status(StatusKind.WARN, problem)
                        OutlineButton("Allow the tablet with your fingerprint", {
                            val args = Sessions.tabletArgs(user, reason, "")
                            if (args == null) trouble = problem
                            else {
                                tabletAnswer = null
                                signed(Sessions.tabletQuestion(user, reason), Sessions.tabletKey(user, reason), { id -> server.allowTablet(id, args + ("request_id" to id)) }) { tabletAnswer = it }
                            }
                        })
                    }
                }
            }
        }
    }
}
