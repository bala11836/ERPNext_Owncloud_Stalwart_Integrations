package com.example.erp.app

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import android.os.Build
import android.os.Process
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import com.example.erp.core.CrashReport
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * P331, phone reports, the log part (owner and MD, #225, 21 Dec 2026: in the production app; the screen part is
 * [ScreenCapture], kept apart so it can go on its own after the first 3 months). One fixed, read-only action, nothing
 * else: a report of this app's own process log (scrubbed, [scrub]), how the app's last runs ended (the phone's exit
 * record, with their times) and the screen part's picture. Taken:
 * - on request: a data-only push whose kind is [KIND] (nothing else in it is read; sent at normal priority by the
 *   server), at once; sent at once when the app is open and unlocked, else at the next start;
 * - after a crash, a freeze or a native crash: at the next start of a signed-in person, with the log of the run that ended.
 *
 * Kept in the app's private no-backup folder, at most [KEEP] reports of at most [MAX_BYTES] each (the oldest go first);
 * sent with the phone's normal sign-in only, and only under the person who was signed in when it was taken.
 */
object PhoneReports {
    /** The server's receiving call (the server plan of 21 Dec 2026, section 2: this name, a thin wrapper in phone_app/api.py). */
    const val METHOD = "erpnext_drive_integrations.phone_app.api.upload_test_report"

    /** The push's kind that asks for a report (the server's `QUIET_KINDS`, sent at normal priority). */
    const val KIND = "test_report"

    /** The server's caps (test_report_rules.py): the whole body 2.5 MB, the log 2 MB (UTF-8), the JPEG 1.5 MB as base64 text. */
    const val MAX_BYTES = 2_621_440
    const val LOG_BYTES = 2_097_152
    const val PICTURE_BYTES = 1_572_864
    const val KEEP = 5
    private const val DIR = "phone-reports"
    private const val SEEN = "phone-report-exits-seen.txt"
    private const val LOG_LINES = 5000
    private const val EXITS = 10

    /** Each exit's description is cut here, so the 10 stay within the server's 16,384 characters of `exits`. */
    private const val DESCRIPTION_CHARS = 1000

    /** Why the screen is not in a report (`screen_note`). */
    const val NOT_OPEN = "not_open"
    const val ENDED = "app_ended"
    const val BUSY = "busy"
    const val TOO_LARGE = "too_large"
    const val FAILED = "failed"

    /** Whose reports these are (a hash of the signed-in account, never sent); a test sets its own. */
    internal var who: (Context) -> String = { hash(Account.of(it).user.orEmpty()) }

    /** The phone's normal sign-in; a test sets its own. Locked or signed out: refused on the phone, nothing sent. */
    internal var signed: (Context) -> Transport = { Account.of(it).transport }

    /** The screen part, its only two uses (P331: removed after the first 3 months, with ScreenCapture.kt). */
    private fun installScreens(app: Application) = ScreenCapture.install(app) // screen part
    internal var screenNow: () -> Shot = ScreenCapture::capture // screen part

    /** Once per process (`ErpApp`). */
    fun install(app: Application) = installScreens(app)

    /**
     * A push: true when it asked for a report (and is done with here). Only its kind is read; whatever else it carries
     * is ignored, so it can never be a command or a setting. Off the push's own thread, so alerts are never held up.
     */
    fun onPush(context: Context, data: Map<String, String>): Boolean {
        if (data["kind"] != KIND) return false
        val app = context.applicationContext
        thread(name = "phone-report") {
            try {
                take(app, "request", Process.myPid(), Instant.now(), screenNow())
                send(app, signed(app))
            } catch (e: Exception) {
                // A report never ends the app; what was kept goes at the next start.
            }
        }
        return true
    }

    /** After a start answer of a signed-in person (Account.start, off the main thread): an end of the app, then the sending. */
    fun afterStart(context: Context, transport: Transport) {
        try {
            readExits(context)
        } catch (e: Exception) {
            // The phone's exit record failed to read: what is kept still goes; read again at the next start.
        }
        try {
            send(context, transport)
        } catch (e: Exception) {
            // Never in the way of the start: tried again at the next one.
        }
    }

    /** The newest crash, freeze or native crash since the last read becomes a report with its own run's log. */
    @Synchronized
    internal fun readExits(context: Context, now: Long = System.currentTimeMillis()) {
        if (Build.VERSION.SDK_INT < 30) return
        val file = File(context.noBackupFilesDir, SEEN)
        val before = file.takeIf { it.isFile }?.readText()?.trim()?.toLongOrNull()
        val ends = context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(context.packageName, 0, 0)
        // The first read only marks the time: ends from before are not reported.
        if (before == null) return file.writeText(now.toString())
        val fresh = ends.filter { it.timestamp > before }
        fresh.maxOfOrNull { it.timestamp }?.let { file.writeText(it.toString()) }
        val end = fresh.filter { it.reason in ENDS }.maxByOrNull { it.timestamp } ?: return
        val screen = end.processStateSummary?.let { CrashReport.screen(String(it)) }
        take(context, ENDS.getValue(end.reason), end.pid, Instant.ofEpochMilli(end.timestamp), Shot(screen, null, ENDED))
    }

    // The REASON_ constants are ints the compiler copies in; ENDS is only read under SDK_INT >= 30.
    @android.annotation.SuppressLint("InlinedApi")
    private val ENDS = mapOf(
        android.app.ApplicationExitInfo.REASON_CRASH to "crash", android.app.ApplicationExitInfo.REASON_ANR to "anr",
        android.app.ApplicationExitInfo.REASON_CRASH_NATIVE to "native",
    )

    /** The screen's code name, its picture (JPEG, base64) or why there is none. */
    data class Shot(val screen: String?, val picture: String?, val note: String?)

    /** This app's own log of process [pid] only (the phone shows an app no other app's lines), newest lines last. */
    private fun log(pid: Int): String = try {
        val process = ProcessBuilder("logcat", "-d", "-v", "threadtime", "-t", "$LOG_LINES", "--pid=$pid").redirectErrorStream(true).start()
        try {
            process.inputStream.bufferedReader().use { it.readText() }
        } finally {
            process.waitFor(5, TimeUnit.SECONDS)
            process.destroy()
        }
    } catch (e: IOException) {
        ""
    }

    /** How the app's last runs ended (Android 11 and later), newest first, with their times; descriptions scrubbed too. */
    private fun exits(context: Context): JSONArray {
        val list = JSONArray()
        if (Build.VERSION.SDK_INT < 30) return list
        runCatching { context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(context.packageName, 0, EXITS) }.getOrNull()?.forEach {
            list.put(JSONObject().put("at", Instant.ofEpochMilli(it.timestamp).toString()).put("reason", it.reason).put("status", it.status)
                .put("importance", it.importance).put("pid", it.pid).put("pss_kb", it.pss).put("rss_kb", it.rss).put("description", it.description?.let(::scrub)?.take(DESCRIPTION_CHARS) ?: JSONObject.NULL))
        }
        return list
    }

    private fun take(context: Context, kind: String, pid: Int, at: Instant, shot: Shot) {
        val id = UUID.randomUUID().toString()
        val fields = JSONObject()
            .put("report_id", id).put("kind", kind).put("occurred_at", at.toString()).put("taken_at", Instant.now().toString())
            .put("app_version", BuildConfig.VERSION_NAME).put("app_build", BuildConfig.VERSION_CODE.toString())
            .put("android_sdk", Build.VERSION.SDK_INT.toString()).put("device", CrashReport.device(Build.MANUFACTURER, Build.MODEL) ?: JSONObject.NULL)
            .put("screen", shot.screen ?: JSONObject.NULL).put("screen_note", shot.note ?: JSONObject.NULL)
            // Timings: how long this process had run when asked (a request only; an ended run's own is not known).
            .put("process_started_ms", if (pid == Process.myPid()) runCatching { (android.os.SystemClock.uptimeMillis() - Process.getStartUptimeMillis()).toString() }.getOrNull() else null)
            .put("exits", exits(context).toString())
        keep(context, who(context), fit(fields, scrub(log(pid)), shot.picture))
    }

    /** P331: the visible line that says reporting is on (More). */
    @Composable
    fun ReportingNote() = Text(REPORTING_ON, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

    const val REPORTING_ON = "Reporting on: after a problem, or when asked, this app sends its own log and screen to the app team. Never other apps."

    /**
     * The report within the server's caps: a picture over [PICTURE_BYTES] goes (`screen_note` [TOO_LARGE]); the log
     * keeps its newest [LOG_BYTES] (`log_cut`); then, over [max] in all, the log loses more of its oldest lines and
     * last the picture goes. Every value is text, as it is sent; no `screenshot` key without a picture.
     */
    internal fun fit(fields: JSONObject, log: String, picture: String?, max: Int = MAX_BYTES, logMax: Int = LOG_BYTES, pictureMax: Int = PICTURE_BYTES): String {
        var shot = picture?.takeIf { it.length <= pictureMax }
        var text = log
        var cut = false
        // Each character is at least one byte, so dropping the excess in characters is enough.
        text.toByteArray().size.minus(logMax).takeIf { it > 0 }?.let { over ->
            text = text.drop(over).let { rest -> rest.substring(rest.indexOf('\n') + 1) }
            cut = true
        }
        while (true) {
            val report = JSONObject(fields.toString()).put("log", text).put("log_cut", if (cut) "1" else "0")
                .put("screen_captured", if (shot != null) "1" else "0")
            if (shot != null) report.put("screenshot", shot)
            if (shot == null && picture != null) report.put("screen_note", TOO_LARGE)
            val over = report.toString().toByteArray().size - max
            if (over <= 0 || (text.isEmpty() && shot == null)) return report.toString()
            // Each character is at least one byte of the report, so dropping [over] of them is enough.
            if (text.isNotEmpty()) {
                text = text.drop(over).let { rest -> rest.substring(rest.indexOf('\n') + 1) }
                cut = true
            } else {
                shot = null
            }
        }
    }

    private fun dir(context: Context) = File(context.noBackupFilesDir, DIR)

    /** The reports kept, oldest first. */
    internal fun kept(context: Context): List<File> = dir(context).listFiles()?.sortedBy { it.name }.orEmpty()

    @Synchronized
    internal fun keep(context: Context, owner: String, report: String) {
        if (report.toByteArray().size > MAX_BYTES) return
        val dir = dir(context).apply { mkdirs() }
        try {
            File(dir, "${System.currentTimeMillis()}-${UUID.randomUUID()}.txt").writeText(owner + "\n" + report)
        } catch (e: IOException) {
            return // no space: nothing kept
        }
        kept(context).dropLast(KEEP).forEach { it.delete() }
    }

    /**
     * Each kept report, oldest first, under [transport]: gone once the server took it or refused it for good; kept on
     * anything else (locked, no signal, a busy server). Another person's report is deleted, never sent.
     */
    @Synchronized
    internal fun send(context: Context, transport: Transport) {
        val me = who(context)
        for (file in kept(context)) {
            val parts = try {
                file.readText().split("\n", limit = 2)
            } catch (e: IOException) {
                continue
            }
            val report = parts.getOrNull(1)?.let { runCatching { JSONObject(it) }.getOrNull() }
            if (parts[0] != me || report == null) {
                file.delete()
                continue
            }
            val args = report.keys().asSequence().associateWith { key -> report.opt(key)?.takeIf { it != JSONObject.NULL }?.toString() }
            val reply = transport.call(METHOD, args, report.optString("report_id"))
            if (reply is Reply.Answer && (reply.status in 200..299 || reply.status in FINAL)) file.delete()
            else if (reply !is Reply.Answer) break // no signal: the rest waits as well
        }
    }

    /** Refusals that would come again for the same report (invalid, too large, a rule of the server). */
    private val FINAL = setOf(400, 413, 417)

    private fun hash(text: String): String = MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }

    private val RULES: List<Pair<Regex, String>> = listOf(
        // Authorization headers and bearer tokens.
        Regex("""(?i)\b(proxy-)?authorization\s*[:=]\s*("[^"]*"|(\w+\s+)?[^\s,;"}]+)""") to "authorization: [removed]",
        Regex("""(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+""") to "Bearer [removed]",
        // Cookies: the rest of the line.
        Regex("""(?i)\b(set-)?cookie\s*[:=][^\n]*""") to "cookie: [removed]",
        // Signed tokens (three base64url parts).
        Regex("""eyJ[\w-]*\.[\w-]+\.[\w-]*""") to "[removed]",
        // A message's text by its name (name=..., name: ... or "name":"..."): quoted, or else the rest of the line.
        Regex("""(?i)("?)\b([\w-]*(body|text|message|msg|sms|subject|content)[\w-]*)\1(\s*[:=]\s*)(?!\[removed\])("(\\.|[^"\\])*"|[^\n]+)""") to "$1$2$1$4[removed]",
        // A secret, token, password or code by its name, as name=value, name: value or "name":"value".
        Regex("""(?i)("?)\b([\w-]*(token|secret|password|passwd|cookie|session|sid|otp|pin|code|verifier|assertion|signature|nonce|api_?key)[\w-]*)\1(\s*[:=]\s*)(?!\[removed\])("(\\.|[^"\\])*"|[^\s,;&}\]]+)""") to "$1$2$1$4[removed]",
        // Links: the address's path and query (invitation links, sign-in codes in a link); the host stays.
        Regex("""(?i)\b([a-z][a-z0-9+.-]*://[^\s/?#"']+)[^\s"']*""") to "$1/[removed]",
        // Mail addresses and long numbers (phone numbers).
        Regex("""[\w.+-]+@[\w-]+(\.[\w-]+)+""") to "[removed]",
        Regex("""(?<![\w.:])\+?\d{10,13}(?![\w.])""") to "[removed]",
        // Any other long run that looks like a key or token (push tokens, opaque tokens): 32 or more of base64url.
        Regex("""[A-Za-z0-9_\-:+/=]{32,}""") to "[removed]",
    )

    /**
     * Before anything is kept: tokens, cookies, Authorization headers, push tokens, sign-in codes, invitation links,
     * message bodies, mail addresses and phone numbers are replaced by `[removed]`. More is removed than needed rather
     * than less (a long ID of a record goes too).
     */
    fun scrub(text: String): String = RULES.fold(text) { out, (rule, with) -> rule.replace(out, with) }
}
