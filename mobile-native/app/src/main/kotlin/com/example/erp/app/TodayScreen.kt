package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Surface
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import com.example.erp.core.Source
import com.example.erp.core.TaskBook
import com.example.erp.core.TaskRow
import com.example.erp.core.WaitingItem
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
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
import androidx.compose.runtime.setValue
import com.example.erp.core.OwnFacts
import com.example.erp.core.TeamFacts
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Card
import com.example.erp.core.CardKind
import com.example.erp.core.Format
import com.example.erp.core.Lead
import com.example.erp.core.Today
import com.example.erp.core.TodayFacts
import com.example.erp.core.Tone
import java.time.LocalDateTime

private fun kind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private fun icon(kind: CardKind) = when (kind) {
    CardKind.MY_ATTENDANCE -> R.drawable.ic_fingerprint
    // A rejection is not "back": the person icon of the team's entries (walk F14).
    CardKind.MY_TEAM, CardKind.FACES_MISSING, CardKind.RETURNED -> R.drawable.ic_person
    CardKind.WAITING_TO_SEND -> R.drawable.ic_offline
    CardKind.TO_VERIFY, CardKind.TO_APPROVE -> R.drawable.ic_inbox
    CardKind.MY_SITES, CardKind.MY_REQUESTS -> R.drawable.ic_today
    CardKind.CHAT -> R.drawable.ic_chat
    CardKind.MAIL -> R.drawable.ic_mail
}

/**
 * Cockpit, the home screen (design stage 2). What is shown is decided by core `Today` from what the server says
 * exists for this person. From the top: the greeting by the phone's clock, with the site, the date and the time under
 * it and "Online" or "Offline" beside it; the vault card, only when something waits for the person's decision (counts
 * and urgency only, and the button to Inbox) or when that count is not known; the attendance cards (the person's own
 * day, the team's with its bar); "Tasks Today" (counts by kind, never a task's words: the owner, 5 December 2026);
 * then the other cards. A card is one tap to one place; a card whose screen is not built yet is shown but is not a
 * button. Phone: one column. Tablet: two (the vault and attendance at the left, tasks and the rest at the right).
 * The titles and headlines here are the design's own sizes ([CockpitType]).
 *
 * @param who the person's site, shown under the greeting with the date and the time. No role is shown: the server
 *   gives the app facts about the person (supervises, verifies, approves), never a title to print.
 * @param figures the person's figures from the server (`CockpitFigures`), under the cards on the same page.
 * @param figuresQuiet the figures were all read and there are none: only then may "nothing is waiting" be said.
 * @param vault false: this page has no count of what waits (signed in beside a stand-in Inbox), so no vault card.
 */
@Composable
fun TodayScreen(
    who: String, facts: TodayFacts, now: LocalDateTime, onOpen: (Lead) -> Unit, onRefresh: () -> Unit, open: Set<Lead> = Lead.entries.toSet(),
    figures: (@Composable () -> Unit)? = null, figuresQuiet: Boolean = true, vault: Boolean = true,
) = CockpitType {
    // Walk F5, R4: a card whose place is not shown here (roles, modules) is not shown at all.
    val all = Today.cards(facts, now).filter { it.lead == null || it.lead in open }
    // What waits for a decision is the vault card's; the person's own day and the team's are the cards under it.
    val hero = if (vault && Lead.INBOX in open) Today.vault(facts, now) else null
    val cards = all.filter { it.kind != CardKind.TO_VERIFY && it.kind != CardKind.TO_APPROVE }
    val (first, others) = cards.partition { it.kind == CardKind.MY_ATTENDANCE || it.kind == CardKind.MY_TEAM }
    val tasksOpen = Lead.TASKS in open
    val taskRows = facts.tasks?.takeIf { tasksOpen }?.let(Today::taskRows)
    val tasksUnread = tasksOpen && Source.TASKS in facts.failed
    val top = @Composable {
        if (hero != null) {
            VaultCard(
                hero.label, hero.figure, hero.lines, chip = hero.urgent.takeIf { it > 0 }?.let { "$it urgent" },
                // The count is not known (no connection, or the list could not be read): the card's button reads again.
                action = if (hero.open) ("Open Inbox" to { onOpen(Lead.INBOX) }) else ("Try again" to onRefresh), actionIcon = R.drawable.ic_inbox.takeIf { hero.open },
            )
        }
        for (card in first) TodayCard(card, onOpen, open, facts)
    }
    val below = @Composable {
        if (taskRows != null || tasksUnread) TasksCard(taskRows, count = facts.tasks?.takeIf { taskRows != null }?.count, online = facts.online) { onOpen(Lead.TASKS) }
        for (card in others) TodayCard(card, onOpen, open, facts)
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        // The design's outer margin: 16 on a phone, 24 from a tablet's width on.
        val margin = if (maxWidth >= 600.dp) 24.dp else Look.Gap
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(margin), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                CockpitHeader(who, now, facts.online)
                val (tone, line) = Today.status(facts, now)
                Status(kind(tone), line)
                for (warning in Today.warnings(facts)) Notice(StatusKind.WARN, warning)
                // An Inbox list that is not known is said once, by the vault card, which has "Try again" itself.
                Today.failedLine(facts, said = if (hero != null && !hero.open) setOf(Source.APPROVALS) else emptySet())?.let { ActionMessage(StatusKind.BAD, it, "Try again", onRefresh) }
                // "Nothing is waiting" also counts the vault's cards and the tasks: never over something that waits.
                if (all.isEmpty() && taskRows.isNullOrEmpty() && figuresQuiet) Today.emptyLine(facts)?.let { Notice(StatusKind.OK, it) }
            }
            if (wide) {
                Row(horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
                    Column(Modifier.weight(0.55f), verticalArrangement = Arrangement.spacedBy(12.dp)) { top() }
                    Column(Modifier.weight(0.45f), verticalArrangement = Arrangement.spacedBy(12.dp)) { below() }
                }
            } else {
                top()
                below()
            }
            if (figures != null) Column(Modifier.widthIn(max = 640.dp)) { figures() }
        }
    }
}

/**
 * Cockpit's first row, as the design lays it out: the greeting by the phone's clock (the page's heading); under it the
 * site, the date and the time; and whether the phone reaches the server (a mark and a word). The design's role beside
 * the greeting is left out (the server sends none), and so is its button to sign in on a computer (not offered yet).
 */
@Composable
private fun CockpitHeader(who: String, now: LocalDateTime, online: Boolean) {
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.padding(end = 12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(Today.greeting(now), Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text(listOf(who, Format.date(now.toLocalDate()), Format.time(now)).filter { it.isNotEmpty() }.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        if (online) Pill(StatusKind.OK, "Online") else Pill(StatusKind.NONE, "Offline")
    }
}

@Composable
private fun TodayCard(card: Card, onOpen: (Lead) -> Unit, open: Set<Lead>, facts: TodayFacts) {
    // A card is a button only when its place is shown: a module that is off (B43) leads nowhere.
    val lead = card.lead?.takeIf { it in open }
    val onClick = if (lead != null) ({ onOpen(lead) }) else null
    val pill = kind(card.tone) to card.word
    val team = facts.team
    when {
        // The figure says how many; the line beside it says what it counts and where the sheet is, never the figure again.
        card.kind == CardKind.MY_TEAM && team != null ->
            ProgressCard("Crew Attendance", Today.crewLine(team), figure = "${team.marked} / ${team.total}", progress = team.marked.toFloat() / team.total, pill = pill, action = "Mark team", onClick = onClick)
        card.kind == CardKind.MY_ATTENDANCE -> ProgressCard("Your attendance today", card.line, pill = pill, action = "My attendance", onClick = onClick)
        else -> RowCard(icon(card.kind), card.title, card.line, pill = pill, onClick = onClick)
    }
}

/**
 * The tasks card, with its own title "Tasks Today" and, at the title's right, the bar's number ([count]): one row per
 * kind of task that needs the person today (the kind, how many, a pill), and the capsule to Tasks. Counts only, and no
 * mark that looks like a box to tick: the whole card is one tap to Tasks, and a task is finished on its own page.
 * [rows] null: the tasks could not be read, which is said and never shown as none; without a connection ([online]
 * false) with the plain mark, as the figures say it, not as a failure.
 */
@Composable
private fun TasksCard(rows: List<TaskRow>?, count: Int?, online: Boolean, onOpen: () -> Unit) {
    val pillBelow = LocalDensity.current.fontScale > 1.3f
    Surface(onOpen, Modifier.fillMaxWidth().heightIn(min = Look.Touch), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Tasks Today", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                if (count != null) Text("$count", style = MaterialTheme.typography.labelMedium, color = Look.Muted)
            }
            when {
                rows == null -> Status(if (online) StatusKind.BAD else StatusKind.NONE, "Your tasks could not be read just now.")
                rows.isEmpty() -> Status(StatusKind.OK, "No task needs you today.")
                else -> for (row in rows) {
                    HorizontalDivider(color = Look.Line, thickness = Look.LineWidth)
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(row.title, style = MaterialTheme.typography.titleMedium)
                            Text(row.line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                            if (pillBelow) Pill(kind(row.tone), row.word)
                        }
                        if (!pillBelow) Pill(kind(row.tone), row.word)
                    }
                }
            }
            HorizontalDivider(color = Look.Line, thickness = Look.LineWidth)
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) { Capsule("Open all tasks") }
        }
    }
}

/**
 * Cockpit while someone is signed in (walk R3): the attendance cards from the same server reads as My attendance and
 * My team (core `Today.fromServer`), so its numbers are those of the screens behind them; those two are read each
 * time it is shown. Inbox and Tasks are never read here: the frame reads them once for the bar and hands the same
 * readings down, so the vault card's count is the bar's Inbox number and "Tasks Today" the bar's Tasks number.
 *
 * @param inbox the frame's reading of the server's Inbox list. Null: this person has no Inbox, so no vault card.
 * @param tasks the frame's reading of the person's own tasks and what the bar's Tasks number counts (B51). Null: this
 *   person has no Tasks, so no tasks card.
 * @param onReload "Try again": the frame reads Inbox and Tasks again, as this screen reads the attendance again.
 */
@Composable
fun ServerCockpitScreen(
    server: ServerAttendance, onOpen: (Lead) -> Unit, open: Set<Lead>, figures: ServerCockpit? = null,
    inbox: Reading<List<WaitingItem>>? = null, tasks: Pair<Reading<TaskBook>, List<String>>? = null, onReload: () -> Unit = {},
) {
    // "Nothing is waiting" waits for the figures too: said only once they were read and there are none (b14).
    var quiet by remember { mutableStateOf(figures == null) }
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Pair<OwnFacts, TeamFacts>?>(null) }
    LaunchedEffect(version) {
        read = withContext(Dispatchers.IO) {
            coroutineScope {
                val own = async { server.own() }
                val team = async { server.team() }
                own.await() to team.await()
            }
        }
    }
    val shown = read
    val now = LocalDateTime.now()
    // Until the frame's readings have answered too: never a card that says "could not be read" for a reading still on its way.
    if (shown == null || inbox?.done == false || tasks?.first?.done == false) {
        CockpitType {
            Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(Today.greeting(now), Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                Status(StatusKind.WAIT, "Reading your day from the server.")
            }
        }
        return
    }
    val (own, team) = shown
    // The sites in view by their names (never "Site A" from a stand-in): check-in sites, then the sites marked for.
    val who = (own.sites.orEmpty().map { it.label } + team.sites.orEmpty().filter { it.supervisor || it.verifier }.map { it.label }).distinct().joinToString(", ").ifEmpty { "No site yet" }
    val book = tasks?.first?.value
    val facts = Today.fromServer(own, team)
        .let { if (inbox != null) Today.withInbox(it, inbox.value, now) else it }
        // Counted on the server's day of that reading, as the bar's number is.
        .let { if (tasks != null) Today.withTasks(it, book?.lists, book?.today?.atStartOfDay() ?: now, tasks.second) else it }
    TodayScreen(
        who, facts, now, onOpen, onRefresh = { read = null; quiet = figures == null; version++; onReload() }, open = open,
        figures = figures?.let { cockpit -> { CockpitFigures(cockpit, onQuiet = { quiet = it }) } }, figuresQuiet = quiet, vault = inbox != null,
    )
}
