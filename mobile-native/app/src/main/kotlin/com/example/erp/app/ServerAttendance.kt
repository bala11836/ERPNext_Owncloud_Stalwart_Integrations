package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.example.erp.face.FaceKit
import com.example.erp.face.FaceRegister
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.EntryPage
import com.example.erp.core.Enrolled
import com.example.erp.core.FaceIdentify
import com.example.erp.core.FaceRegistration
import com.example.erp.core.WorkerFace
import com.example.erp.core.Identified
import com.example.erp.core.OwnFacts
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.TeamFacts
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Own and team attendance against the real server (`custom_hr.api`), through the signed-in connection: [reader] for
 * the reading calls (GET), [writer] for the saving calls. The answers go through the same readers of `core`
 * `Attendance` as the stand-in's, and the saves through the one [Saver] with its trace. Every function here blocks:
 * call it off the main thread.
 */
class ServerAttendance(private val reader: Transport, private val writer: Transport, tracer: Tracer, private val now: () -> LocalDateTime = LocalDateTime::now) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /**
     * One reading call: the answer's fields, each list or object in them read as plain values (a list answer is
     * under "value"); null when there is no readable answer (no connection, refused, signed out). Never a guess.
     */
    fun read(method: String, args: Map<String, String?> = emptyMap()): Map<String, Any?>? {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status !in 200..299) return null
        return reply.fields.mapValues { (name, value) -> if (name in LISTS) nested(value) else value }
    }

    fun own(): OwnFacts {
        val boot = read(BOOTSTRAP)
        val days = if (boot == null) null else read(MY_ATTENDANCE)?.get("value")
        // Without a start answer nothing is known, and the screen says there is no connection.
        return OwnFacts(boot?.get("employee") as? String, boot?.let(Attendance::checkInSites), Attendance.ownDays(days), boot?.let { Attendance.clockOffset(it, now()) } ?: 0, online = boot != null)
    }

    fun team(): TeamFacts {
        val boot = read(BOOTSTRAP)
        val sites = boot?.let(Attendance::teamSites)
        // Each site's team for the shift the server names now; a site without a shift now has no sheet to mark.
        val teams = sites.orEmpty().associate { site ->
            site.name to site.shiftNow?.let { shift -> read(TEAM, mapOf("site" to site.name, "shift" to shift))?.let(Attendance::teamSheet) }
        }
        val records = if (boot == null) null else read(MY_RECORDS)?.get("value")
        if (boot != null) lastSync = android.os.SystemClock.elapsedRealtime()
        return TeamFacts(boot?.get("employee") as? String, sites, teams, Attendance.records(records), boot?.let { Attendance.clockOffset(it, now()) } ?: 0, online = boot != null, syncedAt = lastSync)
    }

    /** `face_identify` (P155): one capture of the team, with its attempt ID; a pick with [employee] and the session. */
    fun identify(site: String, photo: String, attemptId: String, employee: String?, sessionAttempts: List<String>): Identified =
        FaceIdentify.read(writer.call(FaceIdentify.METHOD, FaceIdentify.args(site, photo, attemptId, employee, sessionAttempts), UUID.randomUUID().toString()), picked = employee != null)

    /** `face_agreement`'s version (P155), or null. */
    fun agreement(): String? = read(FaceRegistration.AGREEMENT)?.get("version")?.toString()?.trim()?.takeIf { it.isNotEmpty() }

    /** `face_enrol` (P155): its request ID names the call, so a resend is the same registration. */
    fun enrol(args: Map<String, String?>): Enrolled = FaceRegistration.enrolled(writer.call(FaceRegistration.ENROL, args, args["request_id"] ?: UUID.randomUUID().toString()))

    /** `face_people` for each of [sites] (P155): every worker's face; null when one could not be read. */
    fun facePeople(sites: List<String>): Map<String, WorkerFace>? {
        val all = mutableMapOf<String, WorkerFace>()
        for (site in sites) all += read(FaceRegistration.PEOPLE, mapOf("site" to site))?.let { FaceRegistration.people(it["workers"]) } ?: return null
        return all
    }

    fun entry(name: String): EntryPage? = read(ENTRY, mapOf("name" to name))?.let(Attendance::entryPage)

    /** One save, and the refusal's `code` when the server gave one. */
    fun save(id: String, action: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, action, method, args) to codes.take(id)

    companion object {
        /**
         * The phone's last sync (T26). ponytail: a sync is `face_sync` with `complete: true` (P155); until the app calls
         * it (#218), the last full `bootstrap` answer stands for it. In memory only, so a restarted app without signal
         * counts as never synced and marks nobody (the safe side).
         */
        @Volatile
        private var lastSync: Long? = null

        private const val API = "erpnext_drive_integrations.custom_hr.api."
        const val BOOTSTRAP = API + "bootstrap"
        const val MY_ATTENDANCE = API + "my_attendance"
        const val TEAM = API + "team"
        const val MY_RECORDS = API + "my_records"
        const val ENTRY = API + "entry"

        /**
         * The fields that are lists in these answers; every other field stays text, so a remark that happens to
         * start with "[" is never read as a list (review, 30 Nov).
         */
        private val LISTS = setOf("check_in_sites", "sites", "workers", "value")

        /** A field as the connection read it: a JSON list or object as plain values, anything else as it is. */
        internal fun nested(value: String?): Any? {
            val text = value?.trim() ?: return null
            return try {
                when {
                    text.startsWith("[") -> settingsMap(JSONObject().put("x", JSONArray(text)))["x"]
                    text.startsWith("{") -> settingsMap(JSONObject(text))
                    else -> value
                }
            } catch (e: JSONException) {
                value
            }
        }
    }
}

/** The unsent attendance of the person signed in, with its request IDs; wiped at sign-out. In memory only. */
internal val ServerOwnDraft = AttendanceDraft()
internal val ServerTeamDraft = AttendanceDraft()

/** Sign-out, and a different person signing in: every unsent attendance request and its ID go. */
internal fun forgetAttendanceDrafts() {
    ServerOwnDraft.clear()
    ServerTeamDraft.clear()
    TestParts.forgetDrafts()
}

/** The screens' actions against the server: saves run off the main thread and answer on it. */
@Composable
private fun serverActions(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, senses: PhoneSenses, refresh: () -> Unit): AttendanceActions {
    val scope = rememberCoroutineScope()
    return AttendanceActions(
        sign = sign,
        save = { id, action, method, args, done ->
            // Leaving the screen while a save is on its way loses only the answer: the draft keeps the request ID,
            // so the next try is the same request and the server answers it once.
            scope.launch {
                val (result, code) = withContext(Dispatchers.IO) { server.save(id, action, method, args) }
                done(result, code)
            }
        },
        place = senses.place,
        photo = senses.photo,
        refresh = refresh,
        phoneSettings = senses.settings,
        identify = { site, photo, id, employee, attempts, done -> scope.launch { done(withContext(Dispatchers.IO) { server.identify(site, photo, id, employee, attempts) }) } },
    )
}

/** What a screen shows while the server is first asked. */
@Composable
private fun Reading(what: String) = Column(Modifier.fillMaxSize().padding(Look.Gap)) { Status(StatusKind.WAIT, "Reading $what from the server.") }

/** My attendance, from the server. */
@Composable
fun ServerAttendanceScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<OwnFacts?>(null) }
    LaunchedEffect(version) { facts = withContext(Dispatchers.IO) { server.own() } }
    val senses = rememberPhoneSenses()
    val actions = serverActions(server, sign, senses, refresh = { version++ })
    Box {
        when (val shown = facts) {
            null -> Reading("your attendance")
            else -> AttendanceScreen(shown, actions, onLeave, ServerOwnDraft, settings)
        }
        senses.Camera()
    }
}

/** My team's attendance, from the server. */
@Composable
fun ServerTeamScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, faces: TeamFaces?, projectManager: Boolean = false) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<TeamFacts?>(null) }
    LaunchedEffect(version) { facts = withContext(Dispatchers.IO) { server.team() } }
    val senses = rememberPhoneSenses()
    val actions = serverActions(server, sign, senses, refresh = { version++ })
    val scope = rememberCoroutineScope()
    val pages = EntryPages(
        entry = { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.entry(name) }) } },
        // ponytail: the photo is a GET download of an image, which the connection does not read yet; the page says
        // it cannot be shown. Read `entry_photo`'s bytes when supervisors need it on the phone (README, "Not yet").
        photo = { _, done -> done(null) },
    )
    var serverFaces by remember { mutableStateOf<Map<String, WorkerFace>?>(null) }
    val sites = facts?.sites.orEmpty().filter { it.supervisor || it.verifier }.map { it.name }
    val registrar = rememberRegistrar(server, sites) { serverFaces = it }
    LaunchedEffect(sites, version) { if (faces != null && sites.isNotEmpty()) registrar.people { serverFaces = it } }
    Box {
        when (val shown = facts) {
            null -> Reading("your team")
            // The workers' faces are the server's (`face_people`, P155) once read; the phone's own store until then.
            else -> TeamScreen(shown, actions, pages, onLeave, ServerTeamDraft, faces?.let { f ->
                val known = serverFaces
                TeamFaces(face = { known?.get(it) ?: f.face(it) }, handMarks = f.handMarks, handMarked = f.handMarked, registrar = registrar)
            }, projectManager = projectManager)
        }
        senses.Camera()
    }
}

/** The server's face registration for [sites] (P155); [onPeople] gets every fresh `face_people` answer too. */
@Composable
private fun rememberRegistrar(server: ServerAttendance, sites: List<String>, onPeople: (Map<String, WorkerFace>?) -> Unit = {}): FaceRegistrar {
    val scope = rememberCoroutineScope()
    return remember(server, sites) {
        FaceRegistrar(
            agreement = { done -> scope.launch { done(withContext(Dispatchers.IO) { server.agreement() }) } },
            enrol = { args, done -> scope.launch { done(withContext(Dispatchers.IO) { server.enrol(args) }) } },
            people = { done -> scope.launch { withContext(Dispatchers.IO) { server.facePeople(sites) }.also(onPeople).let(done) } },
        )
    }
}

/**
 * Face marking on this phone (rule 5): only when [allowed] (core `Access` gives the person face work) and the face
 * files are here; null otherwise. Each worker's face as the phone's face store has it (test mode: registered and
 * approved on this phone): a usable record is registered; a first registration that waits for the PM is not yet.
 */
@Composable
fun rememberTeamFaces(allowed: Boolean): TeamFaces? {
    val context = LocalContext.current
    return remember(allowed) {
        if (!allowed || !FaceKit.available(context)) null
        else {
            FaceKit.start(context)
            TeamFaces(face = { FaceKit.store.workerFace(it) }, handMarks = { FaceKit.store.handMarks(it) }, handMarked = { FaceKit.store.addPick(it) })
        }
    }
}

/**
 * Faces of the team under More (rule 5): HR and the admin have no team sheet of their own. The people are the workers
 * the app already has from the team calls (every site's sheet), never the person signed in. [server] null: nobody is
 * signed in (a test build), so there is no list.
 */
@Composable
fun FacesScreen(server: ServerAttendance?, everywhere: Boolean, onLeave: () -> Unit) {
    var people by remember { mutableStateOf<List<FaceWho>?>(null) }
    var online by remember { mutableStateOf(false) }
    var me by remember { mutableStateOf<String?>(null) }
    var sites by remember { mutableStateOf(emptyList<String>()) }
    LaunchedEffect(server) {
        val facts = server?.let { withContext(Dispatchers.IO) { it.team() } }
        online = facts?.online == true
        me = facts?.employee
        sites = facts?.sites.orEmpty().filter { everywhere || it.supervisor || it.verifier }.map { it.name }
        people = facts?.let { f -> Attendance.facePeople(f, everywhere).map { FaceWho(it.employee, it.employeeName) } }.orEmpty()
    }
    val registrar = server?.let { rememberRegistrar(it, sites) }
    val shown = people
    when {
        shown == null -> Reading("the workers")
        // TODO(#218 `face_people`): HR's list of every worker it may register, with `may_enrol`, once the call is there.
        shown.isEmpty() -> AttendancePage {
            TopBar(onBack = onLeave)
            Text("Faces of the team", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Notice(StatusKind.INFO, "Not available yet. The worker list comes from the server, and it is not on this phone yet.")
        }
        // Only HR and the admin remove a face (sir, #225, 1 Dec).
        else -> FaceRegister(shown, online, onBack = onLeave, me = me, mayDelete = everywhere, registrar = registrar, hrOrAdmin = everywhere)
    }
}
