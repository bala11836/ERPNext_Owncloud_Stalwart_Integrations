package com.example.erp.app

import android.content.Context
import android.os.Build
import com.example.erp.core.CrashReport
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.io.File
import java.io.IOException
import java.time.Instant
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Crash reports on the phone (P150; rules and path table in `core` CrashReport): an uncaught exception is written down
 * as one report, in the app's private no-backup folder, before the phone's own handler ends the app; the next start
 * answer of a signed-in person sends it (`report_crash`), once, under its own report ID. The report holds nothing
 * personal (no message, only this app's frames); it waits for the next start answer of a signed-in person (C10), and
 * goes with everything else at sign-out (`Account.wipe`, second review of 04187cb).
 */
object Crashes {
    private const val FILE = "crash-report.txt"
    private val installed = AtomicBoolean(false)
    private val caught = AtomicBoolean(false)

    private fun file(context: Context) = File(context.noBackupFilesDir, FILE)

    /** Once per process (`ErpApp`): the phone's own handler still runs afterwards, so the app ends as before. */
    fun install(context: Context) {
        if (!installed.compareAndSet(false, true)) return
        val app = context.applicationContext
        Thread.setDefaultUncaughtExceptionHandler(handler(Thread.getDefaultUncaughtExceptionHandler()) { keep(app, it) })
    }

    /**
     * The handler: one report per crash ([write]: a second exception while the app ends writes nothing more), and
     * then always the phone's own handler [before], whatever writing the report did (second review of 04187cb).
     */
    internal fun handler(before: Thread.UncaughtExceptionHandler?, write: (Throwable) -> Unit) = Thread.UncaughtExceptionHandler { thread, error ->
        try {
            if (caught.compareAndSet(false, true)) write(error)
        } catch (e: Throwable) {
            // Writing the report failed (no space, an error in the report itself): the app is ending, nobody is left to
            // tell, and the crash must still reach the phone's own handler below.
        } finally {
            before?.uncaughtException(thread, error)
        }
    }

    /** For a test of [handler]: the next crash is written again. */
    internal fun armAgain() = caught.set(false)

    /** Sign-out and a different person (`Account.wipe`): a kept report goes too. */
    @Synchronized
    fun forget(context: Context) {
        file(context).delete()
    }

    /** C9: the report of [error], replacing any kept one: one report at a time, the newest. */
    @Synchronized
    internal fun keep(context: Context, error: Throwable, at: Instant = Instant.now()) {
        val id = UUID.randomUUID().toString()
        val report = CrashReport.report(id, error, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE, Build.VERSION.SDK_INT, CrashReport.device(Build.MANUFACTURER, Build.MODEL), at)
        try {
            file(context).writeText(id + "\n" + report)
        } catch (e: IOException) {
            // The app is ending and the folder took nothing: there is no one left to tell. The crash itself still
            // reaches the phone's own handler, which ends the app as before.
        }
    }

    /** The kept report's ID and text, or null. A damaged file is removed: nothing in it could be sent. */
    @Synchronized
    internal fun kept(context: Context): Pair<String, String>? {
        val file = file(context)
        if (!file.isFile) return null
        val lines = try {
            file.readText().split("\n", limit = 2)
        } catch (e: IOException) {
            return null // unreadable now: tried again at the next start
        }
        if (lines.size != 2 || !com.example.erp.core.Requests.valid(lines[0]) || !lines[1].startsWith("{")) {
            file.delete()
            return null
        }
        return lines[0] to lines[1]
    }

    /**
     * After a start answer of a signed-in person ([transport] is the signed connection): the kept report goes through
     * the one Saver, its report ID also the request's tracking number, so a resend after a lost answer is a repeat
     * (C6). Kept for the next start when it could not be sent (C7). Blocks: off the main thread.
     */
    fun send(context: Context, transport: Transport, tracer: Tracer) {
        val (id, report) = kept(context) ?: return
        val codes = RefusalCodes(transport)
        val result = Saver(tracer, codes).save(id, "Crash report", CrashReport.METHOD, CrashReport.args(report))
        if (!CrashReport.keepAfter(result.outcome, codes.take(id))) synchronized(this) {
            // Only this report: a newer crash written meanwhile stays.
            if (kept(context)?.first == id) file(context).delete()
        }
    }
}
