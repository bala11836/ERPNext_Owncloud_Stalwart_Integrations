package com.example.erp.face

import android.annotation.SuppressLint
import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.util.Base64
import android.util.Log
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import com.example.erp.app.Account
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.Panel
import com.example.erp.app.Session
import com.example.erp.app.Status
import com.example.erp.app.StatusKind
import com.example.erp.core.FacePage
import com.example.erp.core.FacePhone
import com.example.erp.core.FaceSet
import com.example.erp.core.PhoneAnswer
import com.example.erp.core.Reply
import com.example.erp.core.Seal
import com.example.erp.core.Standing
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.MGF1ParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.UUID
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject

/** This phone as the server last answered it: its record, its state and the server's limits, and when (phone's clock). */
class HeldPhone(val phone: String, val answer: PhoneAnswer, val answeredAtMs: Long)

/**
 * This phone's part of on-phone face attendance (P135; `core` FacePhone has the rules and their path table): the key
 * in the phone's secure hardware, the registration with its attestation, the state at every contact, and the faces of
 * the person's own sites (P159), opened with that key and kept sealed with the app's data key (the fingerprint) in the
 * no-backup folder. Who gets faces is the server's decision only.
 *
 * **For the offline marking (the next piece):** [faces] (the workers and their templates), [held] (the server's
 * `limits` and `phone_state`, never the app's own numbers), [markable] (no marking with nothing held, after a wipe, a
 * clock set back, or past `wipe_after_days`), [deviceId] (every `face_sync` sends it), [standing] (`face_standing`),
 * [wipe] (also deletes what the next piece registers in [onWipe]: its waiting photos and entries).
 */
// Holds only the application's context, which lives as long as the process.
@SuppressLint("StaticFieldLeak")
object PhoneFaces {
    private const val TAG = "PhoneFaces"
    private const val ALIAS = "face-phone"
    private const val DIR = "face-phone"
    private const val PHONE = "phone.sealed"
    private const val FACES = "faces.sealed"
    // Plain, because they are needed while the app is locked and say nothing about a person: the install's own ID
    // (API.md: the same for the life of the installation), the time of the last answer and the days to the self-wipe.
    private const val PREFS = "face-phone"
    private const val DEVICE = "device_id"
    private const val ANSWERED = "answered_at"
    private const val WIPE_DAYS = "wipe_after_days"

    val now = MutableStateFlow(FilesNow(FilesNow.Kind.NONE, ""))
    private val worker = Executors.newSingleThreadExecutor()
    @Volatile private var running = false

    /**
     * Counts the wipes. A contact writes only while no wipe came since it began ([write], under the same lock as
     * [wipe]), so a download on its way can never put faces back after a wipe or a sign-out (second review, 2 Dec).
     */
    @Volatile private var wipes = 0
    @Volatile private var contactOf = -1

    /** What else goes when this phone wipes its faces (the offline marking's outbox registers here). */
    val onWipe: MutableList<(Context) -> Unit> = java.util.concurrent.CopyOnWriteArrayList()

    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    /** The install's own identifier: 32 small hex letters, made once. */
    @Synchronized
    fun deviceId(context: Context): String = prefs(context).getString(DEVICE, null) ?: UUID.randomUUID().toString().replace("-", "").also { id ->
        prefs(context).edit(commit = true) { putString(DEVICE, id) }
    }

    // ---------- the sealed files ----------

    @Synchronized
    private fun write(context: Context, name: String, text: String) {
        if (contactOf != wipes) throw IOException("wiped while the contact ran")
        val key = Session.withKey { it.copyOf() } ?: throw IOException("the app is locked")
        val sealed = try { Seal.seal(key, name, text.toByteArray()) } finally { key.fill(0) }
        val f = AtomicFile(File(dir(context).apply { mkdirs() }, name))
        val out = f.startWrite()
        try {
            out.write(sealed)
            f.finishWrite(out)
        } catch (e: IOException) {
            f.failWrite(out)
            throw e
        }
    }

    /** Null when there is nothing, the app is locked, or the file was not sealed with this key (then it is deleted). */
    private fun read(context: Context, name: String): String? {
        val f = AtomicFile(File(dir(context), name))
        if (!f.baseFile.exists()) return null
        val bytes = try { f.readFully() } catch (e: IOException) { Log.e(TAG, "$name unreadable", e); f.delete(); return null }
        val open = Session.withKey { key -> Seal.open(key, name, bytes) ?: ByteArray(0) } ?: return null
        if (open.isEmpty()) {
            Log.e(TAG, "$name not sealed with this key; deleted")
            f.delete()
            return null
        }
        return String(open, Charsets.UTF_8)
    }

    /** This phone as the server last answered it; null when it is not registered (or the app is locked). */
    fun held(context: Context): HeldPhone? {
        val o = read(context, PHONE)?.let { JSONObject(it) } ?: return null
        val fields = mapOf("phone_state" to o.optString("phone_state"), "limits" to o.optString("limits"))
        val answer = FacePhone.answer(fields, ::jsonOf) ?: return null
        return HeldPhone(o.getString("phone"), answer, prefs(context).getLong(ANSWERED, 0))
    }

    @Synchronized
    private fun keep(context: Context, phone: String, fields: Map<String, String?>, answer: PhoneAnswer) {
        write(context, PHONE, JSONObject().put("phone", phone).put("phone_state", fields["phone_state"]).put("limits", fields["limits"]).toString())
        prefs(context).edit(commit = true) {
            putLong(ANSWERED, System.currentTimeMillis())
            putInt(WIPE_DAYS, answer.state.wipeAfterDays)
        }
    }

    /** P19: the faces this phone holds; null when none (or the app is locked, or the file is damaged: then deleted). */
    fun faces(context: Context): FaceSet? {
        val text = read(context, FACES) ?: return null
        @Suppress("UNCHECKED_CAST")
        val page = (jsonOf(text) as? Map<String, Any?>)?.let(FacePhone::content)
        val set = page?.let { FacePhone.apply(null, listOf(it)) }
        if (set == null) {
            Log.e(TAG, "the held faces could not be read; deleted")
            File(dir(context), FACES).delete()
        }
        return set
    }

    private fun b64(f: FloatArray): String {
        val b = java.nio.ByteBuffer.allocate(f.size * 4).order(java.nio.ByteOrder.LITTLE_ENDIAN)
        for (v in f) b.putFloat(v)
        return Base64.encodeToString(b.array(), Base64.NO_WRAP)
    }

    /** The held set in the download's own shape, so it is read back through the same strict reader. */
    private fun keepFaces(context: Context, set: FaceSet) {
        val workers = JSONArray()
        for (w in set.workers.values) workers.put(
            JSONObject().put("employee", w.employee).put("employee_name", w.name ?: JSONObject.NULL)
                .put("registration", JSONArray(w.registration.map(::b64))).put("adaptive", JSONArray(w.adaptive.map(::b64))),
        )
        val standing = JSONArray()
        for (s in set.standing.values) standing.put(
            JSONObject().put("employee", s.employee).put("attempts", s.attempts).put("attempts_needed", s.attemptsNeeded)
                .put("reregistration_open", s.reregistrationOpen).put("next_counts_at", s.nextCountsAt ?: JSONObject.NULL)
                .put("next_counts_in_minutes", s.nextCountsInMinutes ?: JSONObject.NULL)
                .put("reregistration_earliest_at", s.reregistrationEarliestAt ?: JSONObject.NULL)
                .put("first_attempt_at", s.firstAttemptAt ?: JSONObject.NULL).put("picks", s.picks).put("picks_limit", s.picksLimit)
                .put("pick_blocked", s.pickBlocked).put("failed_checks_recent", s.failedChecksRecent)
                .put("failed_checks_limit", s.failedChecksLimit).put("mark_by_hand", s.markByHand).put("hand_marks", s.handMarks)
                .put("hand_marks_limit", s.handMarksLimit).put("reregistration_by_hand_marks", s.reregistrationByHandMarks)
                .put("reregistration_requested", s.reregistrationRequested),
        )
        // ponytail: one JSON text in memory; a phone of every site (the HR Head) holds thousands of templates. Split
        // the file by worker if that phone runs short of memory.
        write(context, FACES, JSONObject().put("version", set.version).put("since", JSONObject.NULL).put("full", true).put("model_id", set.modelId)
            .put("deletions", JSONArray()).put("workers", workers).put("standing", standing).put("after", JSONObject.NULL).put("next", JSONObject.NULL).toString())
    }

    /**
     * Marking from the held faces may go on: faces are held, the phone did not have to wipe, the clock was not set
     * back (P5), and the last answer is younger than `wipe_after_days` (P4). The sync limit is the next piece's.
     */
    fun markable(context: Context, nowMs: Long = System.currentTimeMillis()): Boolean {
        val p = prefs(context)
        val at = p.getLong(ANSWERED, 0)
        if (at == 0L || FacePhone.clockSetBack(at, nowMs) || FacePhone.selfWipeDue(at, nowMs, p.getInt(WIPE_DAYS, 1))) return false
        val h = held(context) ?: return false
        return !h.answer.state.mustWipe && faces(context) != null
    }

    /**
     * P3, P4, P8: the faces, the registration, the key and what the next piece registered go. Works while locked.
     * The downloaded face files stay: they are public models and are deleted only when the role needs none (FaceFiles).
     */
    @Synchronized
    fun wipe(context: Context) {
        val app = context.applicationContext
        wipes++
        dir(app).deleteRecursively()
        prefs(app).edit(commit = true) { remove(ANSWERED); remove(WIPE_DAYS) }
        try {
            KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS)
        } catch (e: GeneralSecurityException) {
            Log.e(TAG, "the face key could not be deleted", e)
        } catch (e: IOException) {
            Log.e(TAG, "the face key could not be deleted", e)
        }
        for (more in onWipe) more(app)
    }

    /** P4: past `wipe_after_days` without an answer, by the phone's clock: wiped without a connection. */
    fun wipeIfTooOld(context: Context, nowMs: Long = System.currentTimeMillis(), wipeAll: (Context) -> Unit = ::wipe): Boolean {
        val p = prefs(context)
        val at = p.getLong(ANSWERED, 0)
        if (at == 0L || !FacePhone.selfWipeDue(at, nowMs, p.getInt(WIPE_DAYS, 1))) return false
        wipeAll(context)
        return true
    }

    // ---------- the key ----------

    /** A new key pair for this challenge: EC P-256 for key agreement on Android 12 and newer, else RSA 2048 for OAEP. */
    private fun newKey(challenge: ByteArray): List<ByteArray> {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        store.deleteEntry(ALIAS)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                initialize(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_AGREE_KEY).setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1")).setAttestationChallenge(challenge).build())
            }.generateKeyPair()
        } else {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_RSA, "AndroidKeyStore").apply {
                initialize(
                    KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_DECRYPT).setKeySize(2048)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_OAEP).setDigests(KeyProperties.DIGEST_SHA256)
                        .setAttestationChallenge(challenge).build(),
                )
            }.generateKeyPair()
        }
        return store.getCertificateChain(ALIAS).map { it.encoded }
    }

    private fun key(): PrivateKey = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.getKey(ALIAS, null) as? PrivateKey
        ?: throw GeneralSecurityException("the face key is gone")

    private fun agree(ephemeral: ByteArray): ByteArray = KeyAgreement.getInstance("ECDH", "AndroidKeyStore").apply {
        init(key())
        doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(ephemeral)), true)
    }.generateSecret()

    private fun unwrap(wrapped: ByteArray): ByteArray = Cipher.getInstance("RSA/ECB/OAEPPadding").apply {
        init(Cipher.DECRYPT_MODE, key(), OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT))
    }.doFinal(wrapped)

    // ---------- the contact ----------

    private fun said(kind: FilesNow.Kind, words: String) = FilesNow(kind, words).also { now.value = it }

    /**
     * At every start with a person whose role does face work: the self-wipe first (no connection needed), then the
     * phone's state (or its registration), then the faces, then the face files. Off the main thread; once at a time.
     */
    fun contact(context: Context, account: Account) {
        val app = context.applicationContext
        // P4 needs no key and no signal: at every start, also before the fingerprint.
        if (wipeIfTooOld(app) { FaceKit.withdraw(it) }) said(FilesNow.Kind.STOPPED, "No answer from the server for too long: the faces on this phone were deleted. Connect to get them again.")
        // Nothing is registered or kept before the safe is open: the start after the fingerprint runs it (second review).
        if (!Session.isOpen) return
        synchronized(this) {
            if (running) return
            running = true
            contactOf = wipes
        }
        worker.execute {
            try {
                if (phoneStep(app, account)) facesStep(app, account)
            } catch (e: OutOfMemoryError) {
                // ponytail: the held faces are one JSON text (cleanup 2.65 c); said, never a crash of the app.
                Log.e(TAG, "contact", e)
                said(FilesNow.Kind.STOPPED, "The faces of your sites are too many for this phone's memory. Ask your admin.")
            } catch (e: org.json.JSONException) {
                Log.e(TAG, "contact", e)
                said(FilesNow.Kind.STOPPED, "The phone check could not be finished. It runs again at the next start.")
            } catch (e: IOException) {
                Log.e(TAG, "contact", e)
                said(FilesNow.Kind.STOPPED, "This phone could not keep the faces (locked, or no space). Open the app and try again.")
            } catch (e: GeneralSecurityException) {
                Log.e(TAG, "contact", e)
                said(FilesNow.Kind.STOPPED, "This phone's secure chip could not be used for the faces. Ask your admin.")
            } catch (e: RuntimeException) {
                Log.e(TAG, "contact", e)
                said(FilesNow.Kind.STOPPED, "The phone check could not be finished. It runs again at the next start.")
            } finally {
                running = false
            }
            FaceFiles.start(app, account)
        }
    }

    /** A refusal of a phone call: P8 wipes for `phone_revoked` and `face_part_not_granted`. */
    private fun refused(app: Context, reply: Reply.Answer) {
        val code = reply.fields["code"]
        if (FacePhone.wipeCode(code)) FaceKit.withdraw(app)
        said(FilesNow.Kind.STOPPED, FacePhone.refusal(code))
    }

    /** True when the phone may download faces after this step. */
    private fun phoneStep(app: Context, account: Account): Boolean {
        val device = deviceId(app)
        val held = held(app)
        if (held == null) return register(app, account, device)
        said(FilesNow.Kind.WORKING, "Checking this phone")
        val reply = account.reader.call(FacePhone.STATUS, FacePhone.deviceArgs(device), UUID.randomUUID().toString())
        if (reply is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        reply as Reply.Answer
        if (reply.status !in 200..299) {
            // The server forgot this phone: register again now.
            if (reply.fields["code"] == "phone_not_registered") {
                wipe(app)
                contactOf = wipes
                return register(app, account, device)
            }
            return false.also { refused(app, reply) }
        }
        return taken(app, held.phone, reply.fields)
    }

    /** A phone answer that may say wipe (P3): kept, or wiped. True when faces may come. */
    private fun taken(app: Context, phone: String, fields: Map<String, String?>): Boolean {
        val answer = FacePhone.answer(fields, ::jsonOf) ?: return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
        if (answer.state.mustWipe) {
            FaceKit.withdraw(app)
            return false.also { said(FilesNow.Kind.STOPPED, "Face work was removed from this phone. Its faces were deleted. Ask HR if this is wrong.") }
        }
        keep(app, phone, fields, answer)
        return true
    }

    private fun register(app: Context, account: Account, device: String): Boolean {
        said(FilesNow.Kind.WORKING, "Registering this phone for face work")
        val challenge = account.transport.call(FacePhone.CHALLENGE, FacePhone.deviceArgs(device), UUID.randomUUID().toString())
        if (challenge is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        challenge as Reply.Answer
        if (challenge.status !in 200..299) return false.also { refused(app, challenge) }
        val bytes = FacePhone.challenge(challenge.fields) ?: return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
        val request = UUID.randomUUID().toString()
        val args = FacePhone.registerArgs(device, newKey(bytes), request) ?: return false.also { said(FilesNow.Kind.STOPPED, "This phone's secure chip gave no usable key. It cannot do face work. Ask your admin.") }
        // One request ID for this registration; a lost answer is sent once more with the same ID and content (P157).
        var reply = account.transport.call(FacePhone.REGISTER, args, request)
        if (reply is Reply.NoConnection && reply.sent) reply = account.transport.call(FacePhone.REGISTER, args, request)
        if (reply is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        reply as Reply.Answer
        if (reply.status !in 200..299) return false.also { refused(app, reply) }
        val (phone, _) = FacePhone.registered(reply.fields, ::jsonOf) ?: return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
        return taken(app, phone, reply.fields)
    }

    /**
     * P11 to P17: every page, opened and checked, then applied at once. The server marks a version delivered when it
     * sends the last page, not when the phone keeps it; so a last page that came but was not kept drops the held faces
     * and the next download is a full one (`since` 0): a phone never keeps faces of a site the person left (second
     * review). A lost connection before the last page keeps what the phone held (the server delivered nothing).
     */
    private fun facesStep(app: Context, account: Account) {
        val phone = held(app)?.phone ?: return
        if (!hasKey()) {
            // The key is gone (a wipe raced, the chip was reset): register again with a new one.
            wipe(app)
            contactOf = wipes
            if (register(app, account, deviceId(app))) facesStep(app, account)
            return
        }
        val device = deviceId(app)
        val before = faces(app)
        said(FilesNow.Kind.WORKING, "Getting the faces of your sites")
        val pages = mutableListOf<FacePage>()
        var after: String? = null
        var version: Long? = null
        // The server took the version as delivered: from here on the phone keeps it, or drops what it held.
        var served = false
        var kept = false
        try {
            while (true) {
                val reply = account.transport.call(FacePhone.DOWNLOAD, FacePhone.downloadArgs(device, before?.version ?: 0, after, version), UUID.randomUUID().toString())
                if (reply is Reply.NoConnection) { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION); return }
                reply as Reply.Answer
                if (reply.status !in 200..299) {
                    // "Register the phone again" (the server's sentence): the key cannot receive faces.
                    if (reply.fields["code"] == "phone_key_unsupported") wipe(app)
                    return refused(app, reply)
                }
                // P13: the phone state first: the short answer of a phone that must wipe has no page in it.
                if (!taken(app, phone, reply.fields)) { kept = true; return }
                val page = FacePhone.page(reply.fields, ::jsonOf) ?: run { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                val envelope = page.envelope ?: run { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                val opened = FacePhone.open(envelope, FacePhone.aad(phone, page.version, after), ::agree, ::unwrap)
                @Suppress("UNCHECKED_CAST")
                val content = opened?.let { jsonOf(String(it, Charsets.UTF_8)) as? Map<String, Any?> }?.let(FacePhone::content)
                if (content == null || !FacePhone.fits(content, page, after, pages.firstOrNull())) { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                pages += content
                val next = page.next
                if (next == null) {
                    served = true
                    break
                }
                if (!FacePhone.movesOn(after, next) || pages.size >= MOST_PAGES) { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                after = next
                version = page.version
            }
            val set = FacePhone.apply(before, pages)
            if (set == null) {
                // P17: another model, not a full download: the next download asks for everything.
                said(FilesNow.Kind.STOPPED, "The faces changed on the server. They download again at the next start.")
                return
            }
            keepFaces(app, set)
            kept = true
            said(FilesNow.Kind.READY, "This phone holds the faces of ${set.workers.size} workers of your sites.")
        } finally {
            if (served && !kept) synchronized(this) { File(dir(app), FACES).delete() }
        }
    }

    private fun hasKey(): Boolean = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.containsAlias(ALIAS)

    /** ponytail: 200 workers a page; 500 pages is 100,000 workers. A server that pages on beyond it is not trusted. */
    private const val MOST_PAGES = 500

    /** P18: `face_standing` for one worker (off the main thread); null when there is no readable answer. */
    fun standing(account: Account, employee: String): Standing? {
        val reply = account.reader.call(FacePhone.STANDING, mapOf("employee" to employee), UUID.randomUUID().toString())
        return (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { FacePhone.standingAnswer(it.fields) }
    }
}

/**
 * The face work part of This phone, for whom the server's facts give face work (rule 5): the phone check and the face
 * files with their progress, the note on Wi-Fi and mobile data, and the one step the person may take.
 */
@Composable
fun FaceWorkCard() {
    val context = LocalContext.current
    val account = Account.of(context)
    val files by FaceFiles.now.collectAsState()
    val phone by PhoneFaces.now.collectAsState()
    Panel {
        Text("Face work on this phone", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        if (phone.words.isNotEmpty()) Status(kindOf(phone.kind), phone.words)
        val ready = androidx.compose.runtime.remember(files.kind) { FaceFiles.ready(context) }
        val words = files.words.ifEmpty { if (ready) com.example.erp.core.FaceAddon.READY else "The face files are not on this phone yet." }
        Status(kindOf(files.kind), words)
        if (files.total > 0 && files.kind != FilesNow.Kind.READY) {
            LinearProgressIndicator(progress = { (files.done.toFloat() / files.total).coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
        }
        if (!androidx.compose.runtime.remember { FaceFiles.inApp(context) }) Notice(StatusKind.INFO, com.example.erp.core.FaceAddon.WIFI_NOTE)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when (files.kind) {
                FilesNow.Kind.ASK_DATA -> {
                    MainButton("Download on mobile data", { FaceFiles.start(context, account, mobileData = true) })
                    OutlineButton("Wait for Wi-Fi", { FaceFiles.now.value = files.copy(kind = FilesNow.Kind.NONE, words = "Waiting for Wi-Fi: the face files download at the next start on Wi-Fi.") })
                }
                FilesNow.Kind.STOPPED -> MainButton("Try again", { PhoneFaces.contact(context, account) })
                FilesNow.Kind.NONE -> if (phone.kind == FilesNow.Kind.STOPPED) MainButton("Try again", { PhoneFaces.contact(context, account) })
                else -> Unit
            }
        }
    }
}

private fun kindOf(kind: FilesNow.Kind) = when (kind) {
    FilesNow.Kind.WORKING -> StatusKind.WAIT
    FilesNow.Kind.READY -> StatusKind.OK
    FilesNow.Kind.STOPPED -> StatusKind.BAD
    FilesNow.Kind.ASK_DATA -> StatusKind.WARN
    FilesNow.Kind.NONE -> StatusKind.INFO
}
