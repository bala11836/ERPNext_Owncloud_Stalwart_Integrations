package com.example.erp.app

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.example.erp.core.Outcome
import com.example.erp.core.Reply
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Saver
import com.example.erp.core.SignupChecks
import com.example.erp.core.SignupDecision
import com.example.erp.core.SignupItem
import com.example.erp.core.SignupSaid
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The phone sign-up's requests in a real build, for the project manager and the admin (P82; core `SignupChecks`, path
 * table SC1-SC13): `detail` read as the person (GET), and `confirm_identity`, `approve` and `refuse` through the
 * Saver with one request ID kept in memory for Try again ([InboxIds]).
 */
class ServerSignups(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /** SC2: null when it could not be read (no connection, refused, damaged), or when the answer is about another request than [name]. */
    fun detail(name: String): SignupItem? {
        val reply = reader.call(SignupChecks.DETAIL, mapOf("name" to name), UUID.randomUUID().toString())
        val fields = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields ?: return null
        return SignupChecks.item(fields.mapValues { (key, value) -> if (key == "actions") ServerAttendance.nested(value) else value })?.takeIf { it.name == name }
    }

    /** SC7 to SC12: one decision, and what it means. */
    fun decide(decision: SignupDecision, id: String, args: Map<String, String?>): SignupSaid {
        val result = saver.save(id, "${decision.word} (phone sign-up)", decision.method, args)
        val saved = result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY
        return SignupChecks.said(decision, result.outcome, if (saved) result.fields["code"] else codes.take(id), result.sentence)
    }
}

/**
 * A sign-up request's page from the Inbox: who asked (name, mail, mobile, the photo for the project manager), and
 * exactly the server's decisions, each signed with the fingerprint. The check code is typed from the person's phone,
 * never shown here (the server never sends it).
 */
@Composable
fun SignupCheckPage(server: ServerSignups, row: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit, above: @Composable () -> Unit = {}) {
    val scope = rememberCoroutineScope()
    var readAgain by remember(row.mark) { mutableIntStateOf(0) }
    var loaded by remember(row.mark) { mutableStateOf(false) }
    var item by remember(row.mark) { mutableStateOf<SignupItem?>(null) }
    // In memory only, like everything a person types.
    var code by remember(row.mark) { mutableStateOf("") }
    var document by remember(row.mark) { mutableStateOf<String?>(null) }
    var listSeen by remember(row.mark) { mutableStateOf(false) }
    var reason by remember(row.mark) { mutableStateOf("") }
    var busy by remember(row.mark) { mutableStateOf(false) }
    var trouble by remember(row.mark) { mutableStateOf<String?>(null) }
    var said by remember(row.mark) { mutableStateOf<Pair<SignupDecision, SignupSaid>?>(null) }
    val shown = remember(row.mark) { java.util.concurrent.atomic.AtomicBoolean(true) }
    DisposableEffect(row.mark) { onDispose { shown.set(false) } }
    val back = { if (!busy) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(row.mark, readAgain) {
        loaded = false
        item = withContext(Dispatchers.IO) { server.detail(row.name) }
        loaded = true
    }

    fun decide(decision: SignupDecision) {
        val now = item ?: return
        if (busy) return
        SignupChecks.problem(decision, code, document, listSeen, reason)?.let { trouble = it; return }
        trouble = null
        busy = true
        sign(SignupChecks.question(decision, now, document)) { signed, why ->
            if (!shown.get()) return@sign
            if (!signed) {
                busy = false
                trouble = why
                return@sign
            }
            val key = SignupChecks.idKey(decision, now, code, document, reason)
            val id = InboxIds.of(key)
            val args = SignupChecks.args(decision, now, code, document, reason, id)
            scope.launch {
                try {
                    val answer = withContext(Dispatchers.IO) { server.decide(decision, id, args) }
                    if (!answer.keepId) InboxIds.forget(key)
                    said = decision to answer
                    if (answer.done) onDecided()
                } finally {
                    busy = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text(SignupChecks.heading(row), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val now = item
            val answer = said
            when {
                answer != null -> {
                    val (decision, words) = answer
                    if (words.done) Notice(StatusKind.OK, words.sentence) else RefusalNotice(words.sentence)
                    if (words.keepId) MainButton("Try again", { said = null; decide(decision) })
                    if (words.reread && !words.done) MainButton("Read it again", { said = null; readAgain++ })
                    OutlineButton("Back to the list", back)
                }
                !loaded -> Status(StatusKind.WAIT, "Reading the request.")
                now == null -> {
                    // b42: read again by itself; the quiet "Try again" once the tries slowed down.
                    AutoRecover(true) { readAgain++ }
                    Notice(StatusKind.NONE, "This could not be read: no connection, or it no longer waits for you.")
                    QuietRetry { readAgain++ }

                    OutlineButton("Back to the list", back)
                }
                else -> {
                    Text(now.personName, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                    Panel {
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            for (line in listOfNotNull(now.email, now.mobile?.let { "Mobile $it" }, now.kind, now.requestedAt?.let { "Asked $it" }, now.expiresAt?.let { "Runs out $it" }, "State: ${now.state}")) {
                                Text(line, style = MaterialTheme.typography.bodyLarge)
                            }
                        }
                    }
                    now.photo?.let { Photo(it) }
                    // PP3: a changed version is said above the decisions.
                    above()
                    val choices = SignupChecks.choices(now)
                    if (choices.isEmpty()) Notice(StatusKind.INFO, "Nothing waits for you on this request now. Open it on the web if you think it should.")
                    if (SignupDecision.CONFIRM in choices) {
                        Notice(StatusKind.INFO, "Meet the person. Compare them and their photo with an original ID. Check the phone's fingerprints and faces together: only theirs may be left.")
                        OutlinedTextField(
                            code, { code = it.filter(Char::isDigit).take(6) }, Modifier.fillMaxWidth(), label = { Text("The 6-digit code on their phone") }, singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword), textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner),
                        )
                        Text("The original document you checked", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                        for (kind in SignupChecks.DOCUMENTS) Choice(kind, document == kind, { document = kind })
                        SwitchRow("Fingerprints and faces checked", "Only the person's own are left on their phone.", listSeen, { listSeen = it })
                        MainButton("Confirm identity with fingerprint", { decide(SignupDecision.CONFIRM) }, enabled = !busy)
                    }
                    if (SignupDecision.APPROVE in choices) MainButton("Approve with fingerprint", { decide(SignupDecision.APPROVE) }, enabled = !busy)
                    if (SignupDecision.REFUSE in choices) {
                        OutlinedTextField(
                            reason, { reason = it.take(SignupChecks.REASON_MAX) }, Modifier.fillMaxWidth(), label = { Text("Why it is refused") }, minLines = 2, maxLines = 5,
                            textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner),
                        )
                        OutlineButton("Refuse with fingerprint", { decide(SignupDecision.REFUSE) }, danger = true)
                    }
                    trouble?.let { RefusalNotice(it) }
                    OutlineButton("Back to the list", back)
                }
            }
        }
    }
}

/** The person's face photo for the identity check, decoded in memory only, off the main thread, never larger than the screen needs. */
@Composable
private fun Photo(dataUrl: String) {
    var loaded by remember(dataUrl) { mutableStateOf(false) }
    var bitmap by remember(dataUrl) { mutableStateOf<android.graphics.Bitmap?>(null) }
    LaunchedEffect(dataUrl) {
        bitmap = withContext(Dispatchers.Default) { photoBitmap(dataUrl) }
        loaded = true
    }
    val shown = bitmap
    when {
        shown != null -> Image(shown.asImageBitmap(), contentDescription = "The person's photo", modifier = Modifier.fillMaxWidth().heightIn(max = 360.dp))
        loaded -> Notice(StatusKind.NONE, PHOTO_NOT_SHOWN)
    }
}

const val PHOTO_NOT_SHOWN = "The photo cannot be shown."

/** The most a side of the photo may measure (the server's own limit is far below), and the size it is shown at. */
private const val PHOTO_MOST = 4000
private const val PHOTO_SHOWN = 1280

/**
 * How much the photo is made smaller while it is decoded (a power of two, as the decoder takes it), so its longer
 * side comes to about [PHOTO_SHOWN]; null when it is no picture or a side is over [PHOTO_MOST]: it is not decoded at all.
 */
internal fun photoSample(width: Int, height: Int): Int? {
    if (width <= 0 || height <= 0 || width > PHOTO_MOST || height > PHOTO_MOST) return null
    var sample = 1
    while (maxOf(width, height) / (sample * 2) >= PHOTO_SHOWN) sample *= 2
    return sample
}

/** The size is read first, without making a bitmap; only a picture within the limits is decoded, and smaller. */
private fun photoBitmap(dataUrl: String): android.graphics.Bitmap? {
    val bytes = try {
        Base64.decode(dataUrl.substringAfter(','), Base64.NO_WRAP)
    } catch (e: IllegalArgumentException) {
        return null
    }
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    val sample = photoSample(bounds.outWidth, bounds.outHeight) ?: return null
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
}
