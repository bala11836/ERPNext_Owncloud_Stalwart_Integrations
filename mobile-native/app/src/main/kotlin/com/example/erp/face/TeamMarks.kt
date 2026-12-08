package com.example.erp.face

import android.content.Context
import android.util.Log
import com.example.erp.app.OutboxStore
import com.example.erp.app.Session
import com.example.erp.core.CaptureAnswer
import com.example.erp.core.Pending
import com.example.erp.core.Settled
import com.example.erp.core.Transport
import com.example.erp.core.WholeSync
import com.example.erp.core.MarkRow
import com.example.erp.core.MarkState
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Seal
import com.example.erp.core.TeamMark
import com.example.erp.core.TeamOffline
import java.io.File
import java.io.IOException
import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * The team marks made without signal, on this phone (core `TeamOffline`, X rows): one sealed file per waiting mark
 * with exactly what its sync sends, the photo included (I3), and one sealed file of the rows that are checking or
 * still to be told. Both sealed with the app's data key (the fingerprint) and bound to their names, in PhoneFaces'
 * no-backup folder, so every wipe of the faces deletes them too (sign-out, another person, a key erase, the server's
 * wipe; never the time limit, which only hides them: X7). Nothing is readable while the app is locked (X27). Every
 * write goes through [PhoneFaces.unlessWiped] with the token taken before it, so nothing lands after a wipe.
 *
 * Sending is b35's outbox (one queue for the whole app): each waiting mark is one `Pending` there (C12) holding only
 * its `capture_id`; the outbox orders it, asks `request_status` before a resend, keeps it across restarts and lists
 * it at sign-out. [Sender] sends the exact kept bytes and reads the answer per capture. Here: keeping, reading, the
 * answers of a sync and of `face_capture_states`, and what My team shows.
 */
object TeamMarks {
    private const val TAG = "TeamMarks"
    private const val DIR = "team-marks"
    private const val ROWS = "rows"
    private const val SEALED = ".sealed"

    /** The running time (ms) of the last failed check without signal; a session is open for [SESSION_MS] after it. */
    @Volatile
    internal var lastFailedCheck: Long? = null
    private const val SESSION_MS = 30 * 60_000L

    /** A failed check without signal was made now (X2): the closing sync waits ([markingNow]). */
    fun failedCheck() {
        lastFailedCheck = System.nanoTime() / 1_000_000
    }

    /**
     * A marking session without signal is open: its failed checks would be older than a complete sync sent now, so
     * the server would refuse them (`attempt_too_old`). ponytail: a fixed 30 minutes; tie it to the screen if needed.
     */
    fun markingNow(): Boolean = lastFailedCheck?.let { System.nanoTime() / 1_000_000 - it < SESSION_MS } == true

    /** Goes up with every change, so My team draws its rows again. */
    val changes = MutableStateFlow(0)

    /** Inside PhoneFaces' folder: a wipe of the faces deletes it whole (PhoneFaces.wipe). */
    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, "face-phone/$DIR")

    private fun file(context: Context, name: String) = File(dir(context), name + SEALED)

    /**
     * Sealed under "team-marks/<name>": a file moved to another name does not open. Written whole to a new file and
     * swapped in at once (as AppKey: `File.renameTo` refuses an existing target on some systems), so a stop half-way
     * leaves the old file whole.
     */
    private fun write(context: Context, name: String, text: String) {
        val key = Session.withKey { it.copyOf() } ?: throw IOException("the app is locked")
        val sealed = try { Seal.seal(key, "$DIR/$name", text.toByteArray()) } finally { key.fill(0) }
        dir(context).mkdirs()
        val f = file(context, name)
        val next = File(f.parentFile, f.name + ".new")
        try {
            java.io.FileOutputStream(next).use { out ->
                out.write(sealed)
                out.fd.sync()
            }
            java.nio.file.Files.move(next.toPath(), f.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
        } catch (e: IOException) {
            next.delete()
            throw e
        }
    }

    /** The opened text; null when there is none, the app is locked, or it does not open ([damaged] is then called). */
    private fun read(context: Context, name: String, damaged: () -> Unit): String? {
        val f = file(context, name)
        if (!f.exists()) return null
        // A read that fails now (the storage busy) deletes nothing: it is read again next time.
        val bytes = try { f.readBytes() } catch (e: IOException) { Log.e(TAG, "a kept file could not be read now", e); return null }
        if (!Session.isOpen) return null
        val open = Session.withKey { Seal.open(it, "$DIR/$name", bytes) ?: ByteArray(0) } ?: return null
        if (open.isEmpty()) { damaged(); return null }
        return String(open, Charsets.UTF_8)
    }

    private fun names(context: Context): List<String> =
        dir(context).list().orEmpty().filter { it.endsWith(SEALED) }.map { it.removeSuffix(SEALED) }.filter { it != ROWS }.sorted()

    /** True when any mark waits to be sent (no key needed): no complete sync is sent then (X29). */
    fun anyWaiting(context: Context): Boolean = names(context).isNotEmpty()

    /** The rows that are checking or still to be told; nothing while locked. A damaged list goes (X31). */
    private fun storedRows(context: Context): List<MarkRow> {
        var bad = false
        val text = read(context, ROWS) { bad = true }
        val rows = text?.let { TeamOffline.rows(jsonOf(it)) }
        if (bad || (text != null && rows == null)) {
            Log.e(TAG, "the kept rows could not be read; deleted")
            file(context, ROWS).delete()
        }
        return rows.orEmpty()
    }

    /** The waiting marks, oldest first, and the names of the files that do not open (X31); nothing while locked. */
    private fun storedMarks(context: Context): Pair<List<TeamMark>, List<String>> {
        val damaged = mutableListOf<String>()
        val marks = names(context).mapNotNull { name ->
            var bad = false
            val text = read(context, name) { bad = true }
            val mark = text?.let { TeamOffline.mark(jsonOf(it)) }
            if (bad || (text != null && mark == null)) damaged += name
            mark
        }
        return marks.sortedBy { it.takenAtMs } to damaged
    }

    /**
     * One read of both, with a row for each damaged mark (X31), written when the token still holds. [user]: the person
     * signed in (another person's sign-in wipes everything, so every kept mark is theirs), else that of another mark.
     */
    private fun stored(context: Context, token: Int, user: String?): Pair<List<TeamMark>, List<MarkRow>> {
        val (marks, damaged) = storedMarks(context)
        var rows = storedRows(context)
        val who = user ?: marks.firstOrNull()?.user ?: rows.firstOrNull()?.user
        // X31: a damaged mark goes only once a row says so (traced without names), timed on the proven clock; while the
        // time cannot be proven it stays as it is and is looked at again next time.
        val now = if (damaged.isEmpty() || who == null) null else PhoneFaces.provenNowMs(context)
        if (now != null && who != null) {
            // Only its words are shown, on every site (ANY_SITE); the rest of a damaged mark is unknown.
            val told = rows + damaged.map {
                MarkRow(UUID.randomUUID().toString(), who, "?", "?", TeamOffline.ANY_SITE, "?", java.time.LocalDate.ofEpochDay(0), now, MarkState.NOT_RECORDED, TeamOffline.DAMAGED)
            }
            val done = PhoneFaces.unlessWiped(token) {
                write(context, ROWS, TeamOffline.rowsText(told))
                for (name in damaged) file(context, name).delete()
                true
            } == true
            if (done) {
                Log.e(TAG, "${damaged.size} waiting mark(s) could not be read; deleted")
                rows = told
                changes.value++
            }
        }
        return marks to rows
    }

    /**
     * X1, X10: keeps [mark] sealed, unless the same worker, site, shift and day is already waiting or checking. True
     * when kept now; false when not (locked, a wipe since [token], the phone could not write it, or already there).
     */
    fun keep(context: Context, mark: TeamMark, token: Int, limitDays: Int): Boolean {
        val kept = PhoneFaces.unlessWiped(token) {
            val (marks, rows) = stored(context, token, mark.user)
            if (marks.any { it.key == mark.key } || TeamOffline.open(rows, mark.key) != null) return@unlessWiped false
            try {
                write(context, mark.captureId, TeamOffline.text(mark))
            } catch (e: IOException) {
                Log.e(TAG, "a mark could not be kept", e)
                return@unlessWiped false
            }
            // The outbox item: the order, the resend rules and the sign-out list are the outbox's. Not kept: the file goes too.
            val item = Pending(
                mark.requestId, TeamOffline.SYNC, mapOf(CAPTURE to mark.captureId), TeamOffline.what(mark.name), mark.key, mark.key, mark.user,
                System.currentTimeMillis(), limitMs = limitDays * TeamOffline.DAY,
            )
            OutboxStore.of(context).keep(item).also { if (!it) file(context, mark.captureId).delete() }
        } == true
        if (kept) changes.value++
        return kept
    }

    /**
     * What My team shows of [user]'s marks: the waiting ones first, then checking and told. Nothing while locked (X27),
     * past the days without an answer or while the clock is not proven (X7: hidden and locked, still sent at the next
     * contact), and nothing of another person (X23). Off the main thread: it opens every kept file.
     */
    fun shown(context: Context, user: String?): List<MarkRow> {
        if (user == null || !Session.isOpen || !PhoneFaces.inTime(context)) return emptyList()
        val (marks, rows) = stored(context, PhoneFaces.wipeToken(), user)
        return (marks.map(TeamOffline::row) + rows).filter { it.user == user }
    }

    /** The person read a told row: it goes. A waiting or checking row stays. */
    fun dismiss(context: Context, captureId: String) {
        val token = PhoneFaces.wipeToken()
        PhoneFaces.unlessWiped(token) {
            val rows = storedRows(context)
            val next = rows.filterNot { it.captureId == captureId && !it.open }
            if (next.size != rows.size) write(context, ROWS, TeamOffline.rowsText(next))
        }
        changes.value++
    }

    /**
     * X12 to X16, X19, X20, X28: [answers] (of a sync or of `face_capture_states`) applied: a mark the server took
     * becomes a checking or told row and its file (the photo) goes; `limit_reached` keeps it with a new request ID.
     * [nowMs]: a true time (rows older than the server keeps requests go).
     */
    fun settle(context: Context, answers: List<CaptureAnswer>, token: Int, nowMs: Long) {
        PhoneFaces.unlessWiped(token) {
            val (marks, rows) = stored(context, token, null)
            val applied = TeamOffline.apply(marks, rows, answers, nowMs) { UUID.randomUUID().toString() }
            // The rows first: a stop before the files go leaves a mark that is sent again and answered `repeated`.
            write(context, ROWS, TeamOffline.rowsText(applied.rows))
            val left = applied.waiting.associateBy { it.captureId }
            for (m in marks) {
                val now = left[m.captureId]
                if (now == null) file(context, m.captureId).delete()
                else if (now.requestId != m.requestId) write(context, m.captureId, TeamOffline.text(now))
            }
        }
        changes.value++
    }

    /**
     * X13, X14, X28: `face_capture_states` for the rows still checking (at most 100 at a time), then [settle]. Off the
     * main thread. Nothing changes without a readable answer.
     */
    fun check(context: Context, line: FaceLine, token: Int, nowMs: Long) {
        if (!Session.isOpen || !line.sameSignIn()) return
        val ids = storedRows(context).filter { it.state == MarkState.CHECKING }.map { it.captureId }.take(Requests.MOST_CAPTURES)
        val args = Requests.captureStatesArgs(ids) ?: return
        val reply = line.transport.call(Requests.CAPTURE_STATES, args, UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status !in 200..299) {
            Log.i(TAG, "face_capture_states: no answer to read (${(reply as? Reply.Answer)?.fields?.get("code")})")
            return
        }
        val answers = TeamOffline.states(reply.fields, ::jsonOf)
        if (answers == null) {
            Log.e(TAG, "face_capture_states: the answer could not be read")
            return
        }
        settle(context, answers, token, nowMs)
    }

    private const val CAPTURE = "capture_id"

    /**
     * The outbox's sender of team marks (C12): the kept bytes of one mark, sent as its `face_sync` (`complete: false`),
     * its answer read per capture (X12 to X21, TM-S2, TM-S3). Runs inside the outbox's run, off the main thread.
     */
    class Sender(private val context: Context) : OutboxStore.Sender {
        override fun send(item: Pending, writer: Transport): Settled {
            if (!Session.isOpen) return Settled.Keep(stop = true)
            val token = PhoneFaces.wipeToken()
            val id = item.args[CAPTURE]
            // Its file went (a wipe, or already settled): the outbox item goes too, untold (the rows tell).
            val mark = stored(context, token, item.user).first.firstOrNull { it.captureId == id } ?: return Settled.Replaced(null)
            val reply = writer.call(TeamOffline.SYNC, TeamOffline.syncArgs(PhoneFaces.deviceId(context), mark.copy(requestId = item.id)), item.id)
            if (reply !is Reply.Answer || reply.status == 401 || reply.status in 300..399) return Settled.Keep(stop = true)
            if (reply.status !in 200..299) {
                val code = reply.fields["code"]
                return when (TeamOffline.whole(reply.status, code)) {
                    WholeSync.WIPE -> Settled.Keep(stop = true).also { PhoneFaces.refusedFace(context, reply) }
                    WholeSync.KEEP -> Settled.Keep(stop = false)
                    WholeSync.STOP -> Settled.Keep(stop = true)
                    WholeSync.NEW_ID -> again(mark, item, token).also { Log.e(TAG, "a team mark's request ID was refused: $code") }
                    WholeSync.DROP -> {
                        PhoneFaces.unlessWiped(token) {
                            write(context, ROWS, TeamOffline.rowsText(storedRows(context) + TeamOffline.dropped(mark, code, reply.fields["message"])))
                            file(context, mark.captureId).delete()
                        }
                        changes.value++
                        Settled.Replaced(null)
                    }
                }
            }
            // Nothing is decided from an answer that cannot be read: kept, and `request_status` is asked next time.
            val answer = TeamOffline.syncAnswer(reply.fields, ::jsonOf) ?: return Settled.Keep(stop = false).also { Log.e(TAG, "a team sync's answer could not be read") }
            if (!PhoneFaces.answered(context, reply.fields)) return Settled.Keep(stop = true)
            settle(context, answer.captures, token, PhoneFaces.provenNowMs(context) ?: System.currentTimeMillis())
            // X19, X20: not named in the answer, or `limit_reached`: sent again with a new request ID, the same bytes.
            val left = stored(context, token, item.user).first.firstOrNull { it.captureId == mark.captureId } ?: return Settled.Replaced(null)
            return if (left.requestId != item.id) Settled.Replaced(item.copy(id = left.requestId, tried = false)) else again(left, item, token)
        }

        /** TM-S3: the server answered this sync before (often Checking): it is checking now; `face_capture_states` tells the rest. */
        override fun answered(item: Pending): Settled {
            val id = item.args[CAPTURE] ?: return Settled.Replaced(null)
            settle(context, listOf(CaptureAnswer(id, null, null, "Checking", null, null, null, null)), PhoneFaces.wipeToken(), PhoneFaces.provenNowMs(context) ?: System.currentTimeMillis())
            return Settled.Replaced(null)
        }

        /** X17: too old to send: its file goes, and its row says who records the day (nothing kept past the limits). */
        override fun gone(item: Pending) {
            val token = PhoneFaces.wipeToken()
            val mark = stored(context, token, item.user).first.firstOrNull { it.captureId == item.args[CAPTURE] } ?: return
            PhoneFaces.unlessWiped(token) {
                write(context, ROWS, TeamOffline.rowsText(storedRows(context) + TeamOffline.row(mark).copy(state = MarkState.NOT_RECORDED, words = TeamOffline.tooOldWords(mark.name))))
                file(context, mark.captureId).delete()
            }
            changes.value++
        }

        /** The same mark under a new request ID (its kept file rewritten first), for the outbox to send later. */
        private fun again(mark: TeamMark, item: Pending, token: Int): Settled {
            val next = TeamOffline.again(mark, UUID.randomUUID().toString())
            val done = PhoneFaces.unlessWiped(token) { write(context, mark.captureId, TeamOffline.text(next)); true } == true
            return if (done) Settled.Replaced(item.copy(id = next.requestId, tried = false)) else Settled.Replaced(null)
        }
    }

    /**
     * G4 (X24): before a wipe the server ordered (the role ended), an empty probe first; the waiting marks go up only
     * when it is not refused `phone_revoked`, so a removed phone uploads nothing.
     */
    fun lastSync(context: Context, writer: Transport, reader: Transport, tracer: com.example.erp.core.Tracer, sameSignIn: () -> Boolean, progress: () -> Unit) {
        if (!sameSignIn() || !anyWaiting(context)) return
        val id = UUID.randomUUID().toString()
        val probe = writer.call(TeamOffline.SYNC, TeamOffline.emptySync(PhoneFaces.deviceId(context), id) + ("complete" to "false"), id)
        progress()
        if (!TeamOffline.uploadBeforeWipe((probe as? Reply.Answer)?.fields?.get("code")) || !sameSignIn()) return
        OutboxStore.of(context).flush(writer, reader, tracer)
    }

    /**
     * X1-X4: the faces held on this phone for the face check without signal, with the server's limits and the
     * strangers of the face files (none loaded: nobody is recognised, Rules C6); null when no faces may be used now.
     */
    fun heldMatch(context: Context): com.example.erp.core.HeldMatch? {
        val set = PhoneFaces.faces(context) ?: return null
        val limits = PhoneFaces.held(context)?.answer?.limits ?: return null
        val strangers = FaceKit.engine?.strangers?.aura?.toList().orEmpty()
        return com.example.erp.core.HeldMatch(set.workers.mapValues { it.value.templates }, strangers, limits, set.modelId, set.standing)
    }

    /**
     * X1, X9, X10, X17: one mark made without signal, frozen with the proven time and kept; the sentence to show.
     * Off the main thread.
     */
    fun keepOffline(context: Context, user: String, m: com.example.erp.app.OfflineMark): Pair<Boolean, String> {
        val name = m.worker.employeeName
        val limits = PhoneFaces.held(context)?.answer?.limits
        val set = PhoneFaces.faces(context)
        val serverNow = PhoneFaces.serverNow(context)
        val now = PhoneFaces.provenNowMs(context)
        if (limits == null || set == null || serverNow == null || now == null) return false to (PhoneFaces.closedWords(context) ?: TeamOffline.NOT_KEPT)
        if (!PhoneFaces.syncFresh(context)) return false to com.example.erp.core.FacePicks.stopWords(limits.daysWithoutSyncStop)
        val mark = TeamOffline.freeze(
            UUID.randomUUID().toString(), UUID.randomUUID().toString(), user, m.worker.employee, name, m.site, m.shift, m.photo, m.place,
            java.time.LocalDateTime.now(), serverNow, now, m.mark, m.failedAt, set.modelId,
        ) ?: return false to TeamOffline.NOT_KEPT
        if (shown(context, user).any { it.open && it.key == mark.key }) return false to TeamOffline.alreadyWords(name)
        return if (keep(context, mark, PhoneFaces.wipeToken(), TeamOffline.ageLimitDays(limits))) true to TeamOffline.keptWords(name, mark.handMark) else false to TeamOffline.NOT_KEPT
    }
}
