package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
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
 * Today, the home screen. What is shown is decided by [Today.cards] from what the server says exists for this
 * person. A card is one tap to one place; a card whose screen is not built yet is shown but is not a button.
 * Phone: one column. Tablet: two.
 *
 * @param who the person's name and site, shown under the date.
 * @param figures the person's figures from the server (`CockpitFigures`), under the cards on the same page.
 * @param figuresQuiet the figures were all read and there are none: only then may "nothing is waiting" be said.
 */
@Composable
fun TodayScreen(
    who: String, facts: TodayFacts, now: LocalDateTime, onOpen: (Lead) -> Unit, onRefresh: () -> Unit, open: Set<Lead> = Lead.entries.toSet(),
    figures: (@Composable () -> Unit)? = null, figuresQuiet: Boolean = true,
) {
    // Walk F5, R4: a card whose place is not shown here (roles, modules) is not shown at all.
    val cards = Today.cards(facts, now).filter { it.lead == null || it.lead in open }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Cockpit", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                Text("${Format.date(now.toLocalDate())} · $who", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                val (tone, line) = Today.status(facts, now)
                Status(kind(tone), line)
                for (warning in Today.warnings(facts)) Notice(StatusKind.WARN, warning)
                Today.failedLine(facts)?.let { ActionMessage(StatusKind.BAD, it, "Try again", onRefresh) }
                if (cards.isEmpty() && figuresQuiet) Today.emptyLine(facts)?.let { Notice(StatusKind.OK, it) }
            }
            if (wide) {
                Row(horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
                    for (half in 0..1) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            cards.filterIndexed { index, _ -> index % 2 == half }.forEach { TodayCard(it, onOpen, open) }
                        }
                    }
                }
            } else {
                for (card in cards) TodayCard(card, onOpen, open)
            }
            if (figures != null) Column(Modifier.widthIn(max = 640.dp)) { figures() }
        }
    }
}

@Composable
private fun TodayCard(card: Card, onOpen: (Lead) -> Unit, open: Set<Lead>) {
    // A card is a button only when its place is shown: a module that is off (B43) leads nowhere.
    val lead = card.lead?.takeIf { it in open }
    RowCard(icon(card.kind), card.title, card.line, pill = kind(card.tone) to card.word, onClick = if (lead != null) ({ onOpen(lead) }) else null)
}

/**
 * Cockpit while someone is signed in (walk R3): the attendance cards from the same server reads as My attendance and
 * My team (core `Today.fromServer`), so its numbers are those of the screens behind them. Read each time it is shown.
 */
@Composable
fun ServerCockpitScreen(server: ServerAttendance, onOpen: (Lead) -> Unit, open: Set<Lead>, figures: ServerCockpit? = null) {
    // "Nothing is waiting" waits for the figures too: said only once they were read and there are none (b14).
    var quiet by remember { mutableStateOf(figures == null) }
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Pair<OwnFacts, TeamFacts>?>(null) }
    LaunchedEffect(version) { read = withContext(Dispatchers.IO) { server.own() to server.team() } }
    val shown = read
    if (shown == null) {
        Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Cockpit", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Status(StatusKind.WAIT, "Reading your day from the server.")
        }
        return
    }
    val (own, team) = shown
    // The sites in view by their names (never "Site A" from a stand-in): check-in sites, then the sites marked for.
    val who = (own.sites.orEmpty().map { it.label } + team.sites.orEmpty().filter { it.supervisor || it.verifier }.map { it.label }).distinct().joinToString(", ").ifEmpty { "No site yet" }
    TodayScreen(
        who, Today.fromServer(own, team), LocalDateTime.now(), onOpen, onRefresh = { read = null; quiet = figures == null; version++ }, open = open,
        figures = figures?.let { cockpit -> { CockpitFigures(cockpit, onQuiet = { quiet = it }) } }, figuresQuiet = quiet,
    )
}
