package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.CockpitList
import com.example.erp.core.HrRead
import com.example.erp.core.Lead
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.math.BigDecimal
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * Cockpit's figures against the real server (P150; rules and path table in core `Cockpit`): `cockpit_cards` (GET) for
 * which cards exist for the person, then each card's own call (GET) as the person. Nothing is kept: the figures live
 * only on the screen that shows them. [openWeb] opens a path of the server in the phone's browser. Blocks: off the
 * main thread.
 */
class ServerCockpit(private val reader: Transport, val openWeb: (String) -> Boolean) {
    private fun call(method: String, args: Map<String, String?>): Pair<Map<String, String?>?, Why?> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        return HrRead.why(reply)?.let { null to it } ?: ((reply as Reply.Answer).fields to null)
    }

    fun cards(): Part<CockpitList> {
        val (fields, why) = call(Cockpit.CARDS, emptyMap())
        if (why != null) return Part.Missing(why)
        val read = fields?.let { f -> Cockpit.list(f.mapValues { (_, v) -> ServerAttendance.nested(v) }) }
        return read?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** One figure: the card's call with its arguments exactly as the server gave them, each as JSON. */
    fun figure(card: NumberCard): Part<BigDecimal> {
        // Defence in depth (second review N2): only ERPNext's own get_result is ever called, whatever a card names.
        if (!Cockpit.callable("Document Type", card.call)) return Part.Missing(Why.NOT_ALLOWED)
        val args = card.args.mapValues { (_, value) -> json(value) }
        val (fields, why) = call(Cockpit.GET_RESULT, args)
        if (why != null) return Part.Missing(why)
        return fields?.let(Cockpit::figure)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    private fun json(value: Any?): String? = when (value) {
        null -> null
        is String -> value
        is Map<*, *> -> JSONObject(value).toString()
        is List<*> -> JSONArray(value).toString()
        else -> value.toString()
    }
}

/** N4: what a tap that should open the web says when no browser on the phone takes it. */
const val NO_BROWSER = "No browser on this phone could open the web page. Turn on or install a browser, then try again."

/** A button that opens a page of the server in the browser; says [NO_BROWSER] when nothing opened. */
@Composable
internal fun OpenWebButton(open: () -> Boolean, label: String = "Open the web") {
    var failed by remember { mutableStateOf(false) }
    OutlineButton(label, { failed = !open() })
    if (failed) Notice(StatusKind.WARN, NO_BROWSER)
}

/**
 * The person's figures, as a block for Cockpit's page: each card with its figure, read live, and the place it opens:
 * a place of the app this person has ([open], K6: Inbox for the attendance entries), else its list on the web
 * ("Open this on the web for now."). One figure that cannot be read says so on its card and never blanks the others;
 * a list that cannot be read is never "nothing for you".
 */
@Composable
fun CockpitFigures(server: ServerCockpit, onQuiet: (Boolean) -> Unit = {}, open: Set<Lead> = emptySet(), onLead: (Lead) -> Unit = {}) {
    var version by remember { mutableIntStateOf(0) }
    var list by remember { mutableStateOf<Part<CockpitList>?>(null) }
    var figures by remember { mutableStateOf<Map<String, Part<BigDecimal>>>(emptyMap()) }
    LaunchedEffect(version) {
        val read = withContext(Dispatchers.IO) { server.cards() }
        list = read
        figures = emptyMap()
        for (card in (read as? Part.Shown)?.value?.cards.orEmpty()) {
            val one = withContext(Dispatchers.IO) { server.figure(card) }
            figures = figures + (card.name to one)
        }
    }
    val again: () -> Unit = { list = null; figures = emptyMap(); version++ }
    // Quiet: every figure was read and there is none, nothing hidden; anything else keeps "nothing is waiting" unsaid.
    val known = list
    val quiet = known is Part.Shown && known.value.cards.isEmpty() && known.value.notShown == 0
    LaunchedEffect(quiet) { onQuiet(quiet) }
    // N4: a tap that no browser took is said, never dropped.
    var noBrowser by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionHeader("My figures")
        when (val read = list) {
            null -> Status(StatusKind.WAIT, "Reading your figures from the server.")
            is Part.Missing -> ActionMessage(if (read.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, read.why.sentence, "Try again", onAct = again)
            is Part.Shown -> {
                val cards = read.value.cards
                if (cards.isEmpty()) Text("No figures are set up for you. Your admin chooses them on the web.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                if (noBrowser) Notice(StatusKind.WARN, NO_BROWSER)
                for (card in cards) {
                    val lead = Cockpit.inApp(card)?.takeIf { it in open }
                    Figure(card, figures[card.name], lead) { if (lead != null) onLead(lead) else noBrowser = !server.openWeb(Cockpit.webPath(card)) }
                }
                val missing = read.value.notShown
                if (missing > 0) {
                    Text(
                        (if (missing == 1) "1 of your cards cannot" else "$missing of your cards cannot") + " be shown on the phone. Your admin can see why on the web.",
                        style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
                    )
                }
                if (figures.values.any { it is Part.Missing }) OutlineButton("Read the figures again", again)
            }
        }
    }
}

@Composable
private fun Figure(card: NumberCard, figure: Part<BigDecimal>?, lead: Lead?, onOpen: () -> Unit) {
    val (title, pill) = when (figure) {
        null -> "Reading…" to null
        is Part.Shown -> Cockpit.shown(card, figure.value) to null
        is Part.Missing -> "Not read" to ((if (figure.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD) to "Not read")
    }
    val why = (figure as? Part.Missing)?.why?.sentence?.let { " $it" }.orEmpty()
    // N2: a list on the web that cannot carry the card's filters shows more than the figure counts, and says so.
    val where = when {
        lead == Lead.INBOX -> "Opens Inbox."
        lead == Lead.PRESENCE -> "Opens Away-day incidents."
        lead == Lead.NUMBER -> "Opens Verify my number."
        Cockpit.opensFullList(card) -> "$WEB_FOR_NOW Opens the full list."
        else -> WEB_FOR_NOW
    }
    RowCard(R.drawable.ic_cockpit, title, "${card.label}.$why $where", pill = pill, onClick = onOpen)
}
