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
import androidx.compose.runtime.Composable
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
import com.example.erp.app.FaceWho
import com.example.erp.app.TopBar
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Registering the faces of the people on the employee list (plan of 1 Dec 2026): the face trial's registration, its
 * re-registration rule, its delete with the two reasons and its approval cards, with the names taken from the list
 * instead of typed (the face record's label is the employee ID; the screen and the voice use the name).
 *
 * **Test mode** (MD, 1 Dec, question 2 = b; cleanup 2.44): the registration is decided and kept on this phone, and the
 * project manager's approval is on this phone, until sir's registration call and the PM's screens exist. Registration
 * needs a connection (MD, 30 Nov): with [online] false it does not start, and says so in the MD's words.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FaceRegister(list: List<FaceWho>, online: Boolean, onBack: () -> Unit, me: String? = null, mayDelete: Boolean = false) {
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
    var confirmClear by remember { mutableStateOf(false) }
    fun name(label: String) = people.firstOrNull { Rules.key(it.employee) == Rules.key(label) }?.name ?: label
    fun named(text: String) = people.fold(text) { t, p -> if (p.name != null) t.replace(p.employee, p.name) else t }

    fun start(label: String) {
        if (!online) { offline = true; return } // registration is online only (MD, 30 Nov)
        // Every registration names who made it (P155): without the signed-in person's employee record, none is made.
        if (me.isNullOrBlank()) { noMaker = true; return }
        if (Rules.key(label) == Rules.key(me)) return // never one's own face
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
        Text("TEST: faces are registered and approved on this phone, locked with its key, and wiped before production.", fontSize = 15.sp, color = Color.DarkGray)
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
                record.aura.isEmpty() -> "old registration: delete and register again"
                Rules.mixed(record) -> "⚠ these registrations are not one face: delete and register again"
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
