package com.example.erp.core

/*
 * A signed decision (P217, S10; owner, 11 December 2026; API.md "a signed decision" in the refusals of every verify,
 * approve and pay): from the key phone's app every verify, approve and pay carries the header
 * `X-Signed-Decision: <signed>.<signature>`, signed by the phone's own key (kind `decision`, the check-in's scheme) over
 * `{user, method, request_id, body_sha256, signed_at, clock_offset_s}`, with the one fingerprint the person gives for
 * that decision. A decision whose answer was lost, or that met no signal or a busy server, is kept in the outbox with
 * its signature and sent again by itself, unchanged, under the same request ID (MD, "automatic, no human retry"; MD,
 * 11 December 2026: an approved payment too) until it is carried out, refused for good, or `decision_resend_hours`
 * passed. This file holds the rules; the signing is the app's (`AppKey.arm`, `Decisions`), the keeping `OutboxStore`.
 *
 * Path table (one test per row in SignedDecisionTest; the app's side in DecisionsTest and OutboxStoreTest):
 *
 * | #    | Rule                                         | What the app does                                                  |
 * |------|----------------------------------------------|--------------------------------------------------------------------|
 * | SD1  | which calls are signed                       | [METHODS]: every verify, approve and pay the app makes; nothing else |
 * | SD2  | what is signed                               | [document]: base64url (no padding) of the JSON of the six fields, in |
 * |      |                                              | this order; `body_sha256` the SHA-256 hex of the exact body sent;  |
 * |      |                                              | `signed_at` the phone's clock, ISO 8601 with its zone              |
 * | SD3  | the body                                     | [body]: the arguments' JSON, keys sorted, so the same arguments are |
 * |      |                                              | always the same bytes (a resend is the same body as signed)        |
 * | SD4  | one fingerprint                              | the decision's own fingerprint question signs it; no second touch  |
 * | SD5  | a retry, a renewal, a resend                 | the same request ID and the same signature; never signed again     |
 * | SD6  | lost answer, no signal, 5xx, 429, in progress| kept ([keeps]); "Approval saved on the phone. It will send by      |
 * |      |                                              | itself." ([KEPT]); sent by itself; told [SENT] once carried out    |
 * | SD7  | past `decision_resend_hours` (default 24) or | not sent again; told [EXPIRED] (the only case a person acts again) |
 * |      | `signature_expired` on a resend              |                                                                    |
 * | SD11 | `decision_too_old` / `stale_decision` on a   | not sent again, not signed again; told [STALE]                     |
 * |      | late resend (every signed body carries the   |                                                                    |
 * |      | document's `revision` / `version` it showed) |                                                                    |
 * | SD8  | the refusals `signature_*`                   | [sentence]: plain words                                            |
 * | SD9  | `signature_used` after a carried-out request | `request_status` asked; done: the same call once more gives the    |
 * |      |                                              | first answer                                                       |
 * | SD10 | the send-only job (no session of the person) | never sends a decision ([sendOnlyMay])                             |
 * | SD12 | `signature_used` and `request_status` says   | within [USED_LOST_AFTER_MS] of the first send: kept like           |
 * |      | `not_received` (a slow first call answers the| `in_progress` (asked again later); past it ([usedLost]): closed    |
 * |      | same while it runs)                          | once, never sent again: [USED_LOST] ([USED_LOST_CODE])             |
 * | SD13 | a decision page opened again while the       | [holds]: [KEPT] and no button (every decision screen, as the       |
 * |      | outbox still keeps its signed decision       | approval page)                                                     |
 * | SD14 | P311: how long a decision is kept            | its kind's hours from the start answer ([DecisionWindows]); a call |
 * |      |                                              | or document type of no kind, or no table: the fewest hours         |
 * | SD15 | P311: a kind with 0 hours meets no signal, a | never kept: told [NOT_KEPT] ([onlyWithSignal]); `signature_expired`|
 * |      | lost answer or a busy server; or is refused  | told [SIGNAL_ONLY]: the app's own codes, never the server's words  |
 * |      | `signature_expired`                          |                                                                    |
 * | SD16 | P311: before the fingerprint                 | the page says [NEEDS_SIGNAL] or [keptFor] ([beforeDeciding])       |
 * | SD20 | a call the server refuses when it arrives    | [NO_LATE], the server's own list (API.md "No late resend"); kept   |
 * |      | late (it names no document to compare)       | only `signal_seconds` from the signature ([resendMs])              |
 * | SD21 | such a change without an answer              | [noAnswer] instead of [KEPT] ([keptWords])                         |
 * | SD22 | its time is over                             | never sent again; only `request_status` is asked ([lateOver]):     |
 * |      |                                              | done: [lateMade], and "only a part" when the first answer says so  |
 * |      |                                              | ([partly]); surely never arrived ([surelyNotMade]): [lateNotMade]; |
 * |      |                                              | the phone's clock ahead: [lateClock]; anything else: [lateUnknown]. |
 * |      |                                              | Each names the change, on the screen only, as [lateLine] does      |
 * | SD23 | such a change refused `stale_decision`       | [lateStale]: it changed meanwhile; nothing is said about "in time" |
 */
object SignedDecision {
    const val HEADER = "X-Signed-Decision"

    /** SD2: what the phone's key signs before the document's bytes (AppKey `Purpose.DECISION`; the server's `message`). */
    const val PREFIX = "unformat-decision-v1\n"

    private const val HR = "erpnext_drive_integrations.custom_hr.api."

    /**
     * SD1: every verify, approve and pay the app calls (API.md "Refusals of every verify, approve and pay"; the zone
     * decisions of S8; the admin's changes from the phone, AdminPhone.CHANGES, and the receiver changes, which the
     * server guards as approvals, b113). `team_request_decide`: the team request page (R8, core `TeamDecisions`).
     */
    val METHODS: Set<String> = setOf(
        Approvals.VERIFY, Approvals.REVIEW, Approvals.HR_CONFIRM, SheetReview.METHOD, Exceptions.REVIEW, Exceptions.RECORD_DAY, HR + "team_request_decide",
        OtherApprovals.DECIDE, ApprovalDocument.AMEND, FaceRegistration.DECIDE, FaceQueue.RESOLVE, FaceQueue.REJECT, Presence.DECIDE,
        AdminLists.LIFT, AdminLists.BLOCK, AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE, Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON,
        SignupChecks.CONFIRM, SignupChecks.APPROVE, SignupChecks.REFUSE, SignupChecks.CONFIRM_REKEY, SignupChecks.REKEY_UNDO,
        Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE,
        // b108: joining the company network is signed too; a signature counts once, so it is never sent again (a new
        // request ID and a new fingerprint instead, core PrivateNetwork.asks).
        PrivateNetwork.JOIN_CALL,
    ) + AdminPhone.CHANGES + HrWrites.CHANGES + HrRequests.CHANGES

    /**
     * SD6: the zone calls keep no request ID on the server (a resend could do them twice): signed, never kept to send
     * again; their own screen says what to do.
     */
    private val NOT_RESENT = setOf(Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE, PrivateNetwork.JOIN_CALL)

    /**
     * SD20: the calls the server refuses (`decision_too_old`) once `signal_seconds` passed since the signature, since they
     * name no document whose revision it could compare. The same list as API.md "No late resend" (test_decision_windows
     * compares them). A call the server takes late one day: take it out here, nothing else.
     */
    val NO_LATE: Set<String> = setOf(
        AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE, AdminPhone.SETTING_SET, AdminPhone.SAVE_SITE, AdminPhone.CREATE_SHIFTS,
        AdminLists.BLOCK, AdminLists.LIFT, AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE,
        Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON, SheetReview.METHOD,
    )

    /** SD20: [item] is a kept change the server takes only within its first minutes. */
    fun late(item: Pending): Boolean = item.decision != null && item.method in NO_LATE

    fun signs(method: String): Boolean = method in METHODS

    fun resends(method: String): Boolean = method in METHODS && method !in NOT_RESENT

    /** SD7: the hours of a call of no kind by default (`decision_resend_hours`); SD14 decides by kind. */
    const val RESEND_HOURS = 24
    const val RESEND_MS = RESEND_HOURS * 3_600_000L

    /** SD14 (P311): how long a kept decision [method] with [args] is sent again: its kind's hours in [windows]; SD20: at most the signature's seconds. */
    fun resendMs(windows: DecisionWindows, method: String, args: Map<String, String?>): Long =
        (windows.hours(method, args) * 3_600_000L).let { if (method in NO_LATE) minOf(it, windows.signalSeconds * 1000L) else it }

    /** SD3: the exact body: the arguments' JSON with sorted keys (core [Attendance.json]). */
    fun body(args: Map<String, String?>): String = Attendance.json(args.toSortedMap())

    /** SD2: SHA-256 hex of the body's UTF-8 bytes, as the server hashes the raw body. */
    fun digest(body: String): String =
        java.security.MessageDigest.getInstance("SHA-256").digest(body.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }

    /** SD2: the phone's clock at [atMs], ISO 8601 with [zone]'s offset, to the second. */
    fun signedAt(atMs: Long, zone: java.time.ZoneId): String = java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(
        java.time.OffsetDateTime.ofInstant(java.time.Instant.ofEpochMilli(atMs), zone).truncatedTo(java.time.temporal.ChronoUnit.SECONDS),
    )

    /** SD2: the signed document (base64url without padding of the JSON), the six fields in this order; no offset known: left out. */
    fun document(user: String, method: String, requestId: String, body: String, signedAt: String, clockOffsetS: Long?): String {
        val fields = linkedMapOf<String, Any?>("user" to user, "method" to method, "request_id" to requestId, "body_sha256" to digest(body), "signed_at" to signedAt)
        if (clockOffsetS != null) fields["clock_offset_s"] = clockOffsetS
        return B64URL.encodeToString(Attendance.json(fields).toByteArray(Charsets.UTF_8))
    }

    /** SD2: the header's value, only base64url and the dot between them. */
    fun header(document: String, signature: ByteArray): String = "$document.${B64URL.encodeToString(signature)}"

    private val B64URL = java.util.Base64.getUrlEncoder().withoutPadding()

    /** SD6: an answer after which the decision is kept and sent again by itself. Not a refusal the server named, not "not safe". */
    fun keeps(reply: Reply): Boolean = when (reply) {
        is Reply.NoConnection -> true
        is Reply.Unsafe -> false
        is Reply.Answer -> reply.status in 500..599 || reply.status == 429 || reply.fields["code"] == "in_progress"
    }

    /** SD9. */
    const val USED = "signature_used"

    /**
     * SD12 (b99, cleanup 3.62 b): the phone's own code when `signature_used` came and `request_status` says the request
     * never arrived: its signature was spent elsewhere, so the same request can never pass. Closed once, never resent.
     */
    const val USED_LOST_CODE = "signature_used_lost"
    const val USED_LOST = "This approval was not carried out. Open it again and decide again."

    /**
     * SD12: how long after the first send `not_received` may still be a slow first call (the server's own
     * `ABANDONED_AFTER` is 10 minutes in request_log.py; 15 to be safe).
     */
    const val USED_LOST_AFTER_MS = 15 * 60_000L

    /**
     * SD12: the pair closes only when the kept decision [item]'s first send lies [USED_LOST_AFTER_MS] or more before
     * [now] on the wall clock corrected by the server offsets then and now ([offsetNowS], as [Outbox.deadline]), and:
     * within the same boot, on the time since boot from its [Pending.mark] too (a wall clock moved forward never closes it
     * early); after a restart (or with no mark) only when the offset now was measured in this boot and the clock not
     * changed since ([offsetAt], the rule of [Outbox.clockTrouble], cleanup 3.64 a). A boot count unknown on either side
     * (cleanup 3.64 b) or no item: never; the decision then ends at its resend window.
     */
    fun usedLost(item: Pending?, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?): Boolean {
        item ?: return false
        val at = item.mark
        if (now.boot < 0 || (at != null && at.boot < 0)) return false
        val then = item.offsetS ?: offsetNowS ?: 0
        val made = item.madeAt + (then - (offsetNowS ?: then)) * 1000
        if (now.wallMs - made < USED_LOST_AFTER_MS) return false
        if (at != null && at.boot == now.boot) return now.sinceBootMs - at.sinceBootMs >= USED_LOST_AFTER_MS
        return offsetNowS != null && Outbox.clockTrouble(offsetAt, now) == null
    }

    /**
     * SD13 (b99, cleanup 3.62 a): the outbox still keeps a signed decision by one of [methods] on the document [value]
     * (its argument [arg]): the page says [KEPT] and offers no decision.
     */
    fun holds(items: List<Pending>, methods: Set<String>, value: String?, arg: String = "name"): Boolean =
        value != null && items.any { it.decision != null && it.method in methods && it.args[arg] == value }

    /** SD7: `signature_expired` on a resend (the server no longer takes the first signature). */
    const val EXPIRED_CODE = "signature_expired"

    /** SD11, SD22: a late resend the server cannot compare (no revision in the body). */
    const val TOO_OLD_CODE = "decision_too_old"

    /** SD11: that, or one whose document changed since. */
    val STALE_CODES = setOf(TOO_OLD_CODE, "stale_decision")

    /** SD8: the refusals of the signature in plain words; null for any other code. */
    fun sentence(code: String?): String? = when (code) {
        "signature_needed" -> "This phone could not sign it with its own key. Nothing was decided. Do it again in this app on your key phone."
        NOT_SIGNED_CODE -> NOT_SIGNED
        "signature_invalid" -> "The phone's signature could not be checked. Nothing was decided. Sign in again on this phone, then do it again."
        "signature_mismatch" -> "What was sent differs from what you approved. Nothing was decided. Do it again."
        EXPIRED_CODE -> EXPIRED
        in STALE_CODES -> STALE
        USED -> "This approval is still being carried out. Wait a moment; the list is read again."
        USED_LOST_CODE -> USED_LOST
        NOT_KEPT_CODE -> NOT_KEPT
        SIGNAL_ONLY_CODE -> SIGNAL_ONLY
        else -> null
    }

    /** SD16 (P311): before the fingerprint, how a decision of a kind with [hours] behaves without signal. */
    const val NEEDS_SIGNAL = "Needs signal: this is sent only while the phone has signal."

    fun keptFor(hours: Int): String =
        "Without signal, your decision is kept on the phone and sent by itself for up to $hours ${if (hours == 1) "hour" else "hours"}."

    fun beforeDeciding(hours: Int): String = if (hours <= 0) NEEDS_SIGNAL else keptFor(hours)

    /** SD15 (P311): the phone's own codes for a kind with 0 hours (never a server code). */
    const val NOT_KEPT_CODE = "phone_not_kept"
    const val NOT_KEPT = "This needs signal, so it was not saved on the phone, and no answer came. Open the list again in a few minutes: if it is still there, decide again."
    const val SIGNAL_ONLY_CODE = "phone_signal_only"
    const val SIGNAL_ONLY = "This needs signal. Nothing was decided. Do it again where there is signal."

    /**
     * SD15 (P311): [reply] of a decision whose kind has [hours]. With 0: an answer the outbox would keep is [NOT_KEPT]
     * (it may have been carried out, so the list is read again), `signature_expired` is [SIGNAL_ONLY], except when the
     * server's `reason` says the phone's clock is ahead ([CLOCK_AHEAD]: its own sentence stays); else unchanged.
     */
    fun onlyWithSignal(reply: Reply, hours: Int): Reply = when {
        hours > 0 -> reply
        keeps(reply) -> Reply.Answer(NOT_SIGNED_STATUS, NOT_KEPT, mapOf("code" to NOT_KEPT_CODE))
        reply is Reply.Answer && reply.fields["code"] == EXPIRED_CODE && reply.fields["reason"] != CLOCK_AHEAD ->
            Reply.Answer(reply.status, SIGNAL_ONLY, mapOf("code" to SIGNAL_ONLY_CODE))
        else -> reply
    }

    /** P311: the server's `reason` beside `signature_expired` when the phone signed ahead of the server's clock (S3). */
    const val CLOCK_AHEAD = "clock_ahead"

    /** SD4: the phone's own answer when its key did not sign; nothing was sent (never a server code). */
    const val NOT_SIGNED_CODE = "phone_not_signed"
    const val NOT_SIGNED_STATUS = 409
    const val NOT_SIGNED = "This phone could not sign it. Nothing was sent. Do it again; if this comes again, restart the phone."

    /** SD6. */
    const val KEPT = "Approval saved on the phone. It will send by itself."

    /** SD6: told once the outbox sent it and the server carried it out. */
    const val SENT = "Approval sent."

    /** SD7. */
    const val EXPIRED = "This approval could not be sent in time. Please approve again."

    /** SD11: never signed again by itself; the person opens it and decides again. */
    const val STALE = "This approval could not be sent in time. Open it again and decide again."

    /** SD21: `signal_seconds` of the last start answer, for the words (set with the windows in use). */
    @Volatile
    private var signalSeconds = DecisionWindows.SIGNAL_SECONDS

    fun use(windows: DecisionWindows) {
        signalSeconds = windows.signalSeconds
    }

    /** SD21: whole minutes as minutes, anything else as seconds. */
    private fun within(s: Int = signalSeconds): String = if (s % 60 != 0) "$s seconds" else if (s == 60) "1 minute" else "${s / 60} minutes"

    /** SD21: true whether the send left the phone or not, so it says nothing about what was changed (the owner's words, 22 December 2026). */
    fun noAnswer(): String = "No answer yet. This must reach the company system within ${within()}. When there is a connection, open this again and look before you do it again."

    /** SD6, SD21: what is said of a change by [method] kept without an answer. */
    fun keptWords(method: String): String = if (method in NO_LATE) noAnswer() else KEPT

    /** SD22: the change as the fingerprint question named it, without its reason; kept for the screen only, never for a log or an alert. */
    fun about(question: String): String = Inbox.short(question.substringBefore(". Reason: ")).trimEnd('.')

    private fun named(item: Pending) = item.about ?: "a change made on this phone"

    /** SD22: the time of [item] is over at [now] on the time since boot (a restart: over): it is never sent again. */
    fun lateOver(item: Pending, now: ClockMark): Boolean = late(item) && Outbox.onlinePast(item, now)

    /**
     * SD22: `request_status` says [item] never arrived, and it cannot still be on its way: no send of it ever left the
     * phone whole, or [usedLost]'s time has passed since the last send its limit allowed (a slow call answers
     * `not_received` too while it runs) and the server still keeps the ID ([keepDays]).
     */
    fun surelyNotMade(item: Pending, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?, keepDays: Int): Boolean {
        val more = item.limitMs ?: 0
        val last = item.copy(madeAt = item.madeAt + more, mark = item.mark?.let { it.copy(sinceBootMs = it.sinceBootMs + more) })
        return item.unsent || (usedLost(last, now, offsetNowS, offsetAt) && !Outbox.tooOld(item.copy(limitMs = null), now.wallMs, keepDays))
    }

    /** SD22: what the person is told; the button beside it opens the person or the setting ([Told.method], [Told.about]). */
    private fun told(item: Pending, sentence: String, ok: Boolean) = Told(item.id, sentence, ok, item.method, opens(item))

    /** N2: whether the first [answer] of a change says that only a part was done (`person_block`'s `partly`, an entry `review_many` left out); null: it does not say. */
    fun partly(answer: Any?): Boolean? = when (answer) {
        is List<*> -> answer.any { (it as? Map<*, *>)?.get("ok") != true }
        is Map<*, *> -> (answer["results"] as? List<*>)?.let(::partly) ?: answer["code"]?.let { it == "partly" }
        else -> null
    }

    /** N1: no screen shows whether a person is blocked, so a block says that doing it again is safe (each step answers `nothing_to_do` or does the same again). */
    private const val BLOCK_AGAIN = "blocking twice does no harm."

    fun lateMade(item: Pending, partly: Boolean? = null) = when {
        partly == true -> told(item, "Only a part of this was done: ${named(item)}. ${if (item.method == AdminLists.BLOCK) "Do it again: $BLOCK_AGAIN" else "Open it and do the rest."}", ok = false)
        item.method != AdminLists.BLOCK -> told(item, "The company system has your change: ${named(item)}. Open it to see how it is now.", ok = true)
        partly == false -> told(item, "This was done: ${named(item)}.", ok = true)
        else -> told(item, "The company system has your change: ${named(item)}. If you are not sure that it worked, do it again: $BLOCK_AGAIN", ok = true)
    }

    fun lateNotMade(item: Pending) = told(item, "Your change was not made: ${named(item)}. It must reach the company system within ${within((item.limitMs ?: (signalSeconds * 1000L)).div(1000).toInt())}. Do it again when there is a connection.", ok = false)

    /**
     * SD22: refused because the phone's clock is ahead ([CLOCK_AHEAD]), so not "too late"; [why] is the server's sentence.
     * Surely not made, whatever left before: an earlier send was further ahead, and a request done is answered before this check.
     */
    fun lateClock(item: Pending, why: String) = told(item, "Your change was not made: ${named(item)}. $why", ok = false)
    fun lateUnknown(item: Pending) = told(item, "It could not be checked whether this was done: ${named(item)}. ${if (item.method == AdminLists.BLOCK) "Do it again to be sure: $BLOCK_AGAIN" else "Open it and look. If it is not done, do it again."}", ok = false)

    /** SD23: true also when the first send was the change that made it "changed". */
    fun lateStale(item: Pending): Told {
        val thing = when (item.method) { AdminPhone.SAVE_SITE -> "site"; AdminPhone.SETTING_SET -> "setting"; else -> "account" }
        return told(item, "The $thing has changed meanwhile, so this was stopped: ${named(item)}. Open it and look at it again.", ok = false)
    }

    /** SD21, SD22: the line over the bottom while [item] still waits, short for the largest text; [noAnswer] is on its page. */
    fun lateLine(item: Pending): String = "${named(item).replaceFirstChar { it.uppercase() }}. No answer yet."

    /** SD22: which person, setting or phone the button opens (its own name on the server, never shown); null: the list only. */
    private fun opens(item: Pending): String? = when (item.method) {
        AdminPhone.SETTING_SET -> "${item.args["page"]}\n${item.args["key"]}"
        AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE, AdminLists.BLOCK -> item.args["user"]
        AdminLists.LIFT -> item.args["name"]
        // The payload's first field is the name of a site that exists (AdminPhone.payload); a new site has none yet.
        AdminPhone.SAVE_SITE -> Regex("""^\{"name":"([^"\\]+)"""").find(item.args["payload"].orEmpty())?.groupValues?.get(1)
        else -> null
    }

    /** What a kept decision is called in the outbox's lines. */
    const val WHAT = "Approval"

    /** SD10: the send-only job (no session of the person) never sends a decision. */
    fun sendOnlyMay(item: Pending): Boolean = item.decision == null
}
