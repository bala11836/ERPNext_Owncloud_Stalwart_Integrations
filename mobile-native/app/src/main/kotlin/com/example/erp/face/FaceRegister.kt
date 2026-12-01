package com.example.erp.face

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.Checkbox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.ui.Alignment
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import com.example.erp.app.FaceRegistrar
import com.example.erp.app.FaceWho
import com.example.erp.core.Enrolled
import com.example.erp.core.FacePicks
import com.example.erp.core.FaceRegistration
import com.example.erp.core.WorkerFace
import com.example.erp.app.TopBar
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Registering the faces of the people on the employee list (plan of 1 Dec 2026): the face trial's registration, its
 * re-registration rule, its delete with the two reasons and its approval cards, with the names taken from the list
 * instead of typed (the face record's label is the employee ID; the screen and the voice use the name).
 *
 * With the server ([registrar], P155) a registration goes to `face_enrol` and the site's project manager confirms it on
 * the server ([ServerFaceRegister]). **Test mode** (test builds without the server path only; cleanup 2.44, 2.52): the
 * registration is decided and kept on this phone. Registration needs a connection (MD, 30 Nov): with [online] false
 * it does not start, and says so in the MD's words.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FaceRegister(
    list: List<FaceWho>, online: Boolean, onBack: () -> Unit, me: String? = null, mayDelete: Boolean = false,
    /** The server's registration (P155); null: not wired here, so a test build registers on this phone (test mode). */
    registrar: FaceRegistrar? = null,
    hrOrAdmin: Boolean = mayDelete,
) {
    // Nobody registers their own face, HR and the admin included (sir, #225, 13:36): never on the list.
    val people = remember(list, me) { list.filter { me == null || Rules.key(it.employee) != Rules.key(me) } }
    val context = LocalContext.current
    if (!remember { FaceKit.available(context) }) {
        Column(Modifier.fillMaxSize().background(Color.White).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BackHandler { onBack() }
            TopBar(onBack = onBack)
            Text("Faces of the team", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            Text(FaceKit.NOT_HERE, fontSize = 16.sp, color = RED)
        }
        return
    }
    remember { FaceKit.start(context); true }
    if (registrar != null) {
        ServerFaceRegister(people, online, onBack, me, registrar, hrOrAdmin)
        return
    }
    // A real build registers through the server only (P155).
    if (!com.example.erp.app.BuildConfig.DEBUG) {
        Column(Modifier.fillMaxSize().background(Color.White).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BackHandler { onBack() }
            TopBar(onBack = onBack)
            Text("Faces of the team", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            Text(FaceRegistration.NEEDS_SERVER, fontSize = 16.sp, color = RED)
        }
        return
    }
    val store = FaceKit.store
    val voice = FaceKit.voice
    remember(people) {
        FaceKit.names = FaceKit.names + people.mapNotNull { p -> p.name?.let { p.employee to it } }
        voice.prepareNames(people.map { it.employee })
        people
    }
    val stored by store.people.collectAsState()
    val pending by store.pending.collectAsState()
    val failures by store.failures.collectAsState()
    val removedMarks by store.removed.collectAsState()
    val broken by store.broken.collectAsState()
    val state by FaceKit.status.collectAsState()
    val ready = FaceKit.ready(state) && broken == null
    var session by remember { mutableStateOf<Session?>(null) }
    var front by remember { mutableStateOf(false) } // a supervisor registers a worker with the rear camera
    var askDelete by remember { mutableStateOf<String?>(null) }
    var sayAsFor by remember { mutableStateOf<String?>(null) }
    var sayAs by remember { mutableStateOf("") }
    var offline by remember { mutableStateOf(false) }
    var noMaker by remember { mutableStateOf(false) }
    var blockedWhy by remember { mutableStateOf<String?>(null) }
    var confirmClear by remember { mutableStateOf(false) }
    fun name(label: String) = people.firstOrNull { Rules.key(it.employee) == Rules.key(label) }?.name ?: label
    fun named(text: String) = people.fold(text) { t, p -> if (p.name != null) t.replace(p.employee, p.name) else t }

    fun start(label: String) {
        if (!online) { offline = true; return } // registration is online only (MD, 30 Nov)
        // Every registration names who made it (P155): without the signed-in person's employee record, none is made.
        if (me.isNullOrBlank()) { noMaker = true; return }
        // Never one's own face; after a delete, only HR or the admin register the worker again (as `face_enrol` does).
        FaceRegistration.blocked(me, label, deletedBefore = store.removed.value.any { Rules.key(it.label) == Rules.key(label) }, hrOrAdmin = hrOrAdmin)?.let { blockedWhy = it; return }
        val e = FaceKit.engine ?: return
        // [me] registers: a first registration then waits for the PM, and [me] may not approve it (P155).
        session = Session(true, label, "Registration", if (front) "front" else "back", e, store, voice, registeredBy = me)
    }

    session?.let { s ->
        // As the camera of check-in: the live face never shows in a screenshot or the recent apps (MD, 30 Nov).
        Dialog(onDismissRequest = { s.cancel(); session = null }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
            key(s) {
                FaceCapture(s, front, onClose = { s.cancel(); session = null }, onAgain = { s.cancel(); start(s.label) }, failed = {}, card = { r ->
                    Text(if (r.ok) "✓" else "✗", fontSize = 64.sp, color = if (r.ok) GREEN else RED)
                    Text(named(r.title), fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (r.ok) GREEN else RED)
                    for (line in r.lines) Text(named(line), fontSize = 17.sp, color = Color.Black)
                    Text("TEST: registered on this phone only; wiped before production.", fontSize = 15.sp, color = Color.DarkGray)
                    Button(onClick = { s.cancel(); start(s.label) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
                    OutlinedButton(onClick = { s.cancel(); session = null }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Done", fontSize = 18.sp) }
                })
            }
        }
    }

    Column(Modifier.fillMaxSize().background(Color.White).verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        BackHandler { onBack() }
        TopBar(onBack = onBack)
        Text("Faces of the team", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.Black)
        Text("TEST: faces are registered on this phone only, locked with its key, and wiped before production. Registration through the server needs signal.", fontSize = 15.sp, color = Color.DarkGray)
        Text(state, fontSize = 16.sp, color = if (state.startsWith("Self-check passed")) GREEN else RED)
        broken?.let {
            Text("⚠ $it", fontSize = 16.sp, color = RED, fontWeight = FontWeight.Bold)
            // The only way out of a damaged face store, as in the trial: every face on this phone is deleted. Test
            // builds only (sir, #225, 1 Dec): a real build never deletes faces at will.
            if (!com.example.erp.app.BuildConfig.DEBUG) Unit
            else if (!confirmClear) TextButton(onClick = { confirmClear = true }) { Text("Delete all face data on this phone", fontSize = 16.sp, color = RED) }
            else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Delete every face on this phone?", fontSize = 16.sp, color = Color.Black)
                TextButton(onClick = { store.clear(); confirmClear = false }) { Text("Yes, delete", color = RED) }
                TextButton(onClick = { confirmClear = false }) { Text("No") }
            }
        }
        if (offline || !online) {
            // The MD's words for the popup (plan of 30 Nov, section 9).
            Text("Registration needs a connection to the server. Most sites have none: go where there is signal, or use a mobile hotspot, then tap Check again.", fontSize = 16.sp, color = RED)
        }
        blockedWhy?.let { Text(it, fontSize = 16.sp, color = RED) }
        if (noMaker || me.isNullOrBlank()) Text("Nobody can be registered from this phone: your sign-in has no employee record. Ask HR.", fontSize = 16.sp, color = RED)
        Text("Camera", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Color.Black)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !front, onClick = { front = false }, label = { Text("Back", fontSize = 16.sp) })
            FilterChip(selected = front, onClick = { front = true }, label = { Text("Front (selfie)", fontSize = 16.sp) })
        }
        if (pending.isNotEmpty()) {
            HorizontalDivider()
            Text("Waiting for the PM", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            Text("TEST: the project manager approves here until the PM's screens exist.", fontSize = 15.sp, color = Color.DarkGray)
        }
        for (r in pending) Card(Modifier.fillMaxWidth()) {
            val problem = broken ?: Rules.approvalProblem(r, stored, removedMarks, pending, failures, System.currentTimeMillis())
            var answer by remember(r) { mutableStateOf<String?>(null) }
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text((if (r.ownScore != null) "Re-registration of " else "New registration of ") + "${name(r.label)} · ${clock(r.made)}", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                r.ownScore?.let { s ->
                    Text(
                        if (s >= MATCH_AURA) "✓ Matches ${name(r.label)}'s current face: %.3f".format(s)
                        else "⚠ Does not fully match ${name(r.label)}'s current face (%.3f): check the person in person before approving".format(s),
                        fontSize = 15.sp, color = if (s >= MATCH_AURA) GREEN else RED,
                    )
                }
                r.failScore?.let { Text("Matches the ${r.fails} failed checks recorded for ${name(r.label)} (lowest %.3f)".format(it), fontSize = 15.sp) }
                r.lookAlike?.let { Text("⚠ Close to ${name(it)}'s face (%.3f): see both people in person and check their identity documents before approving".format(r.lookAlikeScore ?: 0.0), fontSize = 15.sp, color = RED) }
                (problem ?: answer)?.let { Text("✗ Cannot be approved: ${named(it)}", fontSize = 15.sp, color = RED, fontWeight = FontWeight.Bold) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    // Never one's own registration (P155): the person who registered it does not see the button.
                    // Only the worker's site PM confirms (sir, p155/roles-and-switch), in the Inbox once it exists; the
                    // phone's own card is test builds only (cleanup 2.44, 2.52).
                    if (com.example.erp.app.BuildConfig.DEBUG && Rules.mayApprove(r, me)) Button(onClick = { answer = store.approve(r); if (answer == null) voice.prepareNames(listOf(r.label)) }, enabled = problem == null) { Text("Approve as PM", fontSize = 16.sp) }
                    OutlinedButton(onClick = { store.reject(r) }, enabled = broken == null) { Text("Reject", fontSize = 16.sp) }
                }
            }
        }
        HorizontalDivider()
        val now = System.currentTimeMillis()
        for (p in people) {
            val record = Rules.merged(stored).firstOrNull { Rules.key(it.label) == Rules.key(p.employee) }
            val waiting = pending.any { Rules.key(it.label) == Rules.key(p.employee) }
            val shown = p.name ?: "You"
            val what = when {
                record == null && waiting -> "waiting for the PM"
                record == null -> "not registered"
                record.aura.isEmpty() -> "old registration: HR or the admin arrange a new one"
                Rules.mixed(record) -> "⚠ these registrations are not one face: HR or the admin look into it"
                else -> "registered since ${clock(record.made)}" + failedNote(p.employee, failures, now)
            }
            Text("$shown · $what", fontSize = 17.sp, color = if (record != null && (record.aura.isEmpty() || Rules.mixed(record))) RED else Color.Black)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (record == null) Button(onClick = { start(p.employee) }, enabled = ready && !waiting) { Text("Register", fontSize = 16.sp) }
                else {
                    Rules.reregisterHint(p.employee, failures, now)?.let { hint ->
                        val open = Rules.reregistrationOpen(Rules.recentFailures(p.employee, failures, now))
                        OutlinedButton(onClick = { start(p.employee) }, enabled = open && ready) { Text("Re-register", fontSize = 15.sp) }
                        Text(hint, fontSize = 14.sp, color = if (open) GREEN else Color.DarkGray)
                    }
                    // Removing a face: only HR and the admin, for "Employment ended" or "Wrong face found" (sir, #225, 1 Dec).
                    if (mayDelete) TextButton(onClick = { askDelete = p.employee }) { Text("Delete", fontSize = 16.sp) }
                }
                TextButton(onClick = { sayAsFor = p.employee; sayAs = voice.sayAs[p.employee] ?: "" }) { Text("Say it as", fontSize = 16.sp) }
            }
            if (sayAsFor == p.employee) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(value = sayAs, onValueChange = { sayAs = it.take(30) }, singleLine = true, label = { Text("Say it as (optional), e.g. Baalaa") }, modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { FaceKit.keepSayAs(p.employee, sayAs); voice.say("Recognised: ${p.employee}") }) { Text("Hear the name", fontSize = 15.sp) }
                    TextButton(onClick = { FaceKit.keepSayAs(p.employee, sayAs); sayAsFor = null }) { Text("Keep", fontSize = 15.sp) }
                }
            }
            if (mayDelete && askDelete == p.employee) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Delete $shown's face? Why? (To change a face, use re-registration after failed checks.)", fontSize = 16.sp, color = Color.Black)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (why in DELETE_REASONS) Button(onClick = { store.remove(p.employee, why); FaceKit.keepSayAs(p.employee, "", prepare = false); askDelete = null }, enabled = broken == null) { Text(why, fontSize = 15.sp) }
                    OutlinedButton(onClick = { askDelete = null }) { Text("Do not delete", fontSize = 15.sp) }
                }
            }
            HorizontalDivider()
        }
        if (people.isEmpty()) Text("Nobody is on the list to register.", fontSize = 16.sp, color = Color.Black)
    }
}

private fun clock(t: Long): String = SimpleDateFormat("d MMM HH:mm", Locale.UK).format(Date(t))

/**
 * Registering faces through the server (P155; core `FaceRegistration` R1-R9): the live face and its photo are taken
 * here, `face_enrol` registers them with the worker's ticked consent and a request ID, and each worker's state comes
 * from `face_people`. The project manager confirms on the server (their screen comes with the Inbox). Nothing is
 * decided or kept on this phone. Nobody registers their own face; without a connection nothing is registered.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ServerFaceRegister(people: List<FaceWho>, online: Boolean, onBack: () -> Unit, me: String?, registrar: FaceRegistrar, hrOrAdmin: Boolean) {
    val store = FaceKit.store
    val voice = FaceKit.voice
    val state by FaceKit.status.collectAsState()
    val ready = FaceKit.ready(state)
    var version by remember { mutableStateOf<String?>(null) }
    var loaded by remember { mutableStateOf(false) }
    var faces by remember { mutableStateOf<Map<String, WorkerFace>?>(null) }
    var consent by remember { mutableStateOf(false) }
    var session by remember { mutableStateOf<Session?>(null) }
    var front by remember { mutableStateOf(false) }
    val said = remember { mutableStateMapOf<String, String>() }
    // One request ID per worker until the server answered it (R4: a resend is the same registration).
    val ids = remember { mutableMapOf<String, String>() }
    fun reload() = registrar.people { faces = it }
    LaunchedEffect(registrar) {
        registrar.agreement { version = it; loaded = true }
        reload()
    }
    fun start(label: String) {
        FaceRegistration.blocked(me, label, deletedBefore = false, hrOrAdmin = hrOrAdmin)?.let { said[label] = it; return }
        if (!online) { said[label] = FaceRegistration.NEEDS_SERVER; return }
        val e = FaceKit.engine ?: return
        session = Session(true, label, "Registration", if (front) "front" else "back", e, store, voice, registeredBy = me, forServer = true)
    }
    session?.let { s ->
        Dialog(onDismissRequest = { s.cancel(); session = null }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
            key(s) {
                var answer by remember { mutableStateOf<String?>(null) }
                FaceCapture(s, front, onClose = { s.cancel(); session = null }, onAgain = { s.cancel(); start(s.label) }, failed = {}, card = { r ->
                    val photo = s.photo
                    LaunchedEffect(r) {
                        val v = version
                        if (!r.ok || photo == null || v == null || answer != null) return@LaunchedEffect
                        answer = "Sending."
                        val id = ids.getOrPut(s.label) { java.util.UUID.randomUUID().toString() }
                        registrar.enrol(FaceRegistration.enrolArgs(s.label, photo, v, id, s.liveActions, s.live == true)) { e ->
                            answer = when (e) {
                                is Enrolled.Waiting -> { ids.remove(s.label); reload(); FaceRegistration.SENT }
                                is Enrolled.Refused -> { ids.remove(s.label); e.sentence }
                                Enrolled.NoConnection -> FaceRegistration.NEEDS_SERVER
                            }
                            said[s.label] = answer!!
                        }
                    }
                    val good = r.ok && answer == FaceRegistration.SENT
                    Text(if (good) "✓" else if (r.ok) "…" else "✗", fontSize = 64.sp, color = if (good) GREEN else if (r.ok) Color.Black else RED)
                    Text(if (r.ok) (answer ?: "Sending.") else r.title, fontSize = 24.sp, fontWeight = FontWeight.Bold, color = if (good) GREEN else Color.Black)
                    if (!r.ok) for (line in r.lines) Text(line, fontSize = 17.sp, color = Color.Black)
                    Button(onClick = { s.cancel(); start(s.label) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
                    OutlinedButton(onClick = { s.cancel(); session = null }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Done", fontSize = 18.sp) }
                })
            }
        }
    }
    Column(Modifier.fillMaxSize().background(Color.White).verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        BackHandler { onBack() }
        TopBar(onBack = onBack)
        Text("Faces of the team", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.Black)
        if (!online) Text(FaceRegistration.NEEDS_SERVER, fontSize = 16.sp, color = RED)
        if (me.isNullOrBlank()) Text(FaceRegistration.NO_RECORD, fontSize = 16.sp, color = RED)
        if (loaded && version == null) Text("The face agreement could not be loaded. " + FaceRegistration.NEEDS_SERVER, fontSize = 16.sp, color = RED)
        Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = Alignment.CenterVertically) {
            Checkbox(checked = consent, onCheckedChange = { consent = it })
            Text("The worker accepted the face agreement" + version?.let { " (version $it)" }.orEmpty() + ", and I checked their identity document.", fontSize = 16.sp, color = Color.Black)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !front, onClick = { front = false }, label = { Text("Back camera", fontSize = 16.sp) })
            FilterChip(selected = front, onClick = { front = true }, label = { Text("Front (selfie)", fontSize = 16.sp) })
        }
        HorizontalDivider()
        for (p in people) {
            val face = faces?.get(p.employee)
            val what = when (face) {
                WorkerFace.REGISTERED -> "registered"
                WorkerFace.WAITING_FOR_PM -> FacePicks.WAITING_FOR_PM_WORDS
                WorkerFace.NOT_REGISTERED -> "not registered"
                null -> if (faces == null) "the server's state is not loaded" else "not registered"
            }
            Text("${p.name ?: p.employee} · $what", fontSize = 17.sp, color = Color.Black)
            val blocked = FaceRegistration.blocked(me, p.employee, deletedBefore = false, hrOrAdmin = hrOrAdmin)
            if (face != WorkerFace.REGISTERED && blocked == null)
                Button(onClick = { start(p.employee) }, enabled = ready && online && consent && version != null) { Text("Register", fontSize = 16.sp) }
            (said[p.employee] ?: blocked)?.let { Text(it, fontSize = 15.sp, color = Color.DarkGray) }
            HorizontalDivider()
        }
        if (people.isEmpty()) Text("Nobody is on the list to register.", fontSize = 16.sp, color = Color.Black)
    }
}
