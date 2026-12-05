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
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.Incident
import com.example.erp.core.IncidentDecision
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The incidents as read, with who is reading ([me], `bootstrap.user`: never decides their own). */
class Incidents(val me: String?, val list: List<Incident>)

/**
 * Presence incidents against the server (P172/P173; rules in core `Presence`): [reader] for the list (GET), [writer]
 * for a decision through the one [Saver] with its trace and request ID. Blocks: off the main thread. Nothing is kept.
 */
class ServerPresence(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    fun incidents(): Part<Incidents> {
        val boot = reader.call(ServerAttendance.BOOTSTRAP, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(boot)?.let { return Part.Missing(it) }
        val me = (boot as Reply.Answer).fields["user"]?.trim()?.takeIf { it.isNotEmpty() } ?: return Part.Missing(Why.UNREADABLE)
        val reply = reader.call(Presence.LIST, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val list = Presence.incidents(ServerAttendance.nested((reply as Reply.Answer).fields["value"])) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(Incidents(me, list))
    }

    /** One decision under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun decide(id: String, decision: IncidentDecision, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, "${decision.server} presence incident", Presence.DECIDE, args) to codes.take(id)
}

/** The request ID of each decision not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object PresenceIds {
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

private fun toneKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

@Composable
private fun Page(onBack: () -> Unit, title: String, content: @Composable ColumnScope.() -> Unit) {
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

private fun line(incident: Incident) = listOfNotNull(Presence.whyWords(incident.why), incident.day?.let(Format::date), incident.site).joinToString(", ") + "."

/**
 * Away-day incidents under More, for HR and the admin: the list, one incident with its decisions (never for the person
 * it concerns), each with a reason and signed with the fingerprint; the answer by its code in plain words.
 */
@Composable
fun PresenceScreen(server: ServerPresence, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<Incidents>?>(null) }
    var open by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(version) { read = withContext(Dispatchers.IO) { server.incidents() } }
    val again: () -> Unit = { read = null; version++ }
    val shown = (read as? Part.Shown)?.value
    val incident = shown?.list?.firstOrNull { it.name == open }
    if (incident != null) {
        IncidentPage(server, incident, shown.me, sign, onBack = { open = null }, onDecided = { open = null; again() })
        return
    }
    Page(onLeave, "Away-day incidents") {
        when (val now = read) {
            null -> Status(StatusKind.WAIT, "Reading the incidents from the server.")
            is Part.Missing -> ActionMessage(if (now.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, now.why.sentence, "Try again", onAct = again)
            is Part.Shown -> {
                Text("People absent or on leave today who used the app. Decide each one on this phone, with a reason.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (now.value.list.isEmpty()) Notice(StatusKind.OK, "No incidents.")
                for (row in now.value.list) {
                    RowCard(R.drawable.ic_shield, row.employee ?: row.user, line(row), pill = toneKind(row.state.tone) to row.state.word, onClick = { open = row.name })
                }
            }
        }
    }
}

@Composable
private fun IncidentPage(server: ServerPresence, incident: Incident, me: String?, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit) =
    Page(onBack, incident.employee ?: incident.user) {
        val scope = rememberCoroutineScope()
        var reason by remember(incident.name) { mutableStateOf("") }
        var answer by remember(incident.name) { mutableStateOf<Pair<StatusKind, String>?>(null) }
        var done by remember(incident.name) { mutableStateOf(false) }
        var busy by remember(incident.name) { mutableStateOf(false) }
        Text(line(incident), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Status(toneKind(incident.state.tone), incident.state.word)
        incident.reason?.let { Text("Reason given: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        val decisions = Presence.decisions(incident, me)
        answer?.let { (kind, words) -> Notice(kind, words) }
        when {
            done -> MainButton("Back to the list", onDecided)
            incident.user == me -> Notice(StatusKind.INFO, "This is about you. HR or the admin decides it.")
            decisions.isEmpty() -> Text("Nothing to decide.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            else -> {
                ReasonField(reason, { reason = it.take(Presence.REASON_MAX + 1) }, "Reason (5 to 1,000 characters)")
                Presence.reasonProblem(reason)?.let { if (reason.isNotEmpty()) Status(StatusKind.WARN, it) }
                if (busy) Status(StatusKind.WAIT, "Sending. It counts as decided only when the server answers.")
                for (decision in decisions) {
                    OutlineButton("${decision.button} with your fingerprint", {
                        val key = Presence.idKey(incident, decision, reason)
                        val args = Presence.args(incident, decision, reason, me, PresenceIds.of(key))
                        if (busy || args == null) {
                            // A problem with a typed reason is already shown under the field; say it once.
                            if (args == null && (reason.isEmpty() || Presence.reasonProblem(reason) == null)) answer = StatusKind.WARN to (Presence.reasonProblem(reason) ?: "Nothing to decide.")
                            return@OutlineButton
                        }
                        busy = true
                        sign("${decision.server}: ${incident.employee ?: incident.user}, ${Presence.whyWords(incident.why)}. Reason: ${reason.trim()}") { signed, trouble ->
                            if (!signed) {
                                busy = false
                                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                                return@sign
                            }
                            scope.launch {
                                val (result, code) = withContext(Dispatchers.IO) { server.decide(args["request_id"]!!, decision, args) }
                                busy = false
                                when (result.outcome) {
                                    Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                                        PresenceIds.forget(key)
                                        done = true
                                        answer = StatusKind.OK to decision.done
                                    }
                                    // No answer: the same request ID goes again on the next tap.
                                    Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> answer = StatusKind.NONE to result.sentence
                                    else -> {
                                        PresenceIds.forget(key)
                                        answer = StatusKind.BAD to (Presence.refusal(code) ?: result.sentence)
                                    }
                                }
                            }
                        }
                    }, danger = decision == IncidentDecision.SUSPEND)
                }
            }
        }
    }
