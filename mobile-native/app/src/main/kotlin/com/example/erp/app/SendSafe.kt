package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.core.content.edit
import com.example.erp.core.JobAnswer
import com.example.erp.core.Outcome
import com.example.erp.core.Pending
import com.example.erp.core.Seal
import com.example.erp.core.SendToken
import java.security.KeyStore
import java.security.SecureRandom
import java.util.concurrent.atomic.AtomicBoolean
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * BG-1 (plan sections 3 and 4; core `BackgroundSend`): the second safe. A key in the phone's secure chip that needs no
 * fingerprint ([ALIAS]; StrongBox where the phone has it) locks a random data key, and that data key seals ([Seal],
 * unchanged) only these four values: the waiting items' send copies ([ITEMS], never the words a screen shows for
 * them), the server's clock offset ([CLOCK]), the send-only token ([TOKEN]) and the answers the job got ([ANSWERS],
 * until the next unlock). Never the sign-in's tokens, the start answer or anything read from the server.
 *
 * Only after the phone's first unlock since a restart: the app is not direct-boot aware, so none of its parts runs
 * before it, and this file lives in the app's normal storage, which the phone opens only then. Made by the open,
 * unlocked app ([ready]); never by the job. Emptied, the key with it, at every wipe ([wipe]: sign-out, another person,
 * the misses that erase the key, a new fingerprint, a new key, `no_access`); the job is cancelled with it. Nothing here
 * is in a backup (the app has none).
 */
object SendSafe {
    const val FILE = "send"
    const val ALIAS = "send-key"
    const val ITEMS = "send-items"
    const val CLOCK = "send-clock"
    const val TOKEN = "send-token"
    const val ANSWERS = "send-answers"
    private const val WRAPPED = "wrapped"
    private val NAMES = setOf(ITEMS, CLOCK, TOKEN, ANSWERS)

    /** The chip's part: Android's key store; a test plays it (the test phone has no key store). */
    internal interface Chip {
        /** Makes the key; false when the phone cannot make it as asked (nothing is left behind). */
        fun make(strongBox: Boolean): Boolean
        fun wrap(plain: ByteArray): ByteArray?
        fun unwrap(locked: ByteArray): ByteArray?
        fun forget()
    }

    @Volatile
    internal var chip: Chip = KeyStoreChip

    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /**
     * K1-K3: the open app makes the key and its data key once. False when this phone cannot keep a send key (made in
     * software only, or no answer): nothing is sent in the background then; the open app sends as before.
     */
    @Synchronized
    fun ready(context: Context): Boolean {
        val prefs = prefs(context)
        if (prefs.contains(WRAPPED)) return withKey(context) { true } == true
        val strongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)
        if (!chip.make(strongBox)) return false
        val dataKey = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val locked = chip.wrap(dataKey)
        dataKey.fill(0)
        if (locked == null) {
            chip.forget()
            return false
        }
        return prefs.edit().putString(WRAPPED, Base64.encodeToString(locked, Base64.NO_WRAP)).commit()
    }

    /** The data key for [use] only, overwritten after; null when there is none or the chip does not open it. */
    private fun <T> withKey(context: Context, use: (ByteArray) -> T): T? {
        val locked = prefs(context).getString(WRAPPED, null)?.let { decode(it) } ?: return null
        val key = chip.unwrap(locked) ?: return null
        return try {
            use(key)
        } finally {
            key.fill(0)
        }
    }

    private fun decode(text: String): ByteArray? = try {
        Base64.decode(text, Base64.NO_WRAP)
    } catch (e: IllegalArgumentException) {
        null
    }

    /** False when there is no key or the phone could not write it: the caller must not believe it is kept. */
    @SuppressLint("UseKtx") // the suggested form hides whether the write succeeded
    @Synchronized
    fun put(context: Context, name: String, value: String): Boolean {
        require(name in NAMES) { "only the four send values" }
        val sealed = withKey(context) { Seal.seal(it, name, value.toByteArray()) } ?: return false
        return prefs(context).edit().putString(name, Base64.encodeToString(sealed, Base64.NO_WRAP)).commit()
    }

    /** Null when nothing is stored, there is no key, or what is stored was not sealed with it under this name. */
    @Synchronized
    fun get(context: Context, name: String): String? {
        require(name in NAMES) { "only the four send values" }
        val sealed = prefs(context).getString(name, null)?.let { decode(it) } ?: return null
        return withKey(context) { Seal.open(it, name, sealed) }?.toString(Charsets.UTF_8)
    }

    /** True when something is stored under [name] (read without the key). */
    fun has(context: Context, name: String): Boolean = prefs(context).contains(name)

    /** One value goes; needs no key. */
    @Synchronized
    fun remove(context: Context, name: String) = prefs(context).edit(commit = true) { remove(name) }

    /** Every wipe (K4-K8, K10): the job stops, the key goes, the file is emptied. Needs no key, so it works while locked. */
    @Synchronized
    fun wipe(context: Context) {
        SendJob.cancel(context)
        chip.forget()
        prefs(context).edit(commit = true) { clear() }
    }

    /** The key in Android's key store: AES-256-GCM, no fingerprint, StrongBox where the phone has it, read back after making. */
    private object KeyStoreChip : Chip {
        private const val STORE = "AndroidKeyStore"
        private const val AES_GCM = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12

        private fun store() = KeyStore.getInstance(STORE).apply { load(null) }

        private fun key(): SecretKey? = store().getKey(ALIAS, null) as? SecretKey

        override fun make(strongBox: Boolean): Boolean = try {
            ChipKey.preferStrongBox(strongBox) { inStrongBox ->
                val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    // No fingerprint: the job uses it while the phone is locked (BG-1c). Usable while the screen is
                    // locked too (true would refuse exactly that); the first unlock since a restart still comes first.
                    .setUserAuthenticationRequired(false)
                    .setUnlockedDeviceRequired(false)
                if (inStrongBox) spec.setIsStrongBoxBacked(true)
                KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).apply { init(spec.build()) }.generateKey()
            }
            val key = key() ?: throw java.security.GeneralSecurityException("no key after making it")
            val info = SecretKeyFactory.getInstance(key.algorithm, STORE).getKeySpec(key, KeyInfo::class.java) as KeyInfo
            // K3: in the chip, as asked; anything weaker is deleted and no background sending happens.
            if (!asAsked(info)) {
                forget()
                false
            } else true
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            Log.e(TAG, "the send key could not be made", e)
            forget()
            false
        }

        private fun asAsked(info: KeyInfo): Boolean {
            @Suppress("DEPRECATION")
            val inChip = if (Build.VERSION.SDK_INT >= 31) info.securityLevel.let {
                it == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || it == KeyProperties.SECURITY_LEVEL_STRONGBOX
            } else info.isInsideSecureHardware
            return inChip && info.keySize == 256 && !info.isUserAuthenticationRequired
        }

        override fun wrap(plain: ByteArray): ByteArray? = try {
            val cipher = Cipher.getInstance(AES_GCM).apply { init(Cipher.ENCRYPT_MODE, key() ?: return null) }
            cipher.iv + cipher.doFinal(plain)
        } catch (e: Exception) {
            Log.e(TAG, "the send key did not lock", e)
            null
        }

        override fun unwrap(locked: ByteArray): ByteArray? = try {
            if (locked.size <= IV_BYTES) null
            else Cipher.getInstance(AES_GCM).apply { init(Cipher.DECRYPT_MODE, key() ?: return null, GCMParameterSpec(128, locked, 0, IV_BYTES)) }
                .doFinal(locked, IV_BYTES, locked.size - IV_BYTES)
        } catch (e: Exception) {
            Log.e(TAG, "the send key did not open", e)
            null
        }

        override fun forget() {
            // If the chip does not answer, its key stays behind unusable: the locked data key is erased with the file.
            runCatching { store().deleteEntry(ALIAS) }
        }
    }

    private const val TAG = "SendSafe"
}

/**
 * What the second safe holds, read and changed whole under one lock: the send copies (with the items the job must
 * leave to the open app), the clock offset, the token and the job's answers. One run of sending at a time ([sending]),
 * shared by the job and the open app.
 */
object SendBox {
    /** One run of sending at a time, in this process (the job runs in it). */
    val sending = AtomicBoolean(false)

    data class Items(val items: List<Pending>, val skip: Set<String>)

    /** The send copies; empty when nothing is stored; null when something is stored that cannot be opened now. */
    @Synchronized
    fun items(context: Context): Items? {
        if (!SendSafe.has(context, SendSafe.ITEMS)) return Items(emptyList(), emptySet())
        return SendSafe.get(context, SendSafe.ITEMS)?.let(::parseItems)
    }

    @Synchronized
    private fun change(context: Context, change: (Items) -> Items?): Boolean {
        val now = items(context) ?: return false
        val next = change(now) ?: return true
        return SendSafe.put(context, SendSafe.ITEMS, itemsText(next))
    }

    /** Keeps the send copy of [item] (never its words), once. */
    fun keep(context: Context, item: Pending): Boolean =
        change(context) { now -> if (now.items.any { it.id == item.id }) null else now.copy(items = now.items + item.copy(what = "")) }

    /** Noted before it leaves (Outbox I4). False: not noted, or no longer kept. */
    fun markTried(context: Context, id: String): Boolean {
        var still = false
        val done = change(context) { now ->
            still = now.items.any { it.id == id }
            if (!still) null else now.copy(items = now.items.map { if (it.id == id) it.copy(tried = true) else it })
        }
        return done && still
    }

    /** The item goes (answered by the open app, or discarded). */
    fun remove(context: Context, id: String): Boolean =
        change(context) { now -> if (now.items.none { it.id == id }) null else Items(now.items.filterNot { it.id == id }, now.skip - id) }

    /** L6: the job leaves this one to the open app from now on. */
    fun openAppOnly(context: Context, id: String): Boolean = change(context) { now -> now.copy(skip = now.skip + id) }

    /** U1: the job's answer: kept for the next unlock, then the item goes (only while it is still kept). */
    @Synchronized
    fun answer(context: Context, answer: JobAnswer): Boolean {
        val now = items(context) ?: return false
        if (now.items.none { it.id == answer.id }) return true
        val answers = answers(context) ?: return false
        if (!SendSafe.put(context, SendSafe.ANSWERS, answersText(answers.filterNot { it.id == answer.id } + answer))) return false
        return remove(context, answer.id)
    }

    /** The job's answers not yet told; null when they cannot be opened. */
    @Synchronized
    fun answers(context: Context): List<JobAnswer>? {
        if (!SendSafe.has(context, SendSafe.ANSWERS)) return emptyList()
        return SendSafe.get(context, SendSafe.ANSWERS)?.let(::parseAnswers)
    }

    /** U1: the open app has made them into told lines. */
    fun forgetAnswers(context: Context) = SendSafe.remove(context, SendSafe.ANSWERS)

    /** The server's clock minus the phone's at the last start answer (Outbox I8 needs it before sending). */
    fun keepOffset(context: Context, seconds: Long): Boolean = SendSafe.put(context, SendSafe.CLOCK, JSONObject().put("offset_s", seconds).toString())

    fun offset(context: Context): Long? = SendSafe.get(context, SendSafe.CLOCK)?.let { text ->
        try {
            JSONObject(text).getLong("offset_s")
        } catch (e: JSONException) {
            null
        }
    }

    fun token(context: Context): SendToken? = SendSafe.get(context, SendSafe.TOKEN)?.let { text ->
        try {
            JSONObject(text).let { SendToken(it.getString("token"), it.getString("user"), it.getLong("issued_at")) }
        } catch (e: JSONException) {
            null
        }
    }

    fun keepToken(context: Context, token: SendToken): Boolean =
        SendSafe.put(context, SendSafe.TOKEN, JSONObject().put("token", token.token).put("user", token.user).put("issued_at", token.issuedAtMs).toString())

    /** J9, K9: the token goes (refused, ended, sign-out); the send copies stay for the open app. */
    fun forgetToken(context: Context) = SendSafe.remove(context, SendSafe.TOKEN)

    private fun itemsText(items: Items): String = JSONObject()
        .put("items", JSONArray().apply {
            for (item in items.items) put(
                JSONObject().put("id", item.id).put("method", item.method).put("doc", item.doc).put("key", item.key)
                    .put("user", item.user).put("made_at", item.madeAt).put("limit_ms", item.limitMs ?: JSONObject.NULL).put("tried", item.tried)
                    .put("header", item.header ?: JSONObject.NULL).put("own", item.own).put("offset_s", item.offsetS ?: JSONObject.NULL).put("online", item.online)
                    .put("args", JSONObject().apply { for ((name, value) in item.args) put(name, value ?: JSONObject.NULL) }),
            )
        })
        .put("skip", JSONArray(items.skip.sorted()))
        .toString()

    /** Null when what is stored cannot be read as send copies: nothing is sent from it. */
    private fun parseItems(text: String): Items? = try {
        val json = JSONObject(text)
        val list = json.getJSONArray("items")
        val items = (0 until list.length()).map { i ->
            val o = list.getJSONObject(i)
            val args = o.getJSONObject("args").let { a -> a.keys().asSequence().associateWith { k -> if (a.isNull(k)) null else a.getString(k) } }
            Pending(
                o.getString("id"), o.getString("method"), args, "", o.getString("doc"), o.getString("key"), o.getString("user"), o.getLong("made_at"),
                if (o.isNull("limit_ms")) null else o.getLong("limit_ms"), o.getBoolean("tried"), if (o.isNull("header")) null else o.getString("header"),
                o.getBoolean("own"), if (o.isNull("offset_s")) null else o.getLong("offset_s"), o.getBoolean("online"),
            )
        }
        val skip = json.getJSONArray("skip").let { s -> (0 until s.length()).map { s.getString(it) }.toSet() }
        Items(items, skip)
    } catch (e: JSONException) {
        null
    }

    private fun answersText(answers: List<JobAnswer>): String = JSONArray().apply {
        for (a in answers) put(
            JSONObject().put("id", a.id).put("kind", a.kind.name).put("outcome", a.outcome?.name ?: JSONObject.NULL)
                .put("code", a.code ?: JSONObject.NULL).put("sentence", a.sentence),
        )
    }.toString()

    private fun parseAnswers(text: String): List<JobAnswer>? = try {
        val list = JSONArray(text)
        (0 until list.length()).map { i ->
            val o = list.getJSONObject(i)
            JobAnswer(
                o.getString("id"),
                JobAnswer.Kind.valueOf(o.getString("kind")),
                if (o.isNull("outcome")) null else Outcome.valueOf(o.getString("outcome")),
                if (o.isNull("code")) null else o.getString("code"),
                o.getString("sentence"),
            )
        }
    } catch (e: JSONException) {
        null
    } catch (e: IllegalArgumentException) { // a kind or outcome this app does not know
        null
    }
}
