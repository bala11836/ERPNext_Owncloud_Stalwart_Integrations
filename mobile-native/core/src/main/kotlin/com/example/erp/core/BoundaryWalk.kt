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
 * | W15 | a damaged answer (no `count`, no `session`)           | told, nothing guessed                                | the same                        |
 */
object BoundaryWalk {
    private const val API = "erpnext_drive_integrations.custom_hr.site_boundary_service."
    const val START = API + "start"
    const val ADD_POINTS = API + "add_points"
    const val CLOSE = API + "close"
    const val CANCEL = API + "cancel"

    /** The contracts whose walk takes `seq` and whose `start` names an open session: S4 with S5 (10 Dec 2026). */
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
    }

    const val CANCEL_QUESTION = "A walk is still open here. Cancel it?"
    const val OTHER_OPEN = "Someone else's walk is still open at this site. It must be finished or cancelled first."
    const val OWN_OPEN = "Your walk at this site is still open. It must be finished or cancelled first."
    const val POINTS_LOST = "This phone no longer has all the points of your open walk. Cancel it and walk again."
    const val MISMATCH = "The points the company system kept differ from the ones on this phone. Cancel this walk and walk again."
    const val SEQ_INVALID = "The points could not be matched by the company system. Cancel this walk and walk again."
    const val NOT_KNOWN = "No answer came, so the app cannot tell whether the points were kept."
    const val CLOSE_NOT_KNOWN = "No answer came, so the app cannot tell whether the boundary was saved."
    const val DAMAGED = "The answer came back damaged. Nothing more was sent."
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
        else -> REFUSED
    }

    /** `start`'s arguments; without [token] the person's own invitation for the site is used. */
    fun startArgs(site: String, token: String? = null): Map<String, String?> = mapOf("site" to site) + (token?.let { mapOf("token" to it) } ?: emptyMap())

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

    private fun num(value: Double): String {
        require(value.isFinite())
        return BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
    }

    private fun code(answer: Reply.Answer): String? = answer.fields["code"]

    private fun count(answer: Reply.Answer): Int? = answer.fields["count"]?.toIntOrNull()?.takeIf { it >= 0 }

    /** W8: a lost answer or a server failure. */
    private fun lost(reply: Reply): Boolean = reply is Reply.NoConnection || (reply is Reply.Answer && reply.status in 500..599)

    /** The points from [count] + 1, or the close once all [held] are kept. */
    private fun from(session: String, count: Int, held: Int): Next = if (count >= held) Next.Close(session) else Next.Send(session, count + 1)

    /** W9-W13: after `start`; [held] is how many walked points the phone holds for this site's walk. */
    fun afterStart(reply: Reply, seq: Boolean, held: Int): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        // S5: a second `start` names the walk the first one opened (W9), so a lost answer is asked again.
        if (lost(reply)) return if (seq) Next.Again else Next.Stop(NOT_KNOWN)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return answer.fields["session"]?.let { Next.Send(it, 1) } ?: Next.Stop(DAMAGED)
        return when (code(answer)) {
            "busy" -> Next.Again
            "session_open" -> if (seq) opened(answer, held) else Next.Stop(if (answer.fields["yours"] == "true") OWN_OPEN else OTHER_OPEN)
            else -> Next.Stop(sentence(code(answer)))
        }
    }

    private fun opened(answer: Reply.Answer, held: Int): Next {
        val session = answer.fields["session"]
        return when {
            answer.fields["yours"] == "true" -> {
                session ?: return Next.Stop(DAMAGED)
                val count = count(answer) ?: return Next.Stop(DAMAGED, session)
                if (count > held) Next.Stop(POINTS_LOST, session) else from(session, count, held)
            }
            answer.fields["may_cancel"] == "true" && session != null -> Next.AskCancel(session)
            else -> Next.Stop(OTHER_OPEN)
        }
    }

    /** W2-W8, W15: after `add_points` sent [sent] points from walking number [sentFrom]; [held] in all. */
    fun afterAdd(reply: Reply, seq: Boolean, session: String, sentFrom: Int, sent: Int, held: Int): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return if (seq) Next.Send(session, sentFrom) else Next.Stop(NOT_KNOWN)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) {
            if (!seq) return from(session, sentFrom - 1 + sent, held)
            return count(answer)?.let { from(session, it, held) } ?: Next.Stop(DAMAGED)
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

    /** W12, W14: after `close`. */
    fun afterClose(reply: Reply): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return Next.Stop(CLOSE_NOT_KNOWN)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return Next.Done(CLOSED)
        return if (code(answer) == "busy") Next.Again else Next.Stop(sentence(code(answer)))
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
