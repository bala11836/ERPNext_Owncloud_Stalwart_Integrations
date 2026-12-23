package com.example.erp.core

import java.time.LocalDate

/*
 * HR cancels a wrong approved day (P24; owner, 22 and 23 December 2026; API.md `attendance_days_approved`,
 * `attendance_day_cancel`, `attendance_day_cancelled`). HR reaches the day from a list by date and site that shows worker,
 * site, date and state only; the photo opens only after the cancel, through its attendance problem. The cancel is a
 * signed decision. The worker's notice opens that one cancelled day. Nothing here is kept on the phone (a signed cancel whose
 * answer was lost is, as every signed decision, core SignedDecision SD6). The server decides again on every call.
 *
 * Path table (one test per row in ApprovedDaysTest):
 *
 * | #   | Part                  | Valid                                                  | Invalid / edge                                 |
 * |-----|-----------------------|--------------------------------------------------------|------------------------------------------------|
 * | CD1 | the server has them   | a contract in [CONTRACTS], or one this app does not    | a known one without them, or none: not offered |
 * |     |                       | know (newer)                                           |                                                |
 * | CD2 | what the list asks    | the day, one site, `start`, `limit`                    | -                                              |
 * | CD3 | a row                 | worker, site, date, state in words; the entry's name,  | a part missing or damaged, or not Approved:    |
 * |     |                       | revision and Employee number for the cancel            | the page is unreadable                         |
 * | CD4 | the cancel's rules    | what is right, why it happened, a reason of up to 500  | each missing one: its sentence, nothing sent   |
 * |     |                       | characters                                             |                                                |
 * | CD5 | what is sent          | name, what, cause, reason (trimmed), revision; signed, | -                                              |
 * |     |                       | outbox row C70; one request ID per same cancel         |                                                |
 * | CD6 | the answer            | Cancelled: not counted, or now a Half Day              | another state: could not be read, never done   |
 * | CD7 | refusals              | the server's own agreed sentences; payroll and the     | an unknown code: the server's sentence         |
 * |     |                       | signature in the app's existing words                  |                                                |
 * |     |                       | the phone's clock ahead: the server's own sentence     |                                                |
 * | CD9 | a kept cancel ends    | too late, out of date, its signature lost: the outbox  | never "still approved" (after a lost answer    |
 * |     | without being taken   | names the cancel and when it was made ([told])         | nobody knows), never "approve again"           |
 * | CD8 | the worker's day      | the same four fields, state Cancelled                  | anything else: unreadable                      |
 */
object ApprovedDays {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    const val LIST = HR + "attendance_days_approved"
    const val CANCEL = HR + "attendance_day_cancel"
    const val CANCELLED_DAY = HR + "attendance_day_cancelled"

    /** CD1: P24's contract (23 December 2026). */
    val CONTRACTS = setOf("b7da2bf0c9cc")

    fun server(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    // The owner's texts of 22 December 2026 (#225), word for word.
    const val CANCEL_BUTTON = "Cancel this day"
    const val CANCEL_TITLE = "Cancel an approved day"
    const val CANCEL_MEANS = "The day will not be counted. The approval and the photo are kept, and your name and reason are saved."
    const val WHAT_QUESTION = "What is right?"
    const val REASON_LABEL = "Why the day is cancelled (up to 500 characters)"
    const val CONFIRM = "Cancel the day"
    const val KEEP = "Keep the day"
    const val DONE = "The day is cancelled. It is not counted."
    const val DONE_HALF = "The day is now a Half Day."
    const val REASON_NEEDED = "Write why the day is cancelled."

    /** What is right: the server's word and the owner's text. */
    val WHAT = listOf("not_there" to "The worker was not there", "half_day" to "The worker worked half a day")

    // New texts, for the owner to agree.
    const val TITLE = "Approved days"
    const val MEANS = "Open a day that was approved by mistake to cancel it. The photo opens only after the day is cancelled."
    const val EMPTY = "No approved days to cancel at this site on this date."
    const val NO_SITES = "You cannot cancel approved days at any site. If this is wrong, ask the admin."
    const val WHAT_NEEDED = "Tap what is right first."
    const val UNREADABLE = "The answer could not be read. Read the list again to see if the day is still there."

    // True for a day not counted and for one that is now a Half Day: these screens are not told which.
    const val TEAM_LINE = "HR changed this approved day. You have nothing to do."
    const val WORKER_LINE = "HR changed this approved day. If this is wrong, tell HR."

    // CD9: true whether or not the cancel was carried out, except LOST (`request_status`: it never arrived).
    const val LATE = "The cancel took too long, so this phone cannot say if the day is cancelled. Look in Approved days: if the day is still there, cancel it again."
    const val LOST = "The cancel was not carried out. Look in Approved days: if the day is still there, cancel it again."
    const val STILL = "The cancel is still being carried out. Wait a moment, then read the list again."

    /** What a cancel kept for later is called in the outbox's lines. */
    const val WHAT_KEPT = "Cancel a day"

    fun args(day: LocalDate, site: String, start: Int): Map<String, String?> =
        mapOf("day" to day.toString(), "site" to site, "start" to start.toString(), "limit" to DocLists.PAGE.toString())

    /** CD3, CD8: one day in [state]; null when damaged or in another state. */
    private fun day(r: Map<*, *>, state: EntryState): ListRow? {
        fun text(key: String) = (r[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }
        if (EntryState.of(text("state")) != state) return null
        val name = text("name") ?: return null
        val employee = text("employee") ?: return null
        val date = Attendance.day(text("attendance_date")) ?: return null
        val site = text("site_label") ?: return null
        val revision = HrRead.decimal(r["revision"])?.takeIf { it.signum() >= 0 && it.stripTrailingZeros().scale() <= 0 } ?: return null
        return ListRow(
            name, text("employee_name") ?: employee, "$site \u00b7 ${Format.date(date)}",
            mapOf("revision" to revision.toBigInteger().toString(), "employee" to employee, "site" to site, "date" to Format.date(date)),
        )
    }

    /** CD3: `days` (plain values) and `more`; null when anything cannot be read. */
    fun page(days: Any?, more: Any?): ListPage? {
        val rows = (days as? List<*>)?.map { (it as? Map<*, *>)?.let { row -> day(row, EntryState.APPROVED) } ?: return null } ?: return null
        return ListPage(rows, yesNo(more) ?: return null)
    }

    /** CD8: the worker's own cancelled day. */
    fun cancelledDay(answer: Map<String, String?>): ListRow? = day(answer, EntryState.CANCELLED)

    /** CD4: why the cancel cannot go yet, or null. */
    fun problem(what: String?, cause: String?, reason: String): String? = when {
        WHAT.none { it.first == what } -> WHAT_NEEDED
        cause !in Exceptions.REJECT_CAUSES -> Exceptions.CAUSE_NEEDED
        Exceptions.blank(reason) -> REASON_NEEDED
        Exceptions.length(reason.trim()) > Exceptions.DAY_REASON_MAX -> Exceptions.DAY_REASON_TOO_LONG
        else -> null
    }

    /** CD4: what the field keeps of what was typed: one character over the most, so the rule is said; never half an emoji. */
    fun limit(typed: String): String = Exceptions.limit(typed, Exceptions.DAY_REASON_MAX)

    /** CD5: the cancel's fields (without `request_id`), or null when it may not be sent. */
    fun cancelArgs(row: ListRow, what: String?, cause: String?, reason: String): Map<String, String?>? =
        if (problem(what, cause, reason) != null) null
        else mapOf("name" to row.name, "what" to what, "cause" to cause, "reason" to reason.trim(), "revision" to row.facts["revision"])

    /** CD5: what the fingerprint question says: the worker, the date and site, what is right, why, and the reason. */
    fun says(row: ListRow, args: Map<String, String?>): String =
        "$CANCEL_BUTTON: ${row.title}, ${row.facts["date"]}, ${row.facts["site"]}. ${WHAT.first { it.first == args["what"] }.second}. " +
            "Why: ${Exceptions.causeWord(args["cause"].orEmpty())}. Reason: ${Approvals.shownRemark(args["reason"].orEmpty())}"

    /** CD6. */
    fun result(fields: Map<String, String?>): Pair<Boolean, String> = when {
        EntryState.of(fields["state"]) != EntryState.CANCELLED -> false to UNREADABLE
        fields["attendance_record"].isNullOrBlank() -> true to DONE
        else -> true to DONE_HALF
    }

    /** CD7: the refusals the server says in the owner's agreed words, or that no screen causes: shown as it sent them. */
    private val SERVER_WORDS = setOf("not_allowed", "own_record", "changed", "what_unknown", "cause_unknown", "reason_needed", "reason_too_long", "not_cancellable", "refused")

    /** The phone's own code for `signature_expired` because the phone's clock is ahead: nothing came too late (never a server code). */
    const val CLOCK_AHEAD_CODE = "phone_clock_ahead"

    /** CD7: the cancel's [reply] told apart by the server's `reason`, so that its own sentence about the clock is shown; any other unchanged. */
    fun clockAhead(method: String, reply: Reply): Reply =
        if (method == CANCEL && reply is Reply.Answer && reply.fields["code"] == SignedDecision.EXPIRED_CODE && reply.fields["reason"] == SignedDecision.CLOCK_AHEAD)
            reply.copy(fields = reply.fields + ("code" to CLOCK_AHEAD_CODE))
        else reply

    /** CD7: the app's own words for a refusal; null: the server's sentence. */
    fun refusal(code: String?): String? = when (code) {
        in SERVER_WORDS -> null
        SignedDecision.EXPIRED_CODE, in SignedDecision.STALE_CODES -> LATE
        SignedDecision.USED_LOST_CODE -> LOST
        SignedDecision.USED -> STILL
        else -> HrWrites.refusal(code)
    }

    /** CD9: the outbox's line for a kept cancel closed with [code] (one of the signature's own). */
    fun told(item: Pending, code: String): String = "${item.what}, made at ${HrWrites.at(item.madeAt)}. ${refusal(code)}"
}
