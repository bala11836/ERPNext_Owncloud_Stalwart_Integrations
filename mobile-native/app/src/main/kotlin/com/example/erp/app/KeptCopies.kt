package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Copy
import com.example.erp.core.OfflineCopies
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.asContextElement
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject

/**
 * Offline copies for reading (b34; rules and path table in core `OfflineCopies`): the screens' reads of what the person
 * already sees are kept after a good, complete answer, sealed in the safe's own file ([Safe.COPIES]) with the data key,
 * each named by the signed-in user and the call with its arguments, and handed back without a connection. Only inside an
 * [OfflineReads.read]: any other call through [around] goes to the server as before, kept and served never.
 *
 * @param user whose data the phone holds ([Account.user]); null: nobody's, nothing kept or shown.
 * @param signIn which sign-in this is ([Account.signInNumber]): an answer of an earlier one is never written.
 * @param hidden past the offline hours (B46, [Account.copiesHidden]): no copy is shown.
 * @param serverNow the server's time now ([Account.serverNow]): the time a kept answer is of.
 */
internal class KeptCopies(
    context: Context,
    private val user: () -> String?,
    private val signIn: () -> Int,
    val hidden: () -> Boolean,
    private val serverNow: () -> Long,
) {
    private val safe = Safe(context, Safe.COPIES)
    private val app = context.applicationContext

    /** [reader] with the copies: OC1 keeps a good answer (once the screen's read is whole), OC3 to OC5 hand one back. */
    fun around(reader: Transport): Transport = Transport { method, args, id ->
        val batch = OfflineReads.current()
        val who = user()
        if (batch == null || who == null || !OfflineCopies.keeps(method, args)) return@Transport reader.call(method, args, id)
        val made = signIn()
        val name = OfflineCopies.name(who, method, args)
        val live = reader.call(method, args, id)
        OfflineCopies.keepable(live)?.let { fields ->
            val at = serverNow()
            batch.stage { keep(name, fields, at, made) }
        }
        val offline = live is Reply.NoConnection
        val (shown, at) = OfflineCopies.answer(live, if (offline && signIn() == made) copy(name) else null, offline && hidden())
        at?.let(batch::served)
        shown
    }

    /** OC1, OC9: one copy written, the oldest dropped past the total; a copy too large is not kept, nor its older one. */
    @Synchronized
    private fun keep(name: String, fields: Map<String, String?>, at: Long, made: Int) {
        // The sign-in changed while the read was on its way: nothing of the earlier one is written (OC7, OC8).
        if (signIn() != made || !Session.isOpen) return
        val text = JSONObject().put("at", at).put("fields", JSONObject().apply { for ((key, value) in fields) put(key, value ?: JSONObject.NULL) }).toString()
        // Without its list (none yet, or damaged) the copies cannot be counted for the cap: any there go, and the list
        // starts again (fails closed; on the first copy the file is empty anyway).
        val index = index() ?: emptyMap<String, Pair<Long, Int>>().also { wipe(app) }
        if (!OfflineCopies.fits(text.length)) {
            safe.remove(name)
            writeIndex(index - name)
            return
        }
        if (!safe.put(name, text)) return // locked, or the phone could not write it: nothing is believed kept
        val all = index + (name to (at to text.length))
        val gone = OfflineCopies.drop(all, name)
        gone.forEach(safe::remove)
        writeIndex(all - gone.toSet())
    }

    /** The kept copy named [name]; null when there is none, the app is locked, or it is damaged (then it goes). */
    @Synchronized
    fun copy(name: String): Copy? {
        val text = safe.get(name) ?: return null
        return read(text) ?: null.also { safe.remove(name) }
    }

    private fun index(): Map<String, Pair<Long, Int>>? {
        val text = safe.get(INDEX) ?: return null
        return try {
            val json = JSONObject(text)
            json.keys().asSequence().associateWith { key -> json.getJSONObject(key).let { it.getLong("at") to it.getInt("size") } }
        } catch (e: JSONException) {
            null
        }
    }

    private fun writeIndex(index: Map<String, Pair<Long, Int>>) {
        safe.put(INDEX, JSONObject().apply { for ((key, value) in index) put(key, JSONObject().put("at", value.first).put("size", value.second)) }.toString())
    }

    companion object {
        private const val INDEX = "copies-index"

        /** A kept copy's text read strictly: its time and every field as text or null; anything else is no copy. */
        internal fun read(text: String): Copy? {
            return try {
                val json = JSONObject(text)
                val fields = json.getJSONObject("fields")
                val values = HashMap<String, String?>()
                for (key in fields.keys()) values[key] = if (fields.isNull(key)) null else fields.get(key) as? String ?: return null
                Copy(json.getLong("at"), values)
            } catch (e: JSONException) {
                null
            }
        }

        /** OC7: every copy goes (also while locked: removing needs no key). [Safe.wipe] does it too. */
        fun wipe(context: Context) = Safe.clear(context, Safe.COPIES)

        @SuppressLint("StaticFieldLeak") // holds only the application's context
        @Volatile
        private var one: KeptCopies? = null

        /** The app's one store, bound to [account]: whose data, which sign-in, the offline hours, the server's time. */
        fun of(context: Context, account: Account): KeptCopies = one ?: synchronized(this) {
            one ?: KeptCopies(context.applicationContext, { account.user }, { account.signInNumber }, account::copiesHidden, account::serverNow)
                .also { one = it; OfflineReads.hiddenRule = it.hidden }
        }
    }
}

/** A screen's read and the server's time of the oldest kept copy in it; null: all of it came from the server now. */
class KeptRead<T>(val value: T, val asOf: Long?)

/**
 * One screen's read (b34): the copies kept and handed back during it. Its good answers are written only when the screen's
 * read is whole ([read]'s `good`), so an unreadable or partial answer is never kept (OC2).
 */
internal object OfflineReads {
    class Batch {
        private val staged = mutableListOf<() -> Unit>()

        /** The server's time of the oldest copy handed back in this read; null: none. */
        @Volatile
        var asOf: Long? = null
            private set

        @Synchronized
        fun stage(write: () -> Unit) {
            staged += write
        }

        @Synchronized
        fun served(at: Long) {
            asOf = minOf(asOf ?: at, at)
        }

        @Synchronized
        fun commit() {
            staged.forEach { it() }
            staged.clear()
        }
    }

    private val now = ThreadLocal<Batch?>()

    fun current(): Batch? = now.get()

    /** Inside a read: some of its answers so far came from a copy (a copy is never a sync with the server). */
    val fromCopy: Boolean get() = now.get()?.asOf != null

    /** OC5: past the offline hours ([KeptCopies.hidden]); nothing kept is shown. False where no store is set up (tests). */
    @Volatile
    var hiddenRule: () -> Boolean = { false }

    fun hidden(): Boolean = hiddenRule()

    /**
     * [block] off the main thread, its calls (also those of its child coroutines) in one batch: the good answers are kept
     * when [good] says the read is whole; the copies handed back give the time it is of.
     */
    suspend fun <T> read(good: (T) -> Boolean, block: suspend () -> T): KeptRead<T> {
        val batch = Batch()
        return withContext(Dispatchers.IO + now.asContextElement(batch)) {
            val value = block()
            if (good(value)) batch.commit()
            KeptRead(value, batch.asOf)
        }
    }
}

/**
 * A screen shown from a kept copy ([asOf] set; OC3, OC5): one line at the top, icon and words, "No connection. Shown as of
 * today, 10:42.", with Try again; past the offline hours nothing kept is shown, only why. [asOf] null: [content] alone.
 * [fill]: [content] takes the whole screen (a screen with its own scrolling); else it follows inside the caller's column.
 */
@Composable
internal fun KeptCopy(asOf: Long?, onAgain: () -> Unit, fill: Boolean = false, content: @Composable () -> Unit) {
    // The same layout with or without a copy, so [content] keeps its state (and its readings) when a copy comes or goes.
    val hidden by produceState(asOf != null && OfflineReads.hidden(), asOf) {
        while (asOf != null) {
            value = OfflineReads.hidden()
            delay(30_000)
        }
        value = false
    }
    val line = @Composable { modifier: Modifier ->
        when {
            asOf == null -> Unit
            hidden -> ActionMessage(StatusKind.NONE, OfflineCopies.HIDDEN, "Try again", onAgain, modifier)
            else -> Row(modifier, horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Status(StatusKind.NONE, OfflineCopies.line(asOfTime(asOf), LocalDateTime.now()), Modifier.weight(1f))
                SmallAction("Try again", onAgain)
            }
        }
    }
    if (fill) Column(Modifier.fillMaxSize()) {
        line(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        if (!hidden) Box(Modifier.weight(1f)) { content() }
    } else {
        line(Modifier)
        if (!hidden) content()
    }
}

/** b34: where a screen is shown from a kept copy, its change buttons say these instead; nothing is sent. */
internal const val NEEDS_CONNECTION_DECIDE = "Needs a connection. Nothing can be decided now."
internal const val NEEDS_CONNECTION_END = "Needs a connection. Nothing can be ended now."
internal const val NEEDS_CONNECTION_SEND = "Needs a connection. Nothing can be sent now."

/** A kept copy's time on the phone's clock face. */
internal fun asOfTime(at: Long): LocalDateTime = Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()).toLocalDateTime()
