package com.example.erp.app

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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.CockpitList
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.math.BigDecimal
import java.time.LocalDate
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
        val args = card.args.mapValues { (_, value) -> json(value) }
        val (fields, why) = call(card.call, args)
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

/** "Open the web" at [path] of the server; says [NO_BROWSER] when nothing opened. */
@Composable
internal fun OpenWebButton(open: (String) -> Boolean, path: String) {
    var failed by remember { mutableStateOf(false) }
    OutlineButton("Open the web", { failed = !open(path) })
    if (failed) Notice(StatusKind.WARN, NO_BROWSER)
}

/**
 * The person's figures, as a block for Cockpit's page: each card with its figure, read live, and the place it opens
 * (its list on the web, until the app has it: "Open this on the web for now."). One figure that cannot be read says so
 * on its card and never blanks the others; a list that cannot be read is never "nothing for you".
 */
@Composable
fun CockpitFigures(server: ServerCockpit) {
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
    // N4: a tap that no browser took is said, never dropped.
    var noBrowser by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Eyebrow("My figures")
        when (val read = list) {
            null -> Status(StatusKind.WAIT, "Reading your figures from the server.")
            is Part.Missing -> ActionMessage(if (read.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, read.why.sentence, "Try again", onAct = again)
            is Part.Shown -> {
                val cards = read.value.cards
                if (cards.isEmpty()) Text("No figures are set up for you. Your admin chooses them on the web.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                if (noBrowser) Notice(StatusKind.WARN, NO_BROWSER)
                for (card in cards) Figure(card, figures[card.name]) { noBrowser = !server.openWeb(Cockpit.webPath(card)) }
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
private fun Figure(card: NumberCard, figure: Part<BigDecimal>?, onOpen: () -> Unit) {
    val (title, pill) = when (figure) {
        null -> "Reading…" to null
        is Part.Shown -> Cockpit.shown(card, figure.value) to null
        is Part.Missing -> "Not read" to ((if (figure.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD) to "Not read")
    }
    val why = (figure as? Part.Missing)?.why?.sentence?.let { " $it" }.orEmpty()
    // N2: a list on the web that cannot carry the card's filters shows more than the figure counts, and says so.
    val where = if (Cockpit.exact(card)) WEB_FOR_NOW else "$WEB_FOR_NOW Opens the full list."
    RowCard(R.drawable.ic_cockpit, title, "${card.label}.$why $where", pill = pill, onClick = onOpen)
}

/**
 * Cockpit in a build signed in to a real server, with only the server's figures. Every card on it is real: a figure
 * read as the person, leading to its page on the web. The attendance cards (`Today.fromServer`) join it when that
 * part is merged.
 */
@Composable
fun CockpitCardsScreen(server: ServerCockpit, today: LocalDate = LocalDate.now()) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Cockpit", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text(Format.date(today), style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            CockpitFigures(server)
        }
    }
}
