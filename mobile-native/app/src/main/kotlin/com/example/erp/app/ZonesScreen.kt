package com.example.erp.app

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import com.example.erp.core.Attendance
import com.example.erp.core.HrRead
import com.example.erp.core.Invitee
import com.example.erp.core.OutsideRule
import com.example.erp.core.Outcome
import com.example.erp.core.PeopleFound
import com.example.erp.core.PlaceRead
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.SiteZones
import com.example.erp.core.TeamSite
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WalkInvitation
import com.example.erp.core.Why
import com.example.erp.core.Zone
import com.example.erp.core.ZoneApprover
import com.example.erp.core.ZoneStep
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Site zones against the server (rules in core `Zones`; P215, S8): [reader] for the lists (GET), [writer] for the steps
 * through the one [Saver] with its trace. [admin]: the person is the admin (core `Facts.manager`), who sees every site
 * and changes the settings and invitations; otherwise the sites where the person is the project manager. The server
 * decides again on every call. Nothing is kept on the phone.
 */
class ServerZones(private val reader: Transport, writer: Transport, tracer: Tracer, private val isAdmin: () -> Boolean) {
    val admin: Boolean get() = isAdmin()
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    private fun problem(reply: Reply): String? {
        if (reply is Reply.Answer && reply.status !in 200..299) Zones.refusal(reply.fields["code"])?.let { return it }
        return HrRead.why(reply)?.sentence
    }

    private fun <T> read(method: String, args: Map<String, String?>, parse: (Map<String, String?>) -> T?): Listed<T> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        problem(reply)?.let { return Listed(null, it, offline = reply is Reply.NoConnection) }
        return parse((reply as Reply.Answer).fields)?.let { Listed(it, null) } ?: Listed(null, Zones.UNREADABLE)
    }

    /** The sites shown: every site of `bootstrap` for the admin, else the person's sites as project manager. */
    fun sites(): Listed<List<TeamSite>> = read(ServerAttendance.BOOTSTRAP, emptyMap()) { boot ->
        Attendance.teamSites(mapOf("sites" to ServerAttendance.nested(boot["sites"])))?.filter { admin || it.approver }
    }

    fun zones(site: String): Listed<SiteZones> = read(Zones.ZONES, mapOf("site" to site)) {
        Zones.site(it, ServerAttendance.nested(it["zones"]), ServerAttendance.nested(it["main_boundary"]))
    }

    fun invitations(site: String): Listed<List<WalkInvitation>> = read(Zones.INVITATIONS, mapOf("site" to site)) { Zones.invitations(ServerAttendance.nested(it["invitations"])) }

    fun people(query: String, site: String): Listed<PeopleFound> = read(Zones.PEOPLE, Zones.peopleArgs(query, site)) { Zones.people(ServerAttendance.nested(it["people"]), it["more"]) }

    /** One step; the refusal's `code` when the server gave one. The zone calls take no request ID: never sent again by itself. */
    fun send(label: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> {
        val id = UUID.randomUUID().toString()
        return saver.save(id, label, method, args) to codes.take(id)
    }
}

/** A step's answer in words; [back]: the page offers only the way back to the list, which is read again. */
private class ZoneAnswer(val kind: StatusKind, val words: String, val back: Boolean)

/** One step at a time: the fingerprint question, then the call, then its answer in words. */
private class ZoneSending(private val server: ServerZones, private val sign: (String, (Boolean, String?) -> Unit) -> Unit, private val scope: CoroutineScope) {
    var busy by mutableStateOf(false)
    var answer by mutableStateOf<ZoneAnswer?>(null)

    fun send(question: String, label: String, method: String, args: Map<String, String?>, words: (Map<String, String?>) -> String?) {
        if (busy) return
        busy = true
        answer = null
        sign(question) { signed, trouble ->
            if (!signed) {
                busy = false
                answer = ZoneAnswer(StatusKind.NONE, trouble ?: "Not signed. Nothing was sent.", back = false)
                return@sign
            }
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.send(label, method, args) }
                    answer = when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> words(result.fields)?.let { ZoneAnswer(StatusKind.OK, it, back = true) } ?: ZoneAnswer(StatusKind.WARN, Zones.ANSWER_UNREADABLE, back = true)
                        // No request ID here: never sent again by itself; the list read again shows what was kept.
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (result.unsafe) ZoneAnswer(StatusKind.BAD, result.sentence, back = false) else ZoneAnswer(StatusKind.NONE, "${result.sentence} ${Zones.NOT_TOLD}", back = true)
                        else -> ZoneAnswer(StatusKind.BAD, Zones.refusal(code) ?: result.sentence, back = Zones.stale(code))
                    }
                } finally {
                    busy = false
                }
            }
        }
    }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit, keyboard: KeyboardType = KeyboardType.Text) {
    OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge,
        keyboardOptions = KeyboardOptions(keyboardType = keyboard), shape = RoundedCornerShape(Look.Corner),
    )
}

/** The answer and what can be done next: Back to the zones after a step that ended, else the page's own [form]. */
@Composable
private fun Answered(sending: ZoneSending, onDone: () -> Unit, form: @Composable () -> Unit) {
    sending.answer?.let { Notice(it.kind, it.words) }
    when {
        sending.busy -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
        sending.answer?.back == true -> MainButton("Back to the zones", onDone)
        else -> form()
    }
}

private sealed interface ZonePage {
    data object Settings : ZonePage
    data object Circle : ZonePage
    data object Invite : ZonePage
    data class Step(val zone: Zone, val step: ZoneStep) : ZonePage
}

/**
 * Site zones (P215): for each site its zones (name, kind, state), its three settings, and for the admin the open walk
 * invitations. The admin changes the settings and invites someone to walk the site; the admin or the site's project
 * manager adds a circle zone; the zone approver (the server's `may_decide`) approves, declines or stops using a zone.
 * Each step is signed with the fingerprint and sent once. [place] reads this phone's place for a circle's centre.
 */
@Composable
fun ZonesScreen(server: ServerZones, place: PlaceReader, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.sites() }
    var chosen by remember { mutableStateOf<TeamSite?>(null) }
    val sites = read?.value
    val only = sites?.singleOrNull()
    chosen?.let { site ->
        SiteZonesPage(server, site, place, sign, onBack = { if (only != null) onLeave() else chosen = null })
        return
    }
    if (only != null) {
        SiteZonesPage(server, only, place, sign, onBack = onLeave)
        return
    }
    AdminPage(onLeave, "Site zones") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading your sites.")
            sites == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = { version++ })
            sites.isEmpty() -> Notice(StatusKind.INFO, "You look after the zones of no site.")
            else -> {
                Text("Zones are the places of a site where a check-in counts as at the site.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                for (site in sites) RowCard(R.drawable.ic_fact_check, site.label, "Its zones and settings", chevron = true, onClick = { chosen = site })
            }
        }
    }
}

@Composable
private fun SiteZonesPage(server: ServerZones, site: TeamSite, place: PlaceReader, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.zones(site.name) }
    val invitations = if (server.admin) rememberListed(version) { server.invitations(site.name) } else null
    var page by remember { mutableStateOf<ZonePage?>(null) }
    val sending = remember { ZoneSending(server, sign, scope) }
    val again: () -> Unit = { page = null; sending.answer = null; version++ }
    val zones = read?.value

    page?.let { open ->
        val back: () -> Unit = {
            if (sending.answer?.back == true) again()
            else if (!sending.busy) {
                page = null
                sending.answer = null
            }
        }
        when {
            zones == null -> page = null
            open == ZonePage.Settings -> SettingsPage(site, zones, sending, back, again)
            open == ZonePage.Circle -> CirclePage(site, place, sending, back, again)
            open == ZonePage.Invite -> InvitePage(server, site, sending, back, again)
            open is ZonePage.Step -> StepPage(site, open, sending, back, again)
        }
        return
    }

    AdminPage({ if (!sending.busy) onBack() }, "Zones: ${site.label}") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the zones.")
            zones == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                val fresh = read.problem == null && !sending.busy
                sending.answer?.let { Notice(it.kind, it.words) }
                Eyebrow("Settings")
                for (line in Zones.settingsLines(zones.settings)) Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                if (server.admin && fresh) OutlineButton("Change the zone settings", { sending.answer = null; page = ZonePage.Settings })
                Eyebrow("Zones")
                if (zones.walked) Status(StatusKind.OK, Zones.WALKED)
                if (zones.zones.isEmpty() && !zones.walked) Text(Zones.NONE_YET, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                val now = LocalDateTime.now()
                for (zone in zones.zones) {
                    RowCard(R.drawable.ic_fact_check, zone.label, Zones.line(zone, now), pill = adminTone(zone.state.tone) to zone.state.word)
                    if (fresh) for (step in Zones.steps(zone, zones.mayDecide)) {
                        OutlineButton("${step.button} ${zone.label}", { sending.answer = null; page = ZonePage.Step(zone, step) }, danger = step != ZoneStep.APPROVE)
                    }
                }
                if (fresh && (server.admin || site.approver)) OutlineButton("Add a circle zone", { sending.answer = null; page = ZonePage.Circle })
                if (invitations != null) Invitations(site, invitations, fresh, sending, onInvite = { sending.answer = null; page = ZonePage.Invite }, onDone = again)
            }
        }
    }
}

@Composable
private fun Invitations(site: TeamSite, read: Listed<List<WalkInvitation>>?, fresh: Boolean, sending: ZoneSending, onInvite: () -> Unit, onDone: () -> Unit) {
    Eyebrow("Walk invitations")
    Text("Someone invited walks the site's boundary once, or a new zone, in the app.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    val list = read?.value
    when {
        read == null -> Status(StatusKind.WAIT, "Reading the invitations.")
        list == null -> Status(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "")
        list.isEmpty() -> Text("No open invitation.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> {
            val now = LocalDateTime.now()
            for (one in list) {
                RowCard(R.drawable.ic_person, one.to, Zones.invitationLine(one, now), pill = StatusKind.WAIT to "Open")
                if (fresh) OutlineButton("Cancel the invitation of ${one.to}", {
                    sending.send("Cancel the walk invitation of ${one.to} at ${site.label}", "Cancel a walk invitation", Zones.CANCEL_INVITE, mapOf("token" to one.name)) {
                        "Cancelled. The invitation can no longer be used."
                    }
                }, danger = true)
            }
        }
    }
    if (sending.answer?.back == true) OutlineButton("Read the list again", onDone)
    if (fresh) OutlineButton("Invite someone to walk this site", onInvite)
}

@Composable
private fun SettingsPage(site: TeamSite, zones: SiteZones, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    val now = zones.settings
    var approver by remember { mutableStateOf(now.approver) }
    var outside by remember { mutableStateOf(now.outside) }
    var km by remember { mutableStateOf(now.maxKm?.stripTrailingZeros()?.toPlainString().orEmpty()) }
    var problem by remember { mutableStateOf<String?>(null) }
    AdminPage(onBack, "Zone settings: ${site.label}") {
        Answered(sending, onDone) {
            Eyebrow("Who approves a new zone")
            for (each in ZoneApprover.entries) Choice(each.word, approver == each, { approver = each })
            Eyebrow("A check-in outside every zone")
            for (each in OutsideRule.entries) Choice("${each.word}: ${Zones.outsideWords(each)}", outside == each, { outside = each })
            Eyebrow("How far a zone may be from the site")
            Field("Distance in km (1 to 200)", km, { km = it.take(6) }, KeyboardType.Decimal)
            problem?.let { Status(StatusKind.WARN, it) }
            MainButton("Save with your fingerprint", {
                val args = Zones.settingsArgs(site.name, now, approver, outside, km)
                problem = when {
                    km.isNotBlank() && Zones.kmTyped(km) == null -> Zones.KM_PROBLEM
                    args == null -> "Nothing was changed."
                    else -> null
                }
                if (args != null && problem == null) {
                    sending.send(Zones.settingsQuestion(site.label, args), "Change the zone settings", Zones.SETTINGS, args) { "Saved. The zone settings of ${site.label} are changed." }
                }
            })
        }
    }
}

@Composable
private fun CirclePage(site: TeamSite, place: PlaceReader, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    var name by remember { mutableStateOf("") }
    var latitude by remember { mutableStateOf("") }
    var longitude by remember { mutableStateOf("") }
    var radius by remember { mutableStateOf("") }
    var note by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var reading by remember { mutableStateOf(false) }
    AdminPage(onBack, "Add a circle zone") {
        Text(site.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Answered(sending, onDone) {
            Text("A circle around a centre. Stand at the centre and use this phone's place, or type it.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Field("Name of the zone", name, { name = it.take(Zones.LABEL_MAX + 10) })
            if (reading) Status(StatusKind.WAIT, "Finding this phone's place.")
            else OutlineButton("Use this phone's place as the centre", {
                reading = true
                note = null
                place.read { found ->
                    reading = false
                    note = when (found) {
                        is PlaceRead.Missing -> StatusKind.WARN to found.why.line
                        is PlaceRead.Fix -> if (found.mock) StatusKind.WARN to "This place comes from an app that makes up places, so it is not used." else {
                            latitude = Zones.typed(found.latitude)
                            longitude = Zones.typed(found.longitude)
                            StatusKind.OK to "This phone's place, within ${found.accuracyM.toInt()} m."
                        }
                    }
                }
            })
            note?.let { (kind, words) -> Status(kind, words) }
            Field("Latitude of the centre", latitude, { latitude = it.take(14) }, KeyboardType.Decimal)
            Field("Longitude of the centre", longitude, { longitude = it.take(14) }, KeyboardType.Decimal)
            Field("Radius in metres", radius, { radius = it.take(6) }, KeyboardType.Number)
            MainButton("Add with your fingerprint", {
                val args = Zones.circleArgs(site.name, name, latitude, longitude, radius)
                if (args == null) note = StatusKind.WARN to (Zones.circleProblem(name, latitude, longitude, radius) ?: "Check what you typed.")
                else sending.send(Zones.circleQuestion(site.label, args), "Add a circle zone", Zones.CIRCLE, args, Zones::answered)
            })
        }
    }
}

@Composable
private fun StepPage(site: TeamSite, open: ZonePage.Step, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    var remarks by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    val zone = open.zone
    AdminPage(onBack, "${open.step.button} ${zone.label}") {
        RowCard(R.drawable.ic_fact_check, zone.label, Zones.line(zone, LocalDateTime.now()), pill = adminTone(zone.state.tone) to zone.state.word)
        Answered(sending, onDone) {
            if (open.step == ZoneStep.RETIRE) Notice(StatusKind.WARN, "Check-ins in this zone no longer count as at the site. It stays in the list as history.")
            ReasonField(remarks, { remarks = it.take(Zones.REMARKS_MAX + 50) }, "Remarks (optional, up to ${Zones.REMARKS_MAX} letters)")
            problem?.let { Status(StatusKind.WARN, it) }
            OutlineButton("${open.step.button} with your fingerprint", {
                val args = Zones.stepArgs(open.step, zone, remarks)
                problem = if (args == null) Zones.refusal("remarks_too_long") else null
                if (args != null) sending.send(Zones.stepQuestion(open.step, zone, site.label), "${open.step.button} a zone", Zones.method(open.step), args, Zones::answered)
            }, danger = open.step != ZoneStep.APPROVE)
        }
    }
}

@Composable
private fun InvitePage(server: ServerZones, site: TeamSite, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var typed by remember { mutableStateOf("") }
    var found by remember { mutableStateOf<Listed<PeopleFound>?>(null) }
    var searching by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<String?>(null) }
    var chosen by remember { mutableStateOf<Invitee?>(null) }
    AdminPage(onBack, "Invite someone to walk") {
        Text(site.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Answered(sending, onDone) {
            Field("Name of the person (2 letters or more)", typed, { typed = it.take(100) })
            problem?.let { Status(StatusKind.WARN, it) }
            if (searching) Status(StatusKind.WAIT, "Looking for people.")
            else OutlineButton("Find", {
                val query = Zones.query(typed)
                problem = if (query == null) Zones.refusal("query_too_short") else null
                if (query != null) {
                    searching = true
                    scope.launch {
                        try {
                            found = OfflineReads.within({ Listed<PeopleFound>(null, Why.NO_CONNECTION.sentence, offline = true) }) { server.people(query, site.name) }
                        } finally {
                            searching = false
                        }
                    }
                }
            })
            val result = found
            val people = result?.value
            when {
                result == null -> Unit
                people == null -> Status(if (result.offline) StatusKind.NONE else StatusKind.BAD, result.problem ?: "")
                people.people.isEmpty() -> Text(Zones.NOBODY, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                else -> {
                    for (one in people.people) Choice(one.shown, chosen == one, { chosen = one })
                    if (people.more) Status(StatusKind.INFO, Zones.MORE)
                }
            }
            chosen?.takeIf { people?.people?.contains(it) == true }?.let { who ->
                MainButton("Invite ${who.shown} with your fingerprint", {
                    sending.send(Zones.inviteQuestion(site.label, who), "Invite to walk a site", Zones.INVITE, Zones.inviteArgs(site.name, who)) { Zones.invited(it, who, LocalDateTime.now()) }
                })
            }
        }
    }
}
