package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import com.example.erp.core.Area
import com.example.erp.core.AreaGuest
import com.example.erp.core.AreaKind
import com.example.erp.core.AreaLists
import com.example.erp.core.AreaPerson
import com.example.erp.core.Areas
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.ZoneId
import java.util.UUID

/**
 * Who may see a department, a project or a group, against the server (rules in core Areas): [reader] for the list, read live
 * and never kept; [writes] for the three signed steps (the admin lists' one path with its trace and request ID); [zone]: the
 * site's time zone, null while not known; [owner]: the caller answers as the owner. Blocks: off the main thread.
 */
class ServerAreas(private val reader: Transport, internal val writes: ServerAdminLists, internal val zone: () -> ZoneId?, private val owner: () -> Boolean) {
    /** The server itself said that it has no such call: no row and no page, until the app starts again. */
    var notThere by mutableStateOf(false)
        private set

    /**
     * The number of the sign-in ([Account.signInNumber]) to whom the server named an area: the row under More is theirs only,
     * so an earlier person's never shows. Only this is kept of the answer, in memory ([look]). Null: no row.
     */
    var yes by mutableStateOf<Int?>(null)
        private set

    /** The server names no area any more, or refuses the list: the row goes. */
    internal fun over() {
        yes = null
    }

    /**
     * The quiet call after a start answer (API.md, "Who can see a department, a project or a group"): the server learns from it that this
     * phone has the screen, and the app whether there is a row. Only the server's own answer changes anything: without one all
     * stays as it was, and nothing is said. One at a time, so an earlier answer never stands over a later one. [signIn]: the
     * number of the sign-in; an answer for an earlier one is dropped.
     */
    @Synchronized
    internal fun look(signIn: () -> Int) {
        val mine = signIn()
        val got = try {
            list()
        } catch (e: RuntimeException) {
            return
        }
        if (signIn() != mine) return
        val areas = got.value?.areas
        if (areas != null) yes = mine.takeIf { areas.isNotEmpty() }
        else if (got.refused && got.why != Why.SIGNED_OUT) over()
    }

    fun list(): Listed<AreaLists> {
        val reply = reader.call(Areas.LIST, emptyMap(), UUID.randomUUID().toString())
        noList<AreaLists>(reply, Areas::listRefusal)?.let { none ->
            if (none.why == Why.NOT_THERE) notThere = true
            return none
        }
        val fields = (reply as Reply.Answer).fields
        return Areas.read(fields["on"], ServerAttendance.nested(fields["areas"]), ServerAttendance.nested(fields["people"]), writes.user(), owner())?.let { Listed(it, null) }
            ?: Listed(null, Why.UNREADABLE.sentence, why = Why.UNREADABLE)
    }
}

/** One step begun on a page: with which list, in which area, and about whom ([row]: to take out; null: to let somebody in). */
private class AreaStep(val lists: AreaLists, val area: Area, val row: AreaGuest?)

/**
 * "Who can see <area>" (owner and MD, 27 December 2026): whom the head of a department, a project manager or the HR Head let into
 * their area; somebody let in or taken out, and the first day's question answered, each with the fingerprint. Its row under
 * More is the only way here: no alert, no link and no other app. Online only: nothing is kept on the phone, and nothing is
 * decided from an older list. No screenshot, and no picture with an error report: a group's name may say what it is about.
 */
@Composable
internal fun AreasScreen(server: ServerAreas, sign: Sign, onLeave: () -> Unit) {
    KeepOffScreenshots()
    NoErrorPicture() // for every page below: they are drawn from here
    var version by remember { mutableIntStateOf(0) }
    // Each refusal drops the list read before: it is not shown again, neither by Back nor without signal.
    var refusals by remember { mutableIntStateOf(0) }
    val read = rememberListed(version, refusals) { server.list() }
    // Which area is open, by its kind and record name: what stands in it is always the list read last.
    var opened by remember { mutableStateOf<Pair<AreaKind, String>?>(null) }
    var step by remember { mutableStateOf<AreaStep?>(null) }
    // Why the last step was not taken, over the list read again.
    var refused by remember { mutableStateOf<String?>(null) }
    val lists = read?.value
    val area = lists?.areas?.firstOrNull { it.kind to it.area == opened }
    // Their right ended: the page goes. After a refusal its words stay until they were read.
    val none = lists != null && lists.areas.isEmpty()
    val out: () -> Unit = {
        if (none || read?.refused == true) server.over()
        onLeave()
    }
    val leave by rememberUpdatedState(out)
    val ends = server.notThere || (none && refused == null)
    LaunchedEffect(ends) { if (ends) leave() }
    LaunchedEffect(lists) { if (lists != null && area == null) opened = null }

    val steps = SignedSteps(
        server.writes, sign, server::list, Areas.READING, Areas.NO_ANSWER_YET, Areas::stays,
        onBack = { step = null }, onFresh = { step = null; refused = null; version++ },
        onRefused = { refused = it; step = null; refusals++ }, onNotThere = onLeave,
    )
    val begun = step
    if (begun != null) {
        if (begun.row == null) LetInPages(steps, begun.lists, begun.area) else TakeOutPage(steps, begun.lists, begun.area, begun.row)
        return
    }
    val begin: (AreaLists, Area, AreaGuest?) -> Unit = { from, where, row -> refused = null; step = AreaStep(from, where, row) }
    val close: () -> Unit = { refused = null; opened = null }
    // An older list, shown while there is no signal, is to look at only.
    val fresh = read != null && read.problem == null && !ends
    if (lists != null && area != null && fresh) {
        val asked = Areas.asked(lists, area)
        if (asked.isNotEmpty()) {
            FirstDayPage(steps, lists, area, asked, server.zone(), refused, close, begin)
            return
        }
    }
    AdminPage(if (opened != null) close else out, if (lists != null && area != null) Areas.title(lists, area) else Areas.TITLE) {
        // Not in a report: these words may name the area.
        refused?.takeIf { it != read?.problem }?.let { Notice(StatusKind.BAD, it, report = false) }
        if (read == null || ends) Status(StatusKind.WAIT, Areas.READING)
        else {
            read.problem?.let { MissingRead(read.why ?: if (read.offline) Why.NO_CONNECTION else Why.UNREADABLE, { version++ }, text = it) }
            if (lists != null && !fresh) Status(StatusKind.INFO, SignedDecision.NEEDS_SIGNAL)
            if (lists != null && lists.unread) Notice(StatusKind.WARN, Areas.UNREAD_ROW)
            if (lists != null && area != null) WhoIsIn(lists, area, server.zone(), fresh, begin)
            else if (none) MainButton(Areas.BACK, out)
            else if (lists != null) AreaRows(lists) { refused = null; opened = it.kind to it.area }
        }
    }
}

/** ponytail: every area is drawn, no search; one when somebody leads more than a few dozen. */
@Composable
private fun AreaRows(lists: AreaLists, onOpen: (Area) -> Unit) {
    for (area in lists.areas) {
        val asks = Areas.asked(lists, area).isNotEmpty()
        RowCard(R.drawable.ic_groups, Areas.title(lists, area), if (asks) Areas.firstDay(lists, area) else "", chevron = true, onClick = { onOpen(area) })
    }
}

/** Whom they let into [area]; without a [fresh] list nothing here can be tapped. */
@Composable
private fun WhoIsIn(lists: AreaLists, area: Area, zone: ZoneId?, fresh: Boolean, begin: (AreaLists, Area, AreaGuest?) -> Unit) {
    if (fresh) MainButton(Areas.LET_SOMEBODY, { begin(lists, area, null) })
    if (area.people.isEmpty()) Text(Areas.NOBODY, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    for (row in area.people) Panel {
        Text(Areas.guest(row, zone), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        WhichOne(lists, area, row.who)
        if (fresh && Areas.mayTakeOut(lists, area, row)) OutlineButton(Areas.TAKE_OUT, { begin(lists, area, row) }, danger = true)
    }
    Areas.ownPeople(lists, area)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
}

/** What tells two people of one name apart; nothing for anybody else. */
@Composable
private fun WhichOne(lists: AreaLists, area: Area, who: AreaPerson) {
    Areas.account(lists, area, who)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
}

/** The first day's question, over the rest of the area: "Keep" or "Take out" beside each name; who is not tapped is asked about again. */
@Composable
private fun FirstDayPage(
    steps: SignedSteps<AreaLists>, lists: AreaLists, area: Area, asked: List<AreaPerson>, zone: ZoneId?, refused: String?,
    onBack: () -> Unit, begin: (AreaLists, Area, AreaGuest?) -> Unit,
) {
    // For this area as read: read again, everybody is asked about anew.
    val stay = remember(area) { mutableStateMapOf<String, Boolean>() }
    val yes = asked.filter { stay[it.user] == true }
    val no = asked.filter { stay[it.user] == false }
    val args = Areas.answerArgs(area, yes, no)
    SecondLookStep(
        steps, Areas.title(lists, area), Areas.key(Areas.ANSWER, args), moved = { Areas.answerMoved(lists, it, area, yes, no) }, result = Areas::answered,
        refusal = Areas::refusal, onBack = onBack, doneLabel = Areas.BACK,
    ) { key, submit ->
        refused?.let { Notice(StatusKind.BAD, it, report = false) }
        if (lists.unread) Notice(StatusKind.WARN, Areas.UNREAD_ROW)
        Text(Areas.firstDay(lists, area), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        for (who in asked) Panel {
            Text(Areas.name(who), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            WhichOne(lists, area, who)
            for ((label, stays) in listOf(Areas.KEEP to true, Areas.TAKE_OUT to false)) {
                // A second tap takes the answer about this person back.
                Choice(label, stay[who.user] == stays, { if (stay[who.user] == stays) stay.remove(who.user) else stay[who.user] = stays })
            }
        }
        if (yes.isNotEmpty() || no.isNotEmpty()) {
            MainButton(Areas.CONFIRM, { submit(AdminChange(key, Areas.ANSWER, Areas.CONFIRM, args, Areas.answerSigns(lists, area, yes, no)), null) }, icon = R.drawable.ic_fingerprint)
        }
        WhoIsIn(lists, area, zone, fresh = true, begin)
    }
}

/** "Let somebody in": who, then the question; Back goes one step back, Cancel to the area, and nothing is sent before the last one. */
@Composable
private fun LetInPages(steps: SignedSteps<AreaLists>, lists: AreaLists, area: Area) {
    var person by remember { mutableStateOf<AreaPerson?>(null) }
    val who = person
    if (who == null) {
        ChoosePerson(lists, area, steps.onBack) { person = it }
        return
    }
    val args = Areas.args(area, who)
    SecondLookStep(
        steps, Areas.LET_SOMEBODY, Areas.key(Areas.LET, args), moved = { Areas.letMoved(lists, it, area, who) }, result = { Areas.letIn(lists, area, who, it) },
        refusal = Areas::refusal, onBack = { person = null }, doneLabel = Areas.BACK,
    ) { key, submit ->
        Text(Areas.question(lists, area, who), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        WhichOne(lists, area, who)
        MainButton(Areas.LET_IN, { submit(AdminChange(key, Areas.LET, Areas.LET_IN, args, Areas.letSigns(lists, area, who)), null) }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Areas.CANCEL, steps.onFresh)
    }
}

/** ponytail: every row is drawn, as in People; a list that draws only what is in view once a site has many hundred accounts. */
@Composable
private fun ChoosePerson(lists: AreaLists, area: Area, onBack: () -> Unit, onChoose: (AreaPerson) -> Unit) {
    var typed by remember { mutableStateOf("") }
    AdminPage(onBack, Areas.LET_SOMEBODY) {
        if (lists.unread) Notice(StatusKind.WARN, Areas.UNREAD_ROW)
        SearchField(typed, Areas.SEARCH) { typed = it }
        val found = Areas.find(lists, area, typed)
        if (found.isEmpty()) Notice(StatusKind.INFO, Areas.NO_PERSON)
        for (who in found) RowCard(R.drawable.ic_person, Areas.name(who), Areas.account(lists, area, who).orEmpty(), chevron = true, onClick = { onChoose(who) })
    }
}

@Composable
private fun TakeOutPage(steps: SignedSteps<AreaLists>, lists: AreaLists, area: Area, row: AreaGuest) {
    val args = Areas.args(area, row.who)
    SecondLookStep(
        steps, Areas.title(lists, area), Areas.key(Areas.TAKE, args), moved = { Areas.takeMoved(lists, it, area, row) }, result = { Areas.takenOut(lists, area, row.who, it) },
        refusal = Areas::refusal, onBack = steps.onBack, doneLabel = Areas.BACK,
    ) { key, submit ->
        Text(Areas.takeQuestion(lists, area, row.who), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        WhichOne(lists, area, row.who)
        MainButton(Areas.TAKE_OUT, { submit(AdminChange(key, Areas.TAKE, Areas.TAKE_OUT, args, Areas.takeSigns(lists, area, row.who)), null) }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Areas.CANCEL, steps.onFresh)
    }
}
