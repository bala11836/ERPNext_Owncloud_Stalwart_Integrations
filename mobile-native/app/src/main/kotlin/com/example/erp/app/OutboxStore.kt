package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.NextStep
import com.example.erp.core.Saver
import com.example.erp.core.Settled
import com.example.erp.core.Tasks
import com.example.erp.core.Told
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * The outbox on this phone (core `Outbox`, rules I1-I8): every save that is safe to send later, kept sealed in the
 * [Safe] with exactly what it sends, until the server answered it; and what the person is still to be told about the
 * ones that were answered while they were away. One sealed value, so it goes with the safe: at sign-out (after the
 * sign-out question listed it), at a key erase, a new key and another person's sign-in, and at `no_access` (Account).
 * Nothing is readable while the app is locked. Sending blocks: [flush] runs off the main thread, one run at a time.
 *
 * ponytail: one sealed JSON value for everything, the waiting selfie included (at most one own check-in a day, about
 * 0.5 MB at 1280 px). Split it by item if team captures (the next piece) make it large.
 */
class OutboxStore private constructor(private val app: Context) {
    private val safe = Safe(app)

    /** Whose items are sent and shown: the person signed in (Account sets it); null: nobody's. */
    @Volatile
    var user: () -> String? = { null }

    /** Goes up with every change, so the screens that read [waiting] and [told] are drawn again. */
    var changes by mutableIntStateOf(0)
        private set

    private class Kept(val items: List<Pending> = emptyList(), val told: List<Told> = emptyList(), val clock: Long? = null)

    /** The last opened value, by the stored text it came from (the same text is never opened twice). */
    private var memo: Pair<String, Kept>? = null

    private val running = AtomicBoolean(false)

    /** What the safe holds; nothing while the app is locked, or when what is stored was not sealed with this key. */
    @Synchronized
    private fun kept(): Kept {
        val text = safe.sealed(NAME) ?: return Kept()
        if (!Session.isOpen) return Kept()
        memo?.let { (from, value) -> if (from === text) return value }
        val opened = safe.get(NAME)?.let(::parse) ?: Kept()
        memo = text to opened
        return opened
    }

    @Synchronized
    private fun write(next: Kept): Boolean {
        val done = safe.put(NAME, text(next))
        if (done) changes++
        return done
    }

    /** I6, OB1: the signed-in person's items not answered yet, oldest first. Empty while locked. */
    val waiting: List<Pending> get() = changes.let { Outbox.order(kept().items, user()) }

    /** What the person is still to be told (OB2, OB3, I8). */
    val told: List<Told> get() = changes.let { kept().told }

    /** The server's clock minus the phone's, in seconds, at the last start answer; null before one (API.md "A time"). */
    val clockOffsetS: Long? get() = kept().clock

    /**
     * I1, I2: keeps [item] (once: an ID kept already stays as it is). False: the safe could not take it, or it is not a
     * save this outbox keeps (a decision, a sign-up, a registration, money: core `Outbox.ROUTES`), checked here as well.
     */
    @Synchronized
    fun keep(item: Pending): Boolean {
        if (!Outbox.keeps(item.method, item.args["action"])) return false
        val now = kept()
        if (now.items.any { it.id == item.id }) return true
        return write(Kept(now.items + item, now.told, now.clock))
    }

    /** The ID of the waiting item made for [key] on this screen, so the same action made again is the same request (I3). */
    fun idOf(key: String): String? = waiting.firstOrNull { it.key == key }?.id

    /** The screen itself got the final answer (or the person discarded it): the item goes, untold. */
    @Synchronized
    fun remove(id: String) {
        val now = kept()
        if (now.items.any { it.id == id }) write(Kept(now.items.filterNot { it.id == id }, now.told, now.clock))
    }

    /** The person read what they were told. */
    @Synchronized
    fun dismiss(id: String) {
        val now = kept()
        write(Kept(now.items, now.told.filterNot { it.id == id }, now.clock))
    }

    /** At every start answer: the offset an offline check-in sends (API.md `clock_offset_s`). */
    @Synchronized
    fun keepClock(seconds: Long) {
        val now = kept()
        if (now.clock != seconds) write(Kept(now.items, now.told, seconds))
    }

    /** OB7: the newest waiting own check-in's `<signed>.<signature>`, for the header; null when none waits. */
    fun pendingCheckIn(): String? = waiting.lastOrNull { it.header != null }?.header

    /** The memory goes with the safe (sign-out, another person): nothing of it is kept after the wipe. */
    @Synchronized
    fun forgetMemory() {
        memo = null
        changes++
    }

    /** Signed out by the server's word that the account may not use the app (`no_access`): the outbox goes. */
    @Synchronized
    fun forget() {
        safe.remove(NAME)
        forgetMemory()
    }

    @Synchronized
    private fun settle(item: Pending, told: Told) {
        val now = kept()
        write(Kept(now.items.filterNot { it.id == item.id }, now.told.filterNot { it.id == told.id } + told, now.clock))
    }

    /** I4: noted before the item leaves, so a stop in the middle asks `request_status` first. False: not noted. */
    @Synchronized
    private fun markTried(item: Pending): Boolean {
        if (item.tried) return true
        val now = kept()
        return write(Kept(now.items.map { if (it.id == item.id) it.copy(tried = true) else it }, now.told, now.clock))
    }

    /**
     * Sends what waits (I4, I7, I8, OB1-OB5), through [writer] and [reader] of the sign-in that is open now, so nothing
     * goes under another person's sign-in. Asked again a few times while the server says `in_progress`. Blocks.
     */
    fun flush(writer: Transport, reader: Transport, tracer: Tracer, now: () -> Long = System::currentTimeMillis, pause: (Long) -> Unit = Thread::sleep) {
        if (!running.compareAndSet(false, true)) return
        try {
            for (round in 1..ROUNDS) {
                if (!once(writer, reader, tracer, now) || round == ROUNDS) return
                pause(AGAIN_MS)
            }
        } finally {
            running.set(false)
        }
    }

    /** One pass over what waits; true when something waits for `in_progress` (or a server failure) and is asked again soon. */
    private fun once(writer: Transport, reader: Transport, tracer: Tracer, now: () -> Long): Boolean {
        val me = user() ?: return false
        val held = mutableSetOf<String>()
        var keepDays = Requests.KEEP_DAYS
        var again = false
        for (item in Outbox.order(kept().items, me)) {
            // I7: a document's later items wait for the one before them.
            if (item.doc in held) continue
            if (item.tried) {
                val reply = reader.call(Requests.STATUS, Requests.statusArgs(item.id), UUID.randomUUID().toString())
                // OB5: no signal, signed out or locked: nothing more this run.
                if (reply is Reply.NoConnection || (reply is Reply.Answer && (reply.status == 401 || reply.status in 300..399))) return again
                // Q14: nothing is decided from an answer that cannot be read.
                val status = Requests.status(reply)
                if (status == null) {
                    held += item.doc
                    continue
                }
                keepDays = status.keepDays
                when (status.next) {
                    NextStep.TAKE_THE_FIRST_ANSWER -> { settle(item, Told(item.id, Outbox.doneWords(item), ok = true)); continue }
                    NextStep.ASK_AGAIN_LATER -> { held += item.doc; again = true; continue }
                    NextStep.SEND_AGAIN_UNCHANGED -> Unit
                }
            }
            // I8: never sent past its limit (the server would do it again, or refuse it); the person is told what to do.
            if (Outbox.tooOld(item, now(), keepDays)) { settle(item, Told(item.id, Outbox.tooOldWords(item), ok = false)); continue }
            if (!markTried(item)) return again
            // A task's refusal by its rules is an answer with `ok: false` (Tasks R78): read as the refusal it is.
            val codes = RefusalCodes(if (item.method == Tasks.ADD || item.method == Tasks.ACT) Tasks.okFirst(writer) else writer)
            val result = Saver(tracer, codes).save(item.id, item.what, item.method, item.args)
            when (val settled = Outbox.settle(item, result, codes.take(item.id))) {
                is Settled.Done -> settle(item, settled.told)
                is Settled.Keep -> {
                    if (settled.stop) return again
                    held += item.doc
                    again = true
                }
            }
        }
        return again
    }

    companion object {
        /** The safe's name of the outbox. The safe binds each value to its name. */
        const val NAME = "outbox"

        /** `in_progress`: asked again this often in one run, this far apart. */
        private const val ROUNDS = 3
        private const val AGAIN_MS = 5_000L

        @SuppressLint("StaticFieldLeak") // the application's context only
        @Volatile
        private var one: OutboxStore? = null

        fun of(context: Context): OutboxStore = one ?: synchronized(this) { one ?: OutboxStore(context.applicationContext).also { one = it } }

        private fun text(kept: Kept): String = JSONObject()
            .put("items", JSONArray().apply {
                for (item in kept.items) put(
                    JSONObject().put("id", item.id).put("method", item.method).put("what", item.what).put("doc", item.doc).put("key", item.key)
                        .put("user", item.user).put("made_at", item.madeAt).put("limit_ms", item.limitMs ?: JSONObject.NULL).put("tried", item.tried)
                        .put("header", item.header ?: JSONObject.NULL)
                        .put("args", JSONObject().apply { for ((name, value) in item.args) put(name, value ?: JSONObject.NULL) }),
                )
            })
            .put("told", JSONArray().apply { for (each in kept.told) put(JSONObject().put("id", each.id).put("sentence", each.sentence).put("ok", each.ok)) })
            .put("clock", kept.clock ?: JSONObject.NULL)
            .toString()

        /** Null when what the safe holds cannot be read as an outbox: nothing is sent from it. */
        private fun parse(text: String): Kept? = try {
            val json = JSONObject(text)
            val items = json.getJSONArray("items").let { list ->
                (0 until list.length()).map { i ->
                    val o = list.getJSONObject(i)
                    val args = o.getJSONObject("args").let { a -> a.keys().asSequence().associateWith { k -> if (a.isNull(k)) null else a.getString(k) } }
                    Pending(
                        o.getString("id"), o.getString("method"), args, o.getString("what"), o.getString("doc"), o.getString("key"), o.getString("user"),
                        o.getLong("made_at"), if (o.isNull("limit_ms")) null else o.getLong("limit_ms"), o.getBoolean("tried"), if (o.isNull("header")) null else o.getString("header"),
                    )
                }
            }
            val told = json.getJSONArray("told").let { list -> (0 until list.length()).map { i -> list.getJSONObject(i).let { Told(it.getString("id"), it.getString("sentence"), it.getBoolean("ok")) } } }
            Kept(items, told, if (json.isNull("clock")) null else json.getLong("clock"))
        } catch (e: JSONException) {
            null
        }
    }
}

/**
 * I6: over the bottom of the open app: "Saved on this phone, N waiting to send." while anything waits, and each answer
 * the person has not read yet, with OK. Shown only inside the open app (rule 7: past the offline hours nothing is).
 */
@Composable
fun OutboxLines(outbox: OutboxStore, modifier: Modifier = Modifier) {
    val waiting = outbox.waiting
    val told = outbox.told
    if (waiting.isEmpty() && told.isEmpty()) return
    Column(modifier) {
        told.firstOrNull()?.let { each ->
            if (!each.ok) RefusalBuzz(each.sentence)
            LineBar(each.sentence, "OK", { outbox.dismiss(each.id) }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        }
        if (waiting.isNotEmpty()) Notice(StatusKind.WAIT, Outbox.line(waiting.size), Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
    }
}

/** The sign-out question's part about what waits (I2): the count, and with [list] what each is. Null: nothing waits. */
internal fun unsentWords(waiting: List<Pending>, list: Boolean): String? = when {
    waiting.isEmpty() -> null
    !list -> "${waiting.size} saved on this phone not sent yet. Signing out erases them."
    else -> "Not sent yet, and erased by signing out: " + waiting.joinToString("; ") { it.what } + "."
}
