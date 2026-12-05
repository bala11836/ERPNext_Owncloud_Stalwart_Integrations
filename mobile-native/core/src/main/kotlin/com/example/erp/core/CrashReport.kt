package com.example.erp.core

import java.time.Instant
import java.time.temporal.ChronoUnit

/*
 * Crash reports (P150; owner, 1 December 2026: sent only to our own server): `phone_app.api.report_crash`, for a
 * signed-in person only, one report per crash, sent at the next start after the app died. The report says that the
 * app failed and where in its own code, never who used it or what they were doing: the fields are exactly the
 * server's list (phone_app README at #218 1dd261c8), and the stack holds only the exception's class (never its
 * message, which can carry a name, a number or an address) and the frames of this app's own code.
 *
 * Path table (one test per row in CrashReportTest; the phone's side in AccountTest):
 *
 * | #   | Way in                                                        | What is sent or kept                                     |
 * |-----|---------------------------------------------------------------|----------------------------------------------------------|
 * | C1  | an uncaught exception with a message holding personal data   | the class only; no message, no other text                |
 * | C2  | frames of other code (the platform, libraries)                | left out; only `com.example.erp.` frames, at most 20     |
 * | C3  | a cause ("Caused by:"), a cycle of causes                     | each cause's class and own frames, at most 4, once each  |
 * | C4  | the fields                                                    | exactly report_id, kind, app_version, app_build,         |
 * |     |                                                               | android_sdk, device, occurred_at, stack; numbers as      |
 * |     |                                                               | numbers; the time in UTC to the second                   |
 * | C5  | the phone's maker and model                                   | "Maker Model"; a value the server would refuse (another  |
 * |     |                                                               | character, too long) is left out, never changed          |
 * | C6  | the answer: accepted, or a repeat (`repeated: true`)          | the kept report goes                                     |
 * | C7  | no answer, signed out, the server failed, `in_progress`,      | kept for the next start                                  |
 * |     | `crash_rate_limited`, `not_available`, `not_signed_in`        |                                                          |
 * | C8  | any other refusal (`crash_invalid`, `crash_too_large`,        | the kept report goes: it would be refused again          |
 * |     | `crash_field_not_allowed`, `request_id_mismatch`, `not_allowed`) |                                                       |
 * | C9  | a second crash before the first was sent                      | one report kept: the newest                              |
 * | C10 | nobody signed in                                              | nothing is sent; the report waits for a sign-in          |
 */
object CrashReport {
    const val METHOD = "erpnext_drive_integrations.phone_app.api.report_crash"

    /** This app's own code: only these frames are sent. */
    const val OWN = "com.example.erp."
    const val MOST_FRAMES = 20
    const val MOST_CAUSES = 4

    /** The server's `device` (crash_rules.py): 1 to 60 of letters, digits, spaces and `. _ ( ) + -`. */
    private fun deviceChar(c: Char) = c in 'A'..'Z' || c in 'a'..'z' || c in '0'..'9' || c in " ._()+-"

    /** C5: `Build.MANUFACTURER + " " + Build.MODEL`, or null (left out) when the server would refuse it. */
    fun device(manufacturer: String?, model: String?): String? =
        listOfNotNull(manufacturer?.trim()?.takeIf { it.isNotEmpty() }, model?.trim()?.takeIf { it.isNotEmpty() }).joinToString(" ")
            .takeIf { it.length in 1..60 && it.all(::deviceChar) }

    /** One frame as the server keeps it: `\tat class.method(File.kt:12)`. */
    private fun frame(e: StackTraceElement): String {
        val where = when {
            e.isNativeMethod -> "Native Method"
            e.fileName == null -> "Unknown Source"
            e.lineNumber >= 0 -> "${e.fileName}:${e.lineNumber}"
            else -> e.fileName
        }
        return "\tat ${e.className}.${e.methodName}($where)"
    }

    /** C1 to C3: the exception's class and each cause's, with this app's own frames only. Never a message. */
    fun stack(error: Throwable, own: String = OWN): String {
        val lines = mutableListOf<String>()
        val seen = mutableSetOf<Throwable>()
        var current: Throwable? = error
        var depth = 0
        while (current != null && depth <= MOST_CAUSES && seen.add(current)) {
            lines += (if (depth == 0) "" else "Caused by: ") + current.javaClass.name
            current.stackTrace.filter { it.className.startsWith(own) }.take(MOST_FRAMES).mapTo(lines, ::frame)
            current = current.cause
            depth++
        }
        return lines.joinToString("\n")
    }

    /** C4: the report as the one JSON object `report_crash` takes. */
    fun report(reportId: String, error: Throwable, appVersion: String, appBuild: Int, androidSdk: Int, device: String?, at: Instant): String =
        Attendance.json(
            linkedMapOf<String, Any?>(
                "report_id" to reportId, "kind" to "crash", "app_version" to appVersion, "app_build" to appBuild,
                "android_sdk" to androidSdk, "device" to device, "occurred_at" to at.truncatedTo(ChronoUnit.SECONDS).toString(),
                "stack" to stack(error),
            ).filterValues { it != null },
        )

    /** `report_crash`'s one argument. */
    fun args(report: String): Map<String, String?> = mapOf("report" to report)

    private val KEEP = setOf("in_progress", "crash_rate_limited", "not_available", "not_signed_in")

    /** C6 to C8: whether the report stays on the phone for the next start after this answer. */
    fun keepAfter(outcome: Outcome, code: String?): Boolean = when (outcome) {
        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> false
        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED, Outcome.NOT_SIGNED_IN -> true
        Outcome.REFUSED, Outcome.NOT_ALLOWED -> code in KEEP
    }
}
