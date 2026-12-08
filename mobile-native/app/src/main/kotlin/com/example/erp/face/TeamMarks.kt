package com.example.erp.face

import android.content.Context
import android.util.Log
import com.example.erp.app.Session
import com.example.erp.core.CaptureAnswer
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
 * Sending a waiting mark (with `request_status` first, in order, across restarts) is the outbox's (phase 2); here:
 * keeping, reading, the answers of a sync and of `face_capture_states`, and what My team shows.
 */
object TeamMarks {
    private const val TAG = "TeamMarks"
    private const val DIR = "team-marks"
    private const val ROWS = "rows"
    private const val SEALED = ".sealed"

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

    /**
     * The waiting marks, oldest first; nothing while locked. X31: a file that does not open or read goes, and a row
     * says so (traced without names).
     */
    private fun storedMarks(context: Context): Pair<List<TeamMark>, Int> {
        var damaged = 0
        val marks = names(context).mapNotNull { name ->
            var bad = false
            val text = read(context, name) { bad = true }
            val mark = text?.let { TeamOffline.mark(jsonOf(it)) }
            if (bad || (text != null && mark == null)) {
                Log.e(TAG, "a waiting mark could not be read; deleted")
                file(context, name).delete()
                damaged++
            }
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
        if (damaged > 0) {
            val user = user ?: marks.firstOrNull()?.user ?: rows.firstOrNull()?.user
            if (user != null) {
                // Only its words are shown; the rest of a damaged mark is unknown. Its time is the phone's, only so it goes
                // with the other old rows (TeamOffline.apply).
                rows = rows + List(damaged) {
                    MarkRow(UUID.randomUUID().toString(), user, "?", "?", "?", "?", java.time.LocalDate.ofEpochDay(0), System.currentTimeMillis(), MarkState.NOT_RECORDED, TeamOffline.DAMAGED)
                }
                PhoneFaces.unlessWiped(token) { write(context, ROWS, TeamOffline.rowsText(rows)) }
            }
            changes.value++
        }
        return marks to rows
    }

    /**
     * X1, X10: keeps [mark] sealed, unless the same worker, site, shift and day is already waiting or checking. True
     * when kept now; false when not (locked, a wipe since [token], the phone could not write it, or already there).
     */
    fun keep(context: Context, mark: TeamMark, token: Int): Boolean {
        val kept = PhoneFaces.unlessWiped(token) {
            val (marks, rows) = stored(context, token, mark.user)
            if (marks.any { it.key == mark.key } || TeamOffline.open(rows, mark.key) != null) return@unlessWiped false
            try {
                write(context, mark.captureId, TeamOffline.text(mark))
                true
            } catch (e: IOException) {
                Log.e(TAG, "a mark could not be kept", e)
                false
            }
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
}
