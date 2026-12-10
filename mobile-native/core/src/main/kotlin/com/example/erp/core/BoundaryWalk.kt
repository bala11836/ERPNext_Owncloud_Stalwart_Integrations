package com.example.erp.core

import java.math.BigDecimal

/*
 * The site boundary walk's sending (P177; sir's API.md "Site boundary", our server PR S5: NP-1, NP-2). The walk's
 * points are kept on the phone in walking order (1..n, the order the close signs); `add_points` sends them in batches
 * and `close` signs them once. These are the rules for what to send next after each answer, so nothing is sent twice
 * and nothing is left out, and nothing waits on a tap that the app can do by itself (MD, 9 Dec).
 *
 * Only a server whose contract is in [BoundaryWalk.SEQ_CONTRACTS] takes `seq` and names an open session: on any other
 * the app sends no `seq`, and a lost answer or an open session is told as before (never guessed).
 *
 * Path table (one test per row in BoundaryWalkTest, named by its number):
 *
 * | #   | Case                                                  | S5 server (`seq`)                                    | Older server                    |
 * |-----|-------------------------------------------------------|------------------------------------------------------|---------------------------------|
 * | W1  | `add_points`' arguments                               | session, points (JSON, walking order), `seq` = the   | no `seq`                        |
 * |     |                                                       | walking number of the batch's first point            |                                 |
 * | W2  | points kept (`ok`, `count`)                           | the rest from `count` + 1; all kept: close           | the next batch; all sent: close |
 * | W3  | `repeated: true`                                      | as W2, from `count` + 1                              | (not sent)                      |
 * | W4  | `seq_gap` with `count`                                | sent again from `count` + 1 by itself                | told                            |
 * | W5  | `seq_mismatch`                                        | told, the walk may be cancelled                      | told                            |
 * | W6  | `seq_invalid`                                         | told, the walk may be cancelled                      | told                            |
 * | W7  | `busy` (409)                                          | the same call again by itself                        | the same                        |
 * | W8  | no answer, or a server failure                        | the same batch again by itself (safe with `seq`)     | told: not known whether kept    |
 * | W9  | `start` refused `session_open`, `yours: true`         | resumed from `count` + 1 by itself; the phone holds  | told                            |
 * |     |                                                       | fewer points than kept: told, may be cancelled       |                                 |
 * | W10 | `session_open`, `yours: false`, `may_cancel: true`    | "A walk is still open here. Cancel it?"              | told                            |
 * | W11 | `session_open`, `yours: false`, no `may_cancel`       | told: someone else's walk is open                    | told                            |
 * | W12 | `too_many_tries`, `token_used`, `token_cancelled`,    | each told in its own words                           | the same                        |
 * |     | `session_closed` / `idle`, `point_inaccurate`         |                                                      |                                 |
 * | W13 | `start` taken                                         | the points from 1                                    | the same                        |
 * | W14 | `close` and `cancel`                                  | done in words; `busy`: again by itself               | the same                        |
 * | W15 | a damaged answer (no `count`, no `session`, a `count` | told, nothing guessed                                | the same                        |
 * |     | above what was sent)                                  |                                                      |                                 |
 * | W16 | `session_open` (own) for another walk than the one    | told, may be cancelled; never resumed (two walks are | told                            |
 * |     | the held points went to; none kept and none sent yet: | never mixed)                                         |                                 |
 * |     | that walk is taken                                    |                                                      |                                 |
 * | W17 | no point held yet                                     | waiting for points: nothing sent, nothing closed     | the same                        |
 * | W18 | a lost `close`                                        | `boundary` read: accepted there: done; not: the same | the same                        |
 * |     |                                                       | signed close again by itself (a close is refused,    |                                 |
 * |     |                                                       | never done twice); the read not allowed: close again |                                 |
 * | W19 | a close sent again (after a reading or unread) is     | "cannot tell" ([CLOSE_NOT_KNOWN]), never "walk       | the same                        |
 * |     | refused `session_closed` (cleanup 3.53 a)             | again": the first close may have been accepted        |                                 |
 * | W20 | a zone walk (P215, S8): `start` with `zone`; `close`  | `walk_open: true` with `zone_label_taken`,           | the same                        |
 * |     | refused for its name                                  | `zone_limit_reached`, `zone_label_invalid`: the walk |                                 |
 * |     |                                                       | is kept, a new name is asked, the same signed close  |                                 |
 * |     |                                                       | goes again with `zone`; without `walk_open`: told    |                                 |
 * | W21 | a zone walk's close lost                              | sent again unread (the site's `boundary` never holds |                                 |
 * |     |                                                       | a zone walk); `zone_status` in words when saved      | the same                        |
 */
object BoundaryWalk {
    private const val API = "erpnext_drive_integrations.custom_hr.site_boundary_service."
    const val START = API + "start"
    const val ADD_POINTS = API + "add_points"
    const val CLOSE = API + "close"
    const val CANCEL = API + "cancel"
    const val BOUNDARY = API + "boundary"

    /**
     * The contracts whose walk takes `seq` and whose `start` names an open session: S4 with S5 (10 Dec 2026).
     * Not `dc161e3d7a9a` (S8, P215, 11 Dec 2026): S8 is built on the owner's main without S5, so its walk takes no
     * `seq` and names no open session (cleanup 3.54 c). Its fingerprint goes here only once S8 is merged with S5 and
     * the walk part is checked to be S5's.
     */
    val SEQ_CONTRACTS = setOf("3b1c4c8c58ca")

    /** Whether `seq` may be relied on for the server that sent [contract] in its start answer. */
    fun takesSeq(contract: String?): Boolean = contract in SEQ_CONTRACTS

    /** One walked point as the server takes it; [capturedAt] the phone's time of the fix, as the close signs it. */
    data class Point(val latitude: Double, val longitude: Double, val accuracyM: Double, val capturedAt: String)

    /** What to do next. [session] is the server's recording; walking numbers count from 1. */
    sealed interface Next {
        /** Send the held points from walking number [from] (the next batch starts there). */
        data class Send(val session: String, val from: Int) : Next

        /** Every held point is kept: the walk may be closed (signed once). */
        data class Close(val session: String) : Next

        /** The server was busy, or (S5) the answer was lost: the same call again by itself, after the usual wait. */
        data object Again : Next

        /** The admin or the HR Head may end someone else's open walk ([CANCEL_QUESTION]). */
        data class AskCancel(val session: String) : Next

        /** Told in [sentence]; nothing more by itself. [cancel]: the open walk the person may cancel to walk again. */
        data class Stop(val sentence: String, val cancel: String? = null) : Next

        /** Finished, in [sentence]. */
        data class Done(val sentence: String) : Next

        /** W17: no point is held yet; nothing is sent or closed until the walk has points. */
        data class WaitForPoints(val session: String) : Next

        /** W18: the close's answer was lost: read the site's `boundary` ([boundaryArgs]), then [afterCheck]. */
        data class CheckClose(val session: String) : Next

        /** W18: send the same signed close again by itself (no new fingerprint), then [afterClose] with [how]. */
        data class CloseAgain(val session: String, val how: CloseSend) : Next

        /**
         * W20: a zone walk kept open because its name cannot be used ([sentence] says why): ask for a new name, then
         * send the same signed close again with it ([closeArgs] with `zone`). Nothing walked is lost.
         */
        data class NewName(val session: String, val sentence: String) : Next
    }

    /** Which close an answer is for (W18). */
    enum class CloseSend {
        /** The first close. */
        FIRST,

        /** Sent again after `boundary` showed the walk not accepted. */
        NOT_ACCEPTED,

        /** Sent again without a reading (`boundary` was not allowed for this person). */
        UNCHECKED,
    }

    const val CANCEL_QUESTION = "A walk is still open here. Cancel it?"
    const val OTHER_OPEN = "Someone else's walk is still open at this site. It must be finished or cancelled first."
    const val OWN_OPEN = "Your walk at this site is still open. It must be finished or cancelled first."
    const val POINTS_LOST = "This phone no longer has all the points of your open walk. Cancel it and walk again."
    const val MISMATCH = "The points the company system kept differ from the ones on this phone. Cancel this walk and walk again."
    const val SEQ_INVALID = "The points could not be matched by the company system. Cancel this walk and walk again."
    const val NOT_KNOWN = "No answer came, so the app cannot tell whether the points were kept. Cancel this walk and walk again."
    const val START_NOT_KNOWN = "No answer came, so the app cannot tell whether the walk was started. Start it again; if it says your walk is still open, cancel that walk first."
    const val CLOSE_NOT_KNOWN = "The app cannot tell whether the boundary was saved. The project managers are told when it is; ask one of them before walking again."
    const val DAMAGED = "The answer came back damaged. Nothing more was sent."
    const val ZONE_CLOSE_NOT_KNOWN = "The app cannot tell whether the zone was saved. Look at the site's zones before walking again."
    const val ZONE_PROPOSED = "Saved. The new zone waits for approval."
    const val ZONE_APPROVED = "Saved. The new zone is in use now."
    const val ZONE_SAVED = "Saved. Look at the site's zones to see whether it is in use."
    const val CLOSED = "Saved. The site boundary is recorded."
    const val CANCELLED = "Cancelled. The walk can be started again."
    const val REFUSED = "The company system refused it."

    /** W12: each refusal code in plain words; an unknown one: [REFUSED]. */
    fun sentence(code: String?): String = when (code) {
        "too_many_tries" -> "This invitation has started 5 walks. Ask the admin for a new one."
        "token_used" -> "This invitation has already given an accepted boundary. Nothing more is needed."
        "token_cancelled" -> "The admin cancelled this invitation, so the walk cannot be saved."
        "session_closed", "idle" -> "The company system ended this walk: no new point for a long time, or it was cancelled. Start the walk again."
        "point_inaccurate" -> "A point was not accurate enough. Wait for a better signal and record it again."
        "too_many_points" -> "The walk has more points than a boundary may have."
        "not_allowed" -> "Only the admin, or someone the admin invited, may record this site's boundary."
        "boundary_locked" -> "This boundary was set a short time ago. Only the admin may change it now."
        "site_unknown" -> "This site is not known."
        // P215 (S8): the zone walk's codes, in the same words as the zones screen.
        else -> Zones.refusal(code) ?: REFUSED
    }

    /** W20: the codes after which a zone walk is kept open for a new name (only with `walk_open: true`). */
    private val NAME_CODES = setOf("zone_label_taken", "zone_limit_reached", "zone_label_invalid")

    /**
     * `start`'s arguments; without [token] the person's own invitation for the site is used. W20: with [zone] (a name)
     * the walk records a new zone of the site and leaves its boundary as it is.
     */
    fun startArgs(site: String, token: String? = null, zone: String? = null): Map<String, String?> = mapOf("site" to site) +
        (token?.let { mapOf("token" to it) } ?: emptyMap()) + (zone?.let(Zones::label)?.takeIf { it.isNotEmpty() }?.let { mapOf("zone" to it) } ?: emptyMap())

    /**
     * `close`'s arguments. The screen keeps [signed] and [signature] of the first close and sends exactly these again
     * (W18, W20; cleanup 3.53 c): the signature covers the points, never the zone's name, so a new [zone] needs no new
     * fingerprint.
     */
    fun closeArgs(session: String, signed: String, signature: String, zone: String? = null): Map<String, String?> =
        mapOf("session" to session, "signed" to signed, "signature" to signature) + (zone?.let(Zones::label)?.takeIf { it.isNotEmpty() }?.let { mapOf("zone" to it) } ?: emptyMap())

    /** W1: `add_points`' arguments for [points], whose first is walking number [from]; `seq` only when [seq]. */
    fun addArgs(session: String, points: List<Point>, from: Int, seq: Boolean): Map<String, String?> {
        require(from >= 1 && points.isNotEmpty())
        // The phone's own time text: digits and its separators only, so it never needs escaping.
        require(points.all { p -> p.capturedAt.all { it.isLetterOrDigit() || it in " :.+-" } })
        val list = points.joinToString(",", "[", "]") {
            "{\"latitude\":${num(it.latitude)},\"longitude\":${num(it.longitude)},\"accuracy_m\":${num(it.accuracyM)},\"device_captured_at\":\"${it.capturedAt}\"}"
        }
        return mapOf("session" to session, "points" to list) + (if (seq) mapOf("seq" to from.toString()) else emptyMap())
    }

    fun cancelArgs(session: String): Map<String, String?> = mapOf("session" to session)

    /** W18: `boundary`'s arguments (GET), read after a lost close. */
    fun boundaryArgs(site: String): Map<String, String?> = mapOf("site" to site)

    private fun num(value: Double): String {
        require(value.isFinite())
        return BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
    }

    private fun code(answer: Reply.Answer): String? = answer.fields["code"]

    private fun count(answer: Reply.Answer): Int? = answer.fields["count"]?.toIntOrNull()?.takeIf { it >= 0 }

    /** W8: a lost answer or a server failure. */
    private fun lost(reply: Reply): Boolean = reply is Reply.NoConnection || (reply is Reply.Answer && reply.status in 500..599)

    /** The points from [count] + 1, or the close once all [held] are kept; W17: nothing held, nothing to do yet. */
    private fun from(session: String, count: Int, held: Int): Next = when {
        held == 0 -> Next.WaitForPoints(session)
        count >= held -> Next.Close(session)
        else -> Next.Send(session, count + 1)
    }

    /**
     * W9-W13, W16, W17: after `start`. [held] is how many walked points the phone holds for this site's walk, and
     * [heldSession] the session they were sent under (null: none sent yet, a fresh walk).
     */
    fun afterStart(reply: Reply, seq: Boolean, held: Int, heldSession: String?): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        // S5: a second `start` names the walk the first one opened (W9), so a lost answer is asked again.
        if (lost(reply)) return if (seq) Next.Again else Next.Stop(START_NOT_KNOWN)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return answer.fields["session"]?.let { from(it, 0, held) } ?: Next.Stop(DAMAGED)
        return when (code(answer)) {
            "busy" -> Next.Again
            "session_open" -> if (seq) opened(answer, held, heldSession) else Next.Stop(if (answer.fields["yours"] == "true") OWN_OPEN else OTHER_OPEN)
            else -> Next.Stop(sentence(code(answer)))
        }
    }

    private fun opened(answer: Reply.Answer, held: Int, heldSession: String?): Next {
        val session = answer.fields["session"]
        return when {
            answer.fields["yours"] == "true" -> {
                session ?: return Next.Stop(DAMAGED)
                val count = count(answer) ?: return Next.Stop(DAMAGED, session)
                when {
                    // W9: the walk the held points went to.
                    session == heldSession -> if (count > held) Next.Stop(POINTS_LOST, session) else from(session, count, held)
                    // W16: a fresh walk whose first start's answer was lost: that walk keeps nothing, so nothing mixes.
                    heldSession == null && count == 0 -> from(session, 0, held)
                    // W16: another walk: two walks are never mixed.
                    else -> Next.Stop(POINTS_LOST, session)
                }
            }
            answer.fields["may_cancel"] == "true" && session != null -> Next.AskCancel(session)
            else -> Next.Stop(OTHER_OPEN)
        }
    }

    /** W2-W8, W15: after `add_points` sent [sent] points from walking number [sentFrom]; [held] in all. */
    fun afterAdd(reply: Reply, seq: Boolean, session: String, sentFrom: Int, sent: Int, held: Int): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return if (seq) Next.Send(session, sentFrom) else Next.Stop(NOT_KNOWN, session)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) {
            if (!seq) return from(session, sentFrom - 1 + sent, held)
            val count = count(answer) ?: return Next.Stop(DAMAGED, session)
            // W15: more kept than this phone ever sent is not this walk's answer: never closed on it.
            return if (count > sentFrom - 1 + sent) Next.Stop(DAMAGED, session) else from(session, count, held)
        }
        return when (val code = code(answer)) {
            "busy" -> Next.Again
            "seq_gap" -> if (seq) count(answer)?.let { from(session, it, held) } ?: Next.Stop(DAMAGED, session) else Next.Stop(REFUSED)
            "seq_mismatch" -> Next.Stop(MISMATCH, session)
            "seq_invalid" -> Next.Stop(SEQ_INVALID, session)
            "point_inaccurate", "too_many_points" -> Next.Stop(sentence(code), session)
            else -> Next.Stop(sentence(code))
        }
    }

    /**
     * W12, W14, W18: after `close` of [session], sent as [how]. A close is safe to send again: the server's `close`
     * locks the walk and refuses one that is no longer open (`session_closed`), so it is never done twice; but that
     * refusal alone does not say whether the walk was accepted, so a lost answer is settled by reading `boundary`.
     */
    fun afterClose(reply: Reply, session: String, how: CloseSend = CloseSend.FIRST, zoneWalk: Boolean = false): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        // W21: the site's `boundary` never lists a zone walk, so its lost close is sent again unread.
        if (lost(reply)) return if (zoneWalk) Next.CloseAgain(session, CloseSend.UNCHECKED) else Next.CheckClose(session)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return Next.Done(
            when (answer.fields["zone_status"]) {
                "Approved" -> ZONE_APPROVED
                "Proposed" -> ZONE_PROPOSED
                else -> if (zoneWalk) ZONE_SAVED else CLOSED
            },
        )
        val code = code(answer)
        return when {
            code == "busy" -> Next.Again
            // W20: kept open only when the server says so; otherwise it is told.
            code in NAME_CODES && answer.fields["walk_open"] == "true" -> Next.NewName(session, sentence(code))
            // W19 (3.53 a): any close sent again may have been accepted the first time; the app cannot tell.
            code == "session_closed" && how != CloseSend.FIRST -> Next.Stop(if (zoneWalk) ZONE_CLOSE_NOT_KNOWN else CLOSE_NOT_KNOWN)
            else -> Next.Stop(sentence(code))
        }
    }

    /**
     * W18: after reading `boundary` for a close whose answer was lost; [history] is the answer's `history` as plain
     * values (accepted walks, newest first, each with its `name`).
     */
    fun afterCheck(reply: Reply, history: Any?, session: String): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return Next.Again
        val answer = reply as Reply.Answer
        // Not allowed to read it (an invited person who is no member of the site), or not given: close again unread.
        if (answer.status !in 200..299) return Next.CloseAgain(session, CloseSend.UNCHECKED)
        val names = (history as? List<*>)?.map { ((it as? Map<*, *>)?.get("name") as? String) ?: return Next.Stop(CLOSE_NOT_KNOWN) }
            ?: return Next.Stop(CLOSE_NOT_KNOWN)
        return if (session in names) Next.Done(CLOSED) else Next.CloseAgain(session, CloseSend.NOT_ACCEPTED)
    }

    /** W10, W14: after `cancel`; a walk already ended is ended. */
    fun afterCancel(reply: Reply): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return Next.Again
        val answer = reply as Reply.Answer
        if (answer.status in 200..299 || code(answer) == "session_closed") return Next.Done(CANCELLED)
        return if (code(answer) == "busy") Next.Again else Next.Stop(sentence(code(answer)))
    }
}
