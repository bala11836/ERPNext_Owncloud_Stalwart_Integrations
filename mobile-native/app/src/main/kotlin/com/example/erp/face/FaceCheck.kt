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
import com.example.erp.app.FaceShot
import com.example.erp.app.FaceVerdict
import com.example.erp.app.FaceWho
import com.example.erp.app.SettingsInUse
import com.example.erp.core.FaceDecision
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
 * Test mode (MD, 1 Dec, question 2 = b; cleanup 2.44): the faces registered on this phone decide; nothing reaches the
 * project manager yet (the screen says so), and the weekly watch is shown here.
 */
@Composable
fun FaceCheck(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, face: Boolean, onDone: (FaceShot?) -> Unit) {
    val context = LocalContext.current
    remember { FaceKit.start(context); true }
    val state by FaceKit.status.collectAsState()
    val broken = FaceKit.store.broken.collectAsState().value
    BackHandler { onDone(null) }
    if (!FaceKit.ready(state) || broken != null) {
        Column(Modifier.fillMaxSize().background(Color.White).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val starting = state == "Loading the face models"
            Text(if (starting) "Getting the face check ready" else "The face check cannot run on this phone", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            if (!starting) Text("Mark by hand for now, and tell the person who looks after the app.", fontSize = 17.sp, color = Color.Black)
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
        val check = rememberCheck(s, selfie, who, people, face)
        FaceCapture(
            s, selfie, onClose = { s.cancel(); onDone(null) }, onAgain = { s.cancel(); session = newSession() }, failed = {},
            card = { _ -> FaceCard(check, people, face, onAgain = { s.cancel(); session = newSession() }, onDone = onDone) },
            outcome = check.good, outcomeText = check.headline,
        )
    }
}

/** What one finished capture means, decided once, and the supervisor's pick when the phone did not recognise anyone. */
private class Check(val own: Boolean) {
    var live by mutableStateOf(false)
    var photo: String? = null
    var picked by mutableStateOf<String?>(null)
    var decision by mutableStateOf<FaceDecision?>(null)
    var watch by mutableStateOf(false)
    var note by mutableStateOf<String?>(null)
    var notSure = false
    var finished by mutableStateOf(false)
    var good by mutableStateOf<Boolean?>(null)
    var headline by mutableStateOf<String?>(null)
}

private val ACCEPTED = setOf(FaceOutcome.ACCEPTED, FaceOutcome.ACCEPTED_FAILED_ATTEMPT, FaceOutcome.NOT_REGISTERED_BY_HAND, FaceOutcome.BLOCKED_BY_HAND)

@Composable
private fun rememberCheck(s: Session, selfie: Boolean, who: FaceWho?, people: List<FaceWho>, face: Boolean): Check {
    val check = remember(s) { Check(own = selfie && who != null) }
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
            check.good = false
            check.headline = if (check.notSure) "Not sure who this is" else "Not recognised"
            FaceKit.voice.say(if (check.notSure) "I am not sure who this is. Please pick the name." else "Not recognised. Please pick the name.")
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
            val d = FacePicks.decide(
                live = true, recognised = recognised, picked = target, own = check.own, score = person?.let { Rules.score(template, it) },
                picks = person?.let { FacePicks.picksSince(times, it.made, now) } ?: 0, limit = settings.facePickLimit, floor = REREG_FLOOR,
            )
            // Kept before anything is accepted: a pick that cannot be kept is not accepted (the store fails closed).
            if (d.pick && !store.addPick(target)) {
                check.note = store.broken.value ?: "The picked name could not be kept."
                check.decision = FaceDecision(FaceOutcome.TAKE_AGAIN, false, false, "Nothing was accepted.")
            } else {
                if (d.failedAttempt) check.note = store.addFailure(target, template).takeIf { it.startsWith("Not recorded") }
                if (d.pick) check.watch = FacePicks.watchAlert(store.picks.value.map { it.at }, people.size.coerceAtLeast(1), now, settings.faceWatchPercent)
                check.decision = d
            }
        }
        val d = check.decision!!
        val shown = name(target)
        check.good = d.outcome in ACCEPTED
        check.headline = when (d.outcome) {
            FaceOutcome.ACCEPTED -> if (check.own || shown == null) "Recognised" else "Recognised: $shown"
            FaceOutcome.ACCEPTED_FAILED_ATTEMPT -> if (check.own) "Sent" else "Accepted: ${shown ?: "this worker"}"
            FaceOutcome.NOT_REGISTERED_BY_HAND, FaceOutcome.BLOCKED_BY_HAND -> if (check.own) "Sent for the server's check" else "Mark ${shown ?: "this worker"} by hand"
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
private fun FaceCard(check: Check, people: List<FaceWho>, face: Boolean, onAgain: () -> Unit, onDone: (FaceShot?) -> Unit) {
    val d = check.decision
    val good = check.good == true
    Text(if (good) "✓" else "✗", fontSize = 64.sp, color = if (good) GREEN else RED)
    Text(check.headline ?: "Checking", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (good) GREEN else if (check.good == false) RED else Color.Black)
    val toPm = d != null && (d.outcome == FaceOutcome.TO_PM || d.outcome == FaceOutcome.TO_PM_AND_HR || d.outcome == FaceOutcome.BLOCKED_BY_HAND ||
        (d.outcome == FaceOutcome.NOT_REGISTERED_BY_HAND && !check.own))
    // In test mode nothing reaches the project manager: said with the words, so nobody believes it was sent.
    val words = d?.words?.let { if (toPm) "$it TEST: nothing reaches the project manager from this phone yet." else it }
    when {
        !check.live -> Text("No good live face was seen. Take it again.", fontSize = 17.sp, color = Color.Black)
        !face -> Text("The photo goes with the save.", fontSize = 17.sp, color = Color.Black)
        check.picked == null -> {
            // Marking by face, not recognised: the supervisor knows the worker and picks the name (MD, 30 Nov).
            Text("Take it again, or pick the worker's name. The phone then checks the photo against that worker.", fontSize = 17.sp, color = Color.Black)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (p in people) OutlinedButton(onClick = { check.picked = p.employee }) { Text(p.name ?: p.employee, fontSize = 16.sp) }
            }
        }
        words != null -> Text(words, fontSize = 17.sp, color = Color.Black)
    }
    check.note?.let { Text("⚠ $it", fontSize = 15.sp, color = RED) }
    if (check.watch) Text("⚠ Many names were picked by hand this week. HR, the project manager and the admin must be told. TEST: no alert is sent from this phone yet.", fontSize = 15.sp, color = RED)
    val photo = check.photo
    val answer: FaceShot? = when {
        !check.live || photo == null -> null
        !face -> FaceShot(photo)
        d == null || check.picked == null || words == null -> null
        else -> FaceShot(photo, FaceVerdict(good, check.picked, words, toPm))
    }
    if (answer != null && (good || d?.outcome == FaceOutcome.TO_PM || d?.outcome == FaceOutcome.TO_PM_AND_HR)) {
        Button(onClick = { onDone(answer) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text(if (good) "Use this" else "Done", fontSize = 18.sp) }
    }
    OutlinedButton(onClick = onAgain, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
    OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
}
