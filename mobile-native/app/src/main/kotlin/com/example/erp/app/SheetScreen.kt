package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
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
import com.example.erp.core.Format
import com.example.erp.core.Inbox
import com.example.erp.core.Recovery
import com.example.erp.core.Said
import com.example.erp.core.SheetReview
import com.example.erp.core.TeamSite
import java.time.LocalDate
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What came back for the whole sheet: per entry, or one sentence for the whole call. */
private class SheetAnswer(val results: List<SheetReview.Result>?, val said: Said?)

/**
 * b72: a whole site's attendance sheet approved in one signed step (core `SheetReview`). Read live, only online, never
 * queued: a decision is never sent later. The count and the site are in the fingerprint question; the answer says per
 * entry what was approved and what was not, and why.
 */
@Composable
internal fun SheetPage(server: ServerInbox, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit) {
    val scope = rememberCoroutineScope()
    var sites by remember { mutableStateOf<List<TeamSite>?>(null) }
    var sitesCount by remember { mutableIntStateOf(0) }
    var site by remember { mutableStateOf<TeamSite?>(null) }
    var readCount by remember { mutableIntStateOf(0) }
    var rows by remember { mutableStateOf<List<SheetReview.Row>?>(null) }
    var loaded by remember { mutableStateOf(false) }
    var seen by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var answer by remember { mutableStateOf<SheetAnswer?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false) } }
    val busy = asking || sending
    val back = { if (!busy) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(sitesCount) {
        val mine = withContext(Dispatchers.IO) { server.sites() }.filter { it.approver }
        sites = mine
        if (mine.size == 1) site = mine.first()
    }
    LaunchedEffect(site, readCount) {
        val chosen = site ?: return@LaunchedEffect
        loaded = false
        seen = false
        rows = withContext(Dispatchers.IO) { server.sheet(chosen.name) }
        loaded = true
    }

    fun approve(chosen: TeamSite, mine: List<SheetReview.Row>) {
        if (busy || mine.isEmpty()) return
        trouble = null
        asking = true
        sign(SheetReview.question(mine.size, chosen.label)) { signed, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            val key = SheetReview.idKey(chosen.name, mine)
            val id = InboxIds.of(key)
            sending = true
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.reviewMany(id, SheetReview.args(mine, id)) }
                    val got = if (result.outcome == com.example.erp.core.Outcome.SAVED) {
                        val list = SheetReview.results(ServerAttendance.nested(result.fields["results"]))
                        SheetAnswer(list, if (list == null) Said(SheetReview.UNREADABLE, false) else null)
                    } else {
                        SheetAnswer(null, SheetReview.whole(result, code))
                    }
                    if (got.said?.keepId != true) InboxIds.forget(key)
                    answer = got
                    if (got.results?.any { it.done } == true || got.said?.reread == true) onDecided()
                } finally {
                    sending = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text("Approve a whole sheet", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val chosen = site
            val list = sites
            val got = answer
            when {
                got != null -> {
                    val said = got.said
                    if (said != null) {
                        RefusalNotice(said.sentence)
                        if (said.keepId && chosen != null) MainButton("Try again", { answer = null; rows?.let { approve(chosen, SheetReview.mine(it)) } })
                    } else {
                        val results = got.results.orEmpty()
                        Notice(if (results.all { it.done }) StatusKind.OK else StatusKind.WARN, SheetReview.summary(results))
                        val byName = rows.orEmpty().associateBy { it.name }
                        for (r in results) Panel {
                            Text(byName[r.name]?.employeeName?.let(Inbox::short) ?: Inbox.short(r.name), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                            Status(if (r.done) StatusKind.OK else StatusKind.BAD, r.sentence)
                        }
                    }
                    OutlineButton("Read the sheet again", { answer = null; readCount++ })
                    OutlineButton("Back to the list", back)
                }
                list == null -> Status(StatusKind.WAIT, "Reading your sites.")
                chosen == null -> {
                    if (list.isEmpty()) {
                        Notice(StatusKind.INFO, "You approve attendance at no site, or your sites could not be read.")
                        OutlineButton("Read again", { sites = null; sitesCount++ })
                    }
                    for (s in list) OutlineButton(Inbox.short(s.label), { site = s })
                }
                !loaded -> Status(StatusKind.WAIT, "Reading the sheet.")
                rows == null -> {
                    // b42: read again by itself; the quiet "Try again" once the tries slowed down.
                    AutoRecover(true) { readCount++ }
                    Notice(StatusKind.NONE, "No connection, or the server did not answer. Nothing could be read. ${Recovery.BY_ITSELF}")
                    QuietRetry { readCount++ }
                }
                else -> Sheet(chosen, rows.orEmpty(), sending, trouble, seen, { seen = it }) { approve(chosen, it) }
            }
        }
    }
}

@Composable
private fun Sheet(
    site: TeamSite, rows: List<SheetReview.Row>, sending: Boolean, trouble: String?, seen: Boolean, onSeen: (Boolean) -> Unit,
    onApprove: (List<SheetReview.Row>) -> Unit,
) {
    val mine = SheetReview.mine(rows)
    Text(Inbox.short(site.label), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    if (mine.isEmpty()) {
        Notice(StatusKind.OK, "Nothing at this site waits for your approval.")
        return
    }
    val left = rows.size - mine.size
    Text(
        "${mine.size} to approve." + (if (left > 0) " $left you cannot decide here; they are left out." else ""),
        style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
    )
    for (r in rows) Panel {
        Text(Inbox.short(r.employeeName), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(
            listOfNotNull(runCatching { Format.date(LocalDate.parse(r.date)) }.getOrDefault(r.date), r.shift?.let(Inbox::short), r.status?.lowercase()).joinToString(", "),
            style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
        )
        for (c in r.cautions) Status(StatusKind.WARN, c)
        if (r !in mine) Status(StatusKind.NONE, "You cannot decide this one here.")
    }
    when {
        sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
        else -> {
            trouble?.let { Notice(StatusKind.WARN, it) }
            SwitchRow("I have looked at every entry above", "Needed before you can approve.", seen, onSeen)
            if (seen) MainButton("Approve all ${mine.size} with your fingerprint", { onApprove(mine) })
        }
    }
}
