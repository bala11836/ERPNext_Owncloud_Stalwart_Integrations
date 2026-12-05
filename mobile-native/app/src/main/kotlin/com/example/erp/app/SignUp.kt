package com.example.erp.app

import android.content.Context
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import com.example.erp.core.Asserted
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.FlowRefusal
import com.example.erp.core.GetRequest
import com.example.erp.core.Invitation
import com.example.erp.core.KeyScope
import com.example.erp.core.Signup
import com.example.erp.core.SignupAnswer
import com.example.erp.core.SignupForm
import com.example.erp.core.SignupRecord
import com.example.erp.core.SignupState
import com.example.erp.core.WebAuthn
import java.security.SecureRandom
import java.util.UUID
import kotlin.concurrent.thread

/**
 * The install ID (API.md "Phone sign-up", step 1): made once, at the first sign-up, from the phone's secure random
 * source, kept in the app's private storage (never in a backup: `no_backup.xml`), never shown, and wiped only by
 * uninstalling the app (no sign-out, wipe or key loss touches its file). The server keeps only its hash.
 */
object InstallId {
    private const val FILE = "install"
    private const val ID = "id"

    @Synchronized
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the ID was written
    fun of(context: Context): String {
        val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)
        prefs.getString(ID, null)?.takeIf(Signup::installIdOk)?.let { return it }
        // None yet (or a damaged one, which no request can use): a new one; earlier requests are then not this install's.
        val made = Signup.installId(ByteArray(32).also { SecureRandom().nextBytes(it) })
        check(prefs.edit().putString(ID, made).commit()) { "the install ID could not be kept" }
        return made
    }
}

/**
 * What the sign-up keeps on the phone, in a private plain file (no backup): the request (`SignupRecord`: its ID, the
 * check code, the state, the end; never the invitation link), and after the key step the user name the key was made
 * for and the key's ID (both public details, as in [AppKey]'s records), and whether the service took it. Wiped at
 * sign-out and when a different person signs in ([Account.wipe]).
 */
class SignupStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    val record: SignupRecord? get() = SignupRecord.parse(prefs.getString(RECORD, null))

    /** The user name the sign-in key signs in with (the registration's `user.name`). */
    val name: String? get() = prefs.getString(NAME, null)

    val keyId: ByteArray? get() = prefs.getString(KEY, null)?.let { decodeId(it) }

    /** The sign-in key was taken by the sign-in service: the phone signs in with it. */
    val enrolled: Boolean get() = prefs.getBoolean(ENROLLED, false) && name != null

    fun keep(record: SignupRecord) = prefs.edit(commit = true) { putString(RECORD, record.kept()) }

    fun forgetRequest() = prefs.edit(commit = true) { remove(RECORD) }

    /** Before the key is sent: whose it is and its ID, so a lost last answer can still be confirmed (`status` enrolled). */
    fun making(name: String, credentialId: ByteArray) = prefs.edit(commit = true) {
        putString(NAME, name)
        putString(KEY, WebAuthn.b64url(credentialId))
        putBoolean(ENROLLED, false)
    }

    fun taken() = prefs.edit(commit = true) {
        putBoolean(ENROLLED, true)
        remove(RECORD)
    }

    /** The key cannot sign in (refused, gone): the person asks for access again. */
    fun forgetKey() = prefs.edit(commit = true) { remove(NAME); remove(KEY); remove(ENROLLED) }

    fun forget() = prefs.edit(commit = true) { clear() }

    private fun decodeId(text: String): ByteArray? = try {
        java.util.Base64.getUrlDecoder().decode(text).takeIf { WebAuthn.b64url(it) == text }
    } catch (e: IllegalArgumentException) {
        null
    }

    companion object {
        const val FILE = "signup"
        private const val RECORD = "record"
        private const val NAME = "name"
        private const val KEY = "key"
        private const val ENROLLED = "enrolled"

        fun forget(context: Context) = SignupStore(context).forget()
    }
}

/** What the sign-up needs from the phone's screen: the fingerprint and the sign-in key ([AppKey]); a stand-in in tests. */
interface KeyAsk {
    /** The SOP's confirmation with the fingerprint; makes the lock's key first when the phone has none. */
    fun confirm(what: String, done: (Boolean, String?) -> Unit)

    /** Makes the key; the fingerprint question names [userName], the account it is for. */
    fun make(request: CreateRequest, userName: String, done: (KeyOutcome<Created>) -> Unit)

    fun sign(request: GetRequest, done: (KeyOutcome<Asserted>) -> Unit)

    fun confirmed(credentialId: ByteArray): Boolean

    fun discard(credentialId: ByteArray): Boolean
}

/**
 * The Welcome screens' side of the P82 sign-up, enrolment and the app's own sign-in, while nobody is signed in: the
 * form sent once per request ID, the waiting screen's `status` polls, the invitation run at once, the key made, the
 * attestation sent again, the key confirmed, and the sign-in (3a) up to [Account.returned]. The decisions are core
 * `Signup`, `AuthFlow` and `signedOut`; this carries them out. The network runs on its own threads; what the screens
 * read is Compose state, changed on the main thread only. The invitation and the sessions live in memory only.
 */
class SignupDesk internal constructor(
    context: Context,
    private val account: Account,
    private val http: HttpTransport?,
    private val scope: KeyScope?,
    private val bases: Pair<String, String>?,
    private val erpHost: String,
    /** Runs a block on the main thread (the screens' state changes there only). */
    private val main: (() -> Unit) -> Unit,
    /** Runs a block off the main thread (the network). */
    private val worker: (() -> Unit) -> Unit = { block -> thread { block() } },
) {
    private val app = context.applicationContext
    private val store = SignupStore(app)

    init {
        account.onWipe = ::wiped
    }

    /** The phone can sign up at all: a server, a sign-in host and the connection. */
    val ready: Boolean get() = http != null && scope != null && bases != null

    var form by mutableStateOf(false)
    var record by mutableStateOf(store.record)
        private set

    /** What the server's last answer means beyond the state's own words (SU13, SU14, a refused invitation). */
    var words by mutableStateOf<String?>(null)
        private set

    /** Something is on its way: its words ("Sending…"); the buttons wait. */
    var busy by mutableStateOf<String?>(null)
        private set

    /** Why the last step did not work, in plain words. */
    var trouble by mutableStateOf<String?>(null)

    /** The field the trouble is about, on the form. */
    var problems by mutableStateOf<Map<String, String>>(emptyMap())
        private set

    var enrolling by mutableStateOf(false)
        private set

    /** Whom the key being made is for (the registration's user name), shown before the fingerprint. */
    var enrolName by mutableStateOf<String?>(null)
        private set

    /**
     * The key is for someone other than the person whose data this phone holds: their user ID. Nothing is erased and
     * no key made until the person taps "Make my key" on the screen that says so.
     */
    var erases by mutableStateOf<String?>(null)
        private set

    /** When the waiting screen asks again; null: never. */
    var pollMs by mutableStateOf<Long?>(Signup.POLL_MS)
        private set

    /**
     * The last sign-in showed that the key on this phone can never sign in again (its count or its record is lost:
     * [AppKey.NO_COUNT], [AppKey.DAMAGED]), or the sign-in service said the account has no key it accepts
     * ([FlowRefusal.NO_KEY]) or asked for other keys than this phone's ([KeyOutcome.NotNamed]), so "Ask for a new key" is offered and the person decides. Never after a failure the key
     * survives (no connection, suspended, an ended session, a rejected step, a full phone: [AppKey.NOT_KEPT]): giving
     * up an enrolled key locks the person out until an administrator removes it at the sign-in service (second review, B1).
     */
    var newKey by mutableStateOf(false)
        private set

    private var keyChanged by mutableStateOf(0)

    /** W2: an enrolled key and its name. Read again after every change of the key ([keyChanged]). */
    val hasKey: Boolean get() = keyChanged >= 0 && store.enrolled

    val name: String? get() = if (keyChanged >= 0) store.name else null

    @Volatile private var sent: Pair<SignupForm, String>? = null
    private var invitation: Invitation? = null
    private var flow: KeyFlow? = null
    private var step: KeyFlow.Step? = null
    private var approvedPolls = 0
    private var polling = false

    /** The install ID, or null (and the trouble said) when the phone could not keep it. */
    private fun installId(): String? = try {
        InstallId.of(app)
    } catch (e: IllegalStateException) {
        main { trouble = NO_SPACE }
        null
    }

    private fun later(block: () -> Unit) = worker(block)

    /** SU2, SU3, SU4, SU6: the form, checked, confirmed with the fingerprint, sent once per request ID. */
    fun send(given: SignupForm, keys: KeyAsk, size: Pair<Int, Int> = photoSize(given.photo)) {
        if (busy != null || http == null) return
        val (w, h) = size
        problems = Signup.problems(given, w, h)
        if (problems.isNotEmpty()) return
        trouble = null
        keys.confirm(Signup.CONFIRMATION) { confirmed, why ->
            if (!confirmed) {
                trouble = why
                return@confirm
            }
            // The same request ID while the content is the same (Try again after a lost answer, SU6): it is done once.
            val id = sent?.takeIf { it.first == given }?.second ?: UUID.randomUUID().toString()
            sent = given to id
            busy = SENDING
            later {
                val install = installId() ?: return@later main { busy = null }
                val reply = http.callAs(null, Signup.REQUEST, Signup.requestArgs(given, install, id), id)
                val answer = Signup.answer(reply, erpHost)
                main {
                    busy = null
                    when (answer) {
                        is SignupAnswer.Got -> {
                            store.keep(answer.record)
                            record = answer.record
                            sent = null
                            form = false
                            words = null
                            pollMs = Signup.nextPollMs(answer)
                        }
                        is SignupAnswer.Refused -> {
                            if (answer.newId) sent = null
                            trouble = answer.sentence
                        }
                        is SignupAnswer.Lost -> trouble = if (answer.sent) LOST else NO_CONNECTION
                        SignupAnswer.Unreadable -> trouble = UNREADABLE
                    }
                }
            }
        }
    }

    /** SU8 to SU15: one `status`, while the waiting screen is open. [keys] runs an invitation at once. */
    fun poll(keys: KeyAsk) {
        val asked = record ?: return
        // One `status` at a time: "Check now" and the timer never ask twice at once.
        if (http == null || busy != null || enrolling || polling || asked.state.closed) return
        polling = true
        later {
            val install = installId() ?: return@later main { polling = false }
            val answer = Signup.answer(http.callAs(null, Signup.STATUS, Signup.statusArgs(asked, install), UUID.randomUUID().toString()), erpHost, asked.signupId)
            main {
                polling = false
                if (record?.signupId != asked.signupId || enrolling) return@main
                pollMs = Signup.nextPollMs(answer)
                when (answer) {
                    is SignupAnswer.Got -> got(answer, keys)
                    is SignupAnswer.Refused -> {
                        if (answer.forget) {
                            store.forgetRequest()
                            record = null
                        }
                        trouble = answer.sentence
                    }
                    is SignupAnswer.Lost -> trouble = CANNOT_CHECK
                    SignupAnswer.Unreadable -> trouble = UNREADABLE
                }
            }
        }
    }

    private fun got(answer: SignupAnswer.Got, keys: KeyAsk) {
        trouble = null
        val now = answer.record
        store.keep(now)
        record = now
        approvedPolls = if (now.state == SignupState.APPROVED && answer.invitation == null) approvedPolls + 1 else 0
        words = when {
            answer.linkLost -> Signup.words(now, linkLost = true)
            approvedPolls >= 3 -> Signup.words(now, waitedForLink = true)
            now.state == SignupState.APPROVED -> words // a refused invitation's words stay until a new link comes
            else -> null
        }
        // The last answer of the enrolment was lost, but the server took the key: it is confirmed now.
        if (now.state == SignupState.ENROLLED) store.keyId?.let { id -> if (store.name != null && keys.confirmed(id)) keyTaken() }
        answer.invitation?.let { enrol(it, keys) }
    }

    /** SU11: the invitation from `status`; never kept. Taken only while this phone's request waits and nothing runs. */
    fun enrol(given: Invitation, keys: KeyAsk) {
        val waiting = record?.state
        if (enrolling || busy != null) return // one enrolment at a time: a second invitation never replaces the first
        if (waiting == null || waiting.closed || !ready) {
            trouble = NOT_ASKED
            return
        }
        invitation = given
        // A new start: a key of an earlier attempt that never finished is deleted here (sir, b1b67a5).
        dropUnsent(keys)
        flow = KeyFlow(http!!, scope!!, bases!!.first, bases.second, account.config.returnAddress)
        enrolling = true
        words = null
        run(keys) { it.open(given) }
    }

    /**
     * L9: a link that opened the app. True when it was an invitation link (taken or not), so it goes nowhere else. The
     * app gets its invitation from `status` itself; a link from outside is taken only while this phone's own request
     * is approved and no key is being made (second review: an invitation for someone else could otherwise be slipped
     * in), and the fingerprint question names the account the key is for.
     */
    fun link(link: String, keys: KeyAsk): Boolean {
        if (!link.startsWith("https://$erpHost${Signup.INVITE_PATH}")) return false
        val found = Signup.invitation(link, erpHost)
        when {
            enrolling || busy != null -> trouble = ALREADY_MAKING
            found == null || record?.state != SignupState.APPROVED -> trouble = NOT_ASKED
            else -> enrol(found, keys)
        }
        return true
    }

    /** "Make my key" again (after a cancelled fingerprint or a lost answer), on the same session. */
    fun makeAgain(keys: KeyAsk) {
        val now = step
        val given = invitation
        if (busy != null || flow == null) return
        when {
            now is KeyFlow.Step.MakeKey -> {
                // The person saw whose data goes and tapped: the earlier person's data is wiped (Account S24), the
                // request kept, and only then the key made (the wipe takes every sign-in key of the phone).
                if (erases != null) {
                    val asked = record // the wipe clears it here too ([wiped])
                    account.forgetEarlier(now.userName)
                    asked?.let {
                        store.keep(it)
                        record = it
                    }
                    erases = null
                }
                make(now, keys)
            }
            given != null -> run(keys) { it.open(given) }
        }
    }

    /** 3a: the app signs itself in with its key, then [Account.returned] finishes as for every sign-in. */
    fun signIn(keys: KeyAsk) {
        val who = store.name ?: return
        if (busy != null || !ready) return
        val address = account.begin() ?: return
        flow = KeyFlow(http!!, scope!!, bases!!.first, bases.second, account.config.returnAddress)
        trouble = null
        newKey = false
        run(keys) { it.signIn(address, who) }
    }

    /**
     * "Ask again" after a closed request, "Start again" on a waiting one, "Request access", and "Ask for a new key"
     * (after the person confirmed it). An enrolled key is given up only when it can never sign in again ([newKey]):
     * the sign-in service still holds it, and takes no new key from this person until an administrator removed it.
     */
    fun startOver() {
        if (busy != null || enrolling) return
        if (store.enrolled && !newKey) return
        if (store.name != null) {
            store.forgetKey()
            keyChanged++
        }
        newKey = false
        store.forgetRequest()
        sent = null // the form's copy, with the photo
        record = null
        words = null
        trouble = null
        problems = emptyMap()
        form = true
    }

    /**
     * K1: the lock's key was erased (the set misses, a new fingerprint), and every sign-in key with it
     * (`PhoneLock.erase`, which also drops the store's record of it): nothing here still says a key is enrolled, no
     * sign-in or enrolment with the lost key goes on, and the person asks for access again.
     */
    fun keyLost() {
        store.forgetKey()
        keyChanged++
        newKey = false
        flow = null // an answer still on its way is dropped ([run])
        step = null
        invitation = null
        enrolling = false
        enrolName = null
        erases = null
        busy = null
        trouble = null
    }

    private fun run(keys: KeyAsk, work: (KeyFlow) -> KeyFlow.Step) {
        val session = flow ?: return
        busy = WORKING
        later {
            val next = work(session)
            main { if (flow === session) handle(next, keys) }
        }
    }

    private fun handle(next: KeyFlow.Step, keys: KeyAsk) {
        busy = null
        step = next
        val session = flow ?: return
        when (next) {
            is KeyFlow.Step.MakeKey -> {
                enrolName = next.userName
                // Another person's data on this phone: said first, erased only on the person's tap ([makeAgain]).
                val kept = account.user
                if (kept != null && !kept.equals(next.userName, ignoreCase = true)) erases = kept else make(next, keys)
            }
            is KeyFlow.Step.Enrolled -> {
                keys.confirmed(next.credentialId)
                keyTaken()
                flow = null
                step = null
                // The person is signed in at once (owner, 26 Nov): one more touch, with the key just made.
                signIn(keys)
            }
            is KeyFlow.Step.SignKey -> keys.sign(next.request) { outcome ->
                when (outcome) {
                    is KeyOutcome.Done -> run(keys) { it.sendSignature(outcome.value) }
                    KeyOutcome.Gone -> {
                        store.forgetKey()
                        keyChanged++
                        stopSignIn(KEY_GONE)
                    }
                    // The service named other keys, not this one: as its "no key" refusal, the key is kept and giving
                    // it up is the person's own, confirmed choice ("Ask for a new key").
                    KeyOutcome.NotNamed -> {
                        newKey = true
                        stopSignIn(NOT_NAMED)
                    }
                    KeyOutcome.Cancelled -> stopSignIn(null)
                    is KeyOutcome.Trouble -> {
                        newKey = outcome.sentence == AppKey.NO_COUNT || outcome.sentence == AppKey.DAMAGED
                        stopSignIn(outcome.sentence)
                    }
                    KeyOutcome.AlreadyRegistered, KeyOutcome.NotSupported -> stopSignIn(NOT_SIGNED)
                }
            }
            is KeyFlow.Step.Back -> {
                flow = null
                step = null
                later {
                    account.returned(next.link)
                    // A key whose enrolment answer was lost signed in, and the server took the code: it is the one now.
                    val id = store.keyId
                    if (id != null && account.door is com.example.erp.core.Door.In) main { if (keys.confirmed(id)) keyTaken() }
                }
            }
            is KeyFlow.Step.Stop -> stopped(next, session, keys)
        }
    }

    /** The key of an attempt the service never took (made, not confirmed): deleted, and its record with it. */
    private fun dropUnsent(keys: KeyAsk) {
        val id = store.keyId ?: return
        if (store.enrolled) return
        keys.discard(id)
        store.forgetKey()
        keyChanged++
    }

    private fun make(next: KeyFlow.Step.MakeKey, keys: KeyAsk) {
        trouble = null
        // FL18: a new registration in the same session (the first key's answer was lost): the unsent key goes first.
        dropUnsent(keys)
        keys.make(next.request, next.userName) { outcome ->
            when (outcome) {
                is KeyOutcome.Done -> {
                    store.making(next.userName, outcome.value.credentialId)
                    keyChanged++
                    run(keys) { it.sendKey(outcome.value) }
                }
                KeyOutcome.Cancelled, KeyOutcome.Gone, KeyOutcome.NotNamed -> trouble = NOT_MADE
                // Nothing on this phone can change these: the enrolment ends and the person asks the admin.
                KeyOutcome.AlreadyRegistered -> endEnrolment(ALREADY)
                KeyOutcome.NotSupported -> endEnrolment(NOT_SUPPORTED)
                is KeyOutcome.Trouble -> trouble = outcome.sentence
            }
        }
    }

    private fun endEnrolment(why: String) {
        enrolling = false
        invitation = null
        flow = null
        step = null
        erases = null
        words = why
        trouble = null
    }

    private fun stopped(stop: KeyFlow.Step.Stop, session: KeyFlow, keys: KeyAsk) {
        if (enrolling && stop.refusal == FlowRefusal.INVITE_UNKNOWN && session.prompted) {
            // The prompt step's answer was lost after the service finished: the invitation is spent because the key
            // was taken. `status` says so (enrolled), and the key is confirmed there.
            endEnrolment(CHECKING)
            poll(keys)
            return
        }
        if (enrolling) {
            trouble = stop.sentence
            // APP_KEY_REFUSED: the key is deleted here too; the service deleted its copy and the invitation is spent.
            if (stop.refusal == FlowRefusal.KEY) store.keyId?.let { keys.discard(it); store.forgetKey(); keyChanged++ }
            // A refusal ends this invitation: the person waits for a new approval (the next status hands its link).
            if (stop.refusal != null || !stop.again) {
                endEnrolment(stop.sentence)
            } else {
                flow = session
            }
            return
        }
        when (stop.refusal) {
            // The contract's own word that the service no longer accepts this key: it is forgotten at once.
            FlowRefusal.SIGN_IN -> {
                store.forgetKey()
                keyChanged++
            }
            // The service's generic text, which it also says for other reasons than a dead key: the key is kept, and
            // giving it up is the person's own, confirmed choice ("Ask for a new key").
            FlowRefusal.NO_KEY -> newKey = true
            else -> Unit
        }
        flow = null
        stopSignIn(stop.sentence)
    }

    private fun stopSignIn(why: String?) {
        flow = null
        step = null
        account.stopped(why)
        trouble = why
    }

    /**
     * [Account.wipe] ran (sign-out, another person): what this desk still held in memory of the sign-up goes too, the
     * form's copy with the photo at once, the request as the wiped store now says.
     */
    private fun wiped() {
        sent = null
        main {
            record = store.record
            newKey = false
        }
    }

    private fun keyTaken() {
        store.taken()
        record = null
        words = null
        enrolling = false
        invitation = null
        keyChanged++
    }

    companion object {
        @android.annotation.SuppressLint("StaticFieldLeak") // the application's context only, as Account's
        @Volatile
        private var one: SignupDesk? = null

        /** The app's one desk: an invitation and a key being made outlive the screen that showed them (as [Account.of]). */
        fun of(context: Context, account: Account): SignupDesk = one ?: synchronized(this) {
            one ?: SignupDesk(
                context, account,
                KeyFlow.bases()?.let { (erp, sso) -> HttpTransport(erp, BuildConfig.VERSION_NAME, sso) },
                AppKey.scope(), KeyFlow.bases(), account.config.host,
                Handler(Looper.getMainLooper()).let { h -> { block: () -> Unit -> h.post(block) } },
            ).also { one = it }
        }

        const val SENDING = "Sending your request…"
        const val WORKING = "Talking to the sign-in service…"
        const val LOST = "No answer came back, so the app cannot tell whether your request arrived. Tap Send again: it is the same request, so it is counted once."
        const val NO_CONNECTION = "No connection, so nothing was sent. Send it when you have signal."
        const val UNREADABLE = "The server's answer could not be read, so nothing was changed. Try again; if it stays, ask your admin."
        const val CANNOT_CHECK = "Cannot check right now: no connection. The app asks again by itself while this screen is open."
        const val NOT_ASKED = "That link is not for a request sent from this phone, so it was not used."
        const val NOT_MADE = "No key was made. Tap Make my key and touch the sensor."
        const val ALREADY = "The sign-in service already holds a key from this phone for this account. Ask your admin to approve your request again."
        const val ALREADY_MAKING = "A key is being made already, so that link was not used."
        const val CHECKING = "Checking with the server whether your key was taken…"
        const val NO_SPACE = "This phone could not keep the app's own number. Free some space on the phone and try again."
        const val NOT_SUPPORTED = "The sign-in service does not take the kind of key this phone makes. Ask your admin."
        const val NOT_SIGNED = "The phone's key could not sign this. Try again; if it stays, ask your admin."
        const val NOT_NAMED = "The sign-in service did not ask for this phone's key, so nothing was signed. Try again; if it stays, ask your admin."
        const val KEY_GONE = "This phone has no sign-in key that the sign-in service accepts any more. Ask for access again. An administrator has to remove the old key from your account before this phone can get a new one."

        /** The picture's own size, read from the data URL without making a bitmap. (0, 0) when it is not a picture. */
        fun photoSize(photo: String?): Pair<Int, Int> {
            val data = photo?.substringAfter(",", "") ?: return 0 to 0
            val bytes = try {
                Base64.decode(data, Base64.NO_WRAP)
            } catch (e: IllegalArgumentException) {
                return 0 to 0
            }
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            return maxOf(0, bounds.outWidth) to maxOf(0, bounds.outHeight)
        }
    }
}
