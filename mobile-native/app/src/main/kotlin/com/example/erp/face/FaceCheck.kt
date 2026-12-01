package com.example.erp.face

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import com.example.erp.app.CaptureRun
import com.example.erp.app.FaceShot
import com.example.erp.app.FaceVerdict
import com.example.erp.app.FaceWho
import com.example.erp.app.SettingsInUse
import com.example.erp.core.FaceDecision
import com.example.erp.core.FaceMark
import com.example.erp.core.FaceOutcome
import com.example.erp.core.FacePicks

/**
 * The face trial's capture screen inside check-in and team marking (MD, 1 Dec 2026: live, like the trial, no "take a
 * photo" button). The ring, the steps, the voice and the light are the trial's own ([FaceCapture], [Session]); what a
 * result means here follows the MD's rules for picks and one's own check-in (`core` `FacePicks`, path table K1-K12
 * and M1-M6, session log entry 449):
 * - [who] with [selfie]: one's own check-in, checked against oneself;
 * - [who] without [selfie]: the worker the supervisor opened, a pick unless the phone recognises that worker;
 * - [who] null with [candidates]: marking by face; recognised, or the supervisor picks a name, which is then checked;
 * - [face] false: a photo only (a correction's selfie): a live face is enough.
 *
 * Team marking is always by face (P155): every live capture that does not recognise the person is a failed check of
 * the capture session [run]; the names to pick (and any hand mark) appear only once the session has
 * `failed_checks_mark_by_hand` of them. "Again" keeps the session; a recognition ends its run of failed checks.
 *
 * Test mode (MD, 1 Dec, question 2 = b; cleanup 2.44): the faces registered on this phone decide; nothing reaches the
 * project manager yet (the screen says so).
 */
@Composable
fun FaceCheck(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, face: Boolean, run: CaptureRun?, onDone: (FaceShot?) -> Unit) {
    val context = LocalContext.current
    remember { FaceKit.start(context); true }
    val state by FaceKit.status.collectAsState()
    val broken = FaceKit.store.broken.collectAsState().value
    BackHandler { onDone(null) }
    if (!FaceKit.ready(state) || broken != null) {
        Column(Modifier.fillMaxSize().background(Color.White).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val starting = state == "Loading the face models"
            Text(if (starting) "Getting the face check ready" else "The face check cannot run on this phone", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            if (!starting) Text("Nobody can be marked by face on this phone now. Tell the person who looks after the app.", fontSize = 17.sp, color = Color.Black)
            Text(broken ?: state, fontSize = 15.sp, color = if (starting) Color.Black else RED)
            OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
        }
        return
    }
    val people = (listOfNotNull(who) + candidates).distinctBy { it.employee }
    remember(people) {
        // The voice says these people's names, never their IDs (plan of 1 Dec).
        FaceKit.names = FaceKit.names + people.mapNotNull { p -> p.name?.let { p.employee to it } }
        FaceKit.voice.prepareNames(people.map { it.employee })
        people
    }
    val tag = when {
        !face -> "Photo"
        selfie && who != null -> "My check-in"
        else -> "My team"
    }
    // speakResult false: the result is said here, by the rules below. record false: no attempts record (the face
    // points and every person's score) outside the trial's own page (second review, 1 Dec).
    fun newSession() = Session(false, "", tag, if (selfie) "front" else "back", FaceKit.engine!!, FaceKit.store, FaceKit.voice, speakResult = false, record = false)
    var session by remember { mutableStateOf(newSession()) }
    key(session) {
        val s = session
        val check = rememberCheck(s, selfie, who, people, face, run)
        FaceCapture(
            s, selfie, onClose = { s.cancel(); onDone(null) }, onAgain = { s.cancel(); session = newSession() }, failed = {},
            card = { _ -> FaceCard(check, people, face, run, onAgain = { s.cancel(); session = newSession() }, onDone = onDone) },
            outcome = check.good, outcomeText = check.headline,
        )
    }
}

/** What one finished capture means, decided once, and the supervisor's pick when the phone did not recognise anyone. */
private class Check(val own: Boolean, val byName: Boolean) {
    /** This capture's attempt ID: a failed check is counted once by it (P155). */
    val attempt: String = java.util.UUID.randomUUID().toString() // 36 of A-Z a-z 0-9 -: within the server's 16 to 80
    var reregister by mutableStateOf(false)
    var live by mutableStateOf(false)
    var photo: String? = null
    var picked by mutableStateOf<String?>(null)
    var decision by mutableStateOf<FaceDecision?>(null)
    var note by mutableStateOf<String?>(null)
    var notSure = false
    var finished by mutableStateOf(false)
    var good by mutableStateOf<Boolean?>(null)
    var headline by mutableStateOf<String?>(null)
}

private val ACCEPTED = setOf(FaceOutcome.ACCEPTED, FaceOutcome.ACCEPTED_FAILED_ATTEMPT, FaceOutcome.HAND_MARK, FaceOutcome.BLOCKED_BY_HAND)

@Composable
private fun rememberCheck(s: Session, selfie: Boolean, who: FaceWho?, people: List<FaceWho>, face: Boolean, run: CaptureRun?): Check {
    val check = remember(s) { Check(own = selfie && who != null, byName = who == null) }
    val ui by s.ui.collectAsState()
    val result = ui.result
    fun name(label: String) = people.firstOrNull { Rules.key(it.employee) == Rules.key(label) }?.name
    LaunchedEffect(result) {
        val r = result ?: return@LaunchedEffect
        // A session that ended in an error is never a live face (second review, 1 Dec).
        check.live = s.live == true && s.template != null && !s.failed && s.photo != null && !r.title.startsWith("Error:")
        check.photo = s.photo
        check.notSure = r.title.startsWith("Not sure")
        check.finished = true
        if (!check.live) {
            check.good = false
            check.headline = "Take it again"
            // The trial's spoken result, except a title that carries a label (second review, 1 Dec).
            if (listOf("Recognised", "Not sure", "Already", "Wrong").none { r.title.startsWith(it) }) FaceKit.voice.say(r.title)
            return@LaunchedEffect
        }
        if (!face) {
            check.good = true
            check.headline = "Live face"
            return@LaunchedEffect
        }
        val recognised = s.check?.takeIf { it.recognised }?.scores?.firstOrNull()?.first?.label
        check.picked = who?.employee ?: recognised
        if (check.picked == null) {
            // Marking by face, nobody recognised: a failed check of this session (P155). The names come only after enough.
            run?.let { it.session = it.session.failed(check.attempt) }
            val open = run?.session?.handMarkOpen(SettingsInUse.now.failedChecksMarkByHand) == true
            check.good = false
            check.headline = if (check.notSure) "Not sure who this is" else "Not recognised"
            FaceKit.voice.say(if (open) "Not recognised. Please pick the name." else "Not recognised. Please take it again.")
        }
    }
    val target = check.picked
    LaunchedEffect(target, check.finished) {
        if (!check.finished || !check.live || !face || target == null || check.decision != null) return@LaunchedEffect
        val store = FaceKit.store
        val template = s.template ?: return@LaunchedEffect
        val now = System.currentTimeMillis()
        val recognised = s.check?.takeIf { it.recognised }?.scores?.firstOrNull()?.first?.label
        val person = Rules.merged(store.people.value).firstOrNull { Rules.key(it.label) == Rules.key(target) }?.takeIf { Rules.usable(it) }
        val times = store.picks.value.filter { Rules.key(it.label) == Rules.key(target) }.map { it.at }
        val settings = SettingsInUse.now
        // K12: the phone's clock is before a recorded time: nothing is accepted until it is set right.
        if (!check.own && FacePicks.clockSetBack(times, person?.made ?: 0L, now)) {
            check.decision = FaceDecision(FaceOutcome.TAKE_AGAIN, false, false, "The phone's date and time are earlier than a saved check. Set the date and time right, then take it again.")
        } else {
            // The session with this capture as a failed check, kept only when the rules say it is one. Without a
            // session hand marking stays closed.
            val withThis = run?.session?.failed(check.attempt)
            val d = FacePicks.decide(
                live = true, recognised = recognised, picked = target, own = check.own, score = person?.let { Rules.score(template, it) },
                picks = person?.let { FacePicks.picksSince(times, it.made, now) } ?: 0, limit = settings.picksBeforeBlock, floor = REREG_FLOOR,
                failedChecks = withThis?.failedAttempts?.size ?: 0, after = settings.failedChecksMarkByHand,
            )
            if (run != null && withThis != null) {
                if (d.failedCheck) run.session = withThis
                if (d.outcome == FaceOutcome.ACCEPTED) run.session = run.session.recognised()
            }
            // Kept before anything is accepted: a pick that cannot be kept is not accepted (the store fails closed).
            if (d.pick && !store.addPick(target)) {
                check.note = store.broken.value ?: "The picked name could not be kept."
                check.decision = FaceDecision(FaceOutcome.TAKE_AGAIN, false, false, "Nothing was accepted.")
            } else {
                if (d.failedAttempt) check.note = store.addFailure(target, template).takeIf { it.startsWith("Not recorded") }
                // K15: the worker's hand marks (their picks) in a rolling 7 days open re-registration.
                if (d.handMark) check.reregister = FacePicks.reregistrationDue(store.picks.value.filter { Rules.key(it.label) == Rules.key(target) }.map { it.at }, now, settings.handMarksBeforeReregistration)
                check.decision = d
            }
        }
        val d = check.decision!!
        val shown = name(target)
        check.good = d.outcome in ACCEPTED || (check.own && d.outcome == FaceOutcome.NOT_REGISTERED)
        check.headline = when (d.outcome) {
            FaceOutcome.ACCEPTED -> if (check.own || shown == null) "Recognised" else "Recognised: $shown"
            FaceOutcome.ACCEPTED_FAILED_ATTEMPT -> "Sent"
            FaceOutcome.HAND_MARK, FaceOutcome.BLOCKED_BY_HAND -> "Marked by hand: ${shown ?: "this worker"}"
            FaceOutcome.NOT_REGISTERED -> if (check.own) "Sent for the server's check" else "Not registered"
            FaceOutcome.FAILED_CHECK -> "Not recognised"
            FaceOutcome.TO_PM, FaceOutcome.TO_PM_AND_HR -> "Not accepted"
            FaceOutcome.TAKE_AGAIN -> "Take it again"
        }
        // Said aloud: one's own name only through the person's own label; never an ID or another person's name.
        FaceKit.voice.say(if (d.outcome == FaceOutcome.ACCEPTED && shown != null) "Recognised: $target" else if (d.outcome == FaceOutcome.ACCEPTED) "Recognised. Thank you." else d.words)
    }
    return check
}

/** What a finished capture means, said on the trial's result card, with the one way on. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FaceCard(check: Check, people: List<FaceWho>, face: Boolean, run: CaptureRun?, onAgain: () -> Unit, onDone: (FaceShot?) -> Unit) {
    val d = check.decision
    val good = check.good == true
    Text(if (good) "✓" else "✗", fontSize = 64.sp, color = if (good) GREEN else RED)
    Text(check.headline ?: "Checking", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (good) GREEN else if (check.good == false) RED else Color.Black)
    val toPm = d != null && (d.outcome == FaceOutcome.TO_PM || d.outcome == FaceOutcome.TO_PM_AND_HR || d.handMark)
    // In test mode nothing reaches the project manager: said with the words, so nobody believes it was sent.
    val words = d?.words?.let { if (toPm) "$it TEST: nothing reaches the project manager from this phone yet." else it }
    when {
        !check.live -> Text("No good live face was seen. Take it again.", fontSize = 17.sp, color = Color.Black)
        !face -> Text("The photo goes with the save.", fontSize = 17.sp, color = Color.Black)
        check.picked == null -> {
            val after = SettingsInUse.now.failedChecksMarkByHand
            val failed = run?.session?.failedAttempts?.size ?: 0
            if (run?.session?.handMarkOpen(after) == true) {
                // After the failed checks of this session (P155 (b)): the supervisor picks the name, the phone checks the
                // photo against that worker, and an accepted pick is a hand mark that waits for the project manager.
                Text("Pick the worker's name. The phone checks the photo against that worker. A pick is a mark by hand and waits for the project manager.", fontSize = 17.sp, color = Color.Black)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (p in people) OutlinedButton(onClick = { check.picked = p.employee }, modifier = Modifier.height(56.dp)) { Text(p.name ?: p.employee, fontSize = 16.sp) }
                }
            } else Text("Take it again. Picking a name opens after $after failed checks of one person ($failed so far).", fontSize = 17.sp, color = Color.Black)
        }
        words != null -> Text(words, fontSize = 17.sp, color = Color.Black)
    }
    check.note?.let { Text("⚠ $it", fontSize = 15.sp, color = RED) }
    if (check.reregister) Text("⚠ This worker has had ${SettingsInUse.now.handMarksBeforeReregistration} or more hand marks in 7 days: the face must be registered again.", fontSize = 15.sp, color = RED)
    val photo = check.photo
    val answer: FaceShot? = when {
        !check.live || photo == null -> null
        !face -> FaceShot(photo)
        d == null || check.picked == null || words == null -> null
        // How the worker was chosen goes with the save (T5); a hand mark carries the session's failed attempt IDs.
        else -> FaceShot(photo, FaceVerdict(good, check.picked, words, toPm, mark = when {
            check.own || !good -> null
            d.handMark -> FaceMark(if (check.byName) FaceMark.PICKED else FaceMark.BY_HAND, sessionAttempts = run?.session?.failedAttempts.orEmpty())
            else -> FaceMark(FaceMark.MATCHED, attemptId = check.attempt)
        }))
    }
    if (answer != null && (good || d?.outcome == FaceOutcome.TO_PM || d?.outcome == FaceOutcome.TO_PM_AND_HR)) {
        Button(onClick = { onDone(answer) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text(if (good) "Use this" else "Done", fontSize = 18.sp) }
    }
    OutlinedButton(onClick = onAgain, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
    OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
}
