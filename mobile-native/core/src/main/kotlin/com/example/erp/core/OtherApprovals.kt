package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDateTime

/**
 * The other approvals in the Inbox (sir's P118, API.md "Other approvals in the app", contract `301c914b7eed`):
 * payments, purchases, leave, petty cash and the store, from `notifications.api.approvals` (the list, pages of 100),
 * `approval` (one item, read live) and `approval_decide` (one workflow action, on the version and state the person
 * saw, once per request ID). ERPNext's workflow decides who may act; the buttons are exactly the item's `actions`.
 * Nothing here is kept on the phone. A kind this app does not know opens on the web, never a guess.
 *
 * Path table (one test per row in OtherApprovalsTest; the screen's side in ServerApprovalsTest):
 *
 * | Row | What comes                                                   | The app                                                            |
 * |:----|:-------------------------------------------------------------|:-------------------------------------------------------------------|
 * | P1  | `approvals`: `items`, `more`, `next`                         | each item read strictly; one damaged item or field: the page is unreadable, never shorter |
 * | P2  | `more` true with `next`                                      | the next page with `after` = `next`, until `more` is false (at most [MOST_PAGES]) |
 * | P3  | a `waiting` row about payment, purchase, leave, petty cash, store | opens on the phone: `approval` read live ([opensHere])         |
 * | P4  | `about` null or a code this app does not know (also in `approval`'s answer) | "Open this on the web for now.", never a guess    |
 * | P5  | `amount` decimal text with `currency`                        | through Money: ₹1,50,000.00; another currency by its code; exact   |
 * | P6  | `amount` null on a type that has one (Payment Entry, Purchase Order, Purchase Invoice, Expense Claim), or on any payment or petty cash | "Amount hidden from you", never 0; no decision in the app (a purchase may be a Material Request, which has none) |
 * | P7  | `amount` that is not a decimal                               | the item is unreadable                                             |
 * | P8  | `own` true, or no `actions`                                  | no button; the sentence says why                                   |
 * | P8b | two `actions` that read the same once made one short line    | the item is unreadable: a button must name one action only         |
 * | P9  | the buttons                                                  | exactly `actions`, in their order, only after "I have looked at everything above" |
 * | P10 | the fingerprint question                                     | the action, the kind, the amount, the title (one short line, no hidden characters) |
 * | P11 | the fields sent                                              | `doctype`, `name`, `action`, `version`, `state` (when known), `request_id` |
 * | P12 | `code: done`                                                 | "Done: <action>. It is now <state>."; the ID is spent; the list is read again |
 * | P13 | `code: queued`                                               | what happens next: ERPNext finishes it in the background into `next_state` |
 * | P14 | 417 `decided` with `now`                                     | who decided first and when, the state now; nothing decided; the list is read again |
 * | P15 | 417 `changed` with `now`                                     | read again and asked again ("I have looked" anew); the ID is spent |
 * | P16 | 409 `busy`, 409 `in_progress`                                | nothing decided yet; Try again with the SAME request ID            |
 * | P17 | `own_document`, `not_allowed`, `not_through_workflow`, `refused`, `own_screen`, `no_workflow`, `not_found`, `action_missing`, `version_needed`, `request_id_needed`, `request_id_mismatch`, `request_id_used`, `request_id_invalid` | each its plain sentence; nothing decided; the ID is spent |
 * | P18 | no connection, a lost answer, a server failure, a damaged 200 | it may have been done: the ID is kept; Try again asks `request_status` first; the same document reopened at the same version asks it before any button |
 * | P18b| signed out (401, a redirect to the sign-in page)              | "Sign in again"; no Try again (the request was not carried out)    |
 * | P19 | `request_status` `done` with the first answer                | that answer stands (P12, P13); nothing is sent again               |
 * | P20 | `request_status` anything else, or unreadable                | the same call again with the same ID: the server carries it out once |
 * | P21 | `approval` refused                                           | `not_allowed`/404: may be decided already; `own_screen`/`no_workflow`: the web; signed out: sign in again; unreadable: Try again |
 * | P22 | `others`                                                     | "Also waiting for: <names>" (names only, never a user ID)          |
 */
data class Actor(val user: String?, val name: String?) {
    /** The name to show; never the user ID (a mail address), so null when the server gave no other name. */
    val shown: String? get() = name?.takeIf { it != user }?.let(Inbox::short)
}

data class OtherItem(
    val doctype: String,
    val name: String,
    val path: String?,
    /** The kind; null when the server sent none or one this app does not know ([aboutCode] keeps what it sent). */
    val about: About?,
    val aboutCode: String?,
    val title: String,
    val state: String?,
    /** The document's `modified`, sent back with a decision. */
    val version: String,
    val sentBy: Actor?,
    val since: LocalDateTime?,
    val amount: BigDecimal?,
    val currency: String?,
    val actions: List<String>,
    val own: Boolean,
    val others: List<Actor>,
    val mark: String?,
)

/** One page of `approvals`. */
data class OtherPage(val items: List<OtherItem>, val more: Boolean, val next: String?)

/** `approval`'s answer for one item. */
sealed interface OtherOpen {
    data class Shown(val item: OtherItem) : OtherOpen

    /** The server would not show it here: the sentence, and whether the web is the way on. */
    data class Refused(val sentence: String, val web: Boolean) : OtherOpen

    /** No connection, a failure, or an answer that cannot be read: nothing is shown, and Try again reads it again. */
    data class Unreadable(val sentence: String) : OtherOpen
}

object OtherApprovals {
    private const val API = "erpnext_drive_integrations.notifications.api."
    const val LIST = API + "approvals"
    const val ONE = API + "approval"
    const val DECIDE = API + "approval_decide"

    /** ponytail: pages read for one list (100 each); past this the rows still show from `waiting`, without details. */
    const val MOST_PAGES = 10

    const val WEB = "Open this on the web for now."
    const val NO_ANSWER_READ = "The server's answer could not be read, so the app cannot tell whether it was done. Tap Try again: it is the same request, so it is done only once."
    const val SIGNED_OUT = "You are signed out. Sign in again; nothing was decided."
    const val UNREADABLE = "This could not be read: no connection, or the server's answer was damaged. Nothing was decided."

    /** P3: the kinds this app opens and decides; everything else is the web's (P4). */
    private val PHONE = setOf(About.PAYMENT, About.PURCHASE, About.LEAVE, About.PETTY_CASH, About.STORE)

    /** P6: the types whose amount the server reads (API.md `approvals`): a null amount on these is hidden from the person. */
    private val WITH_AMOUNT = setOf("Payment Entry", "Purchase Order", "Purchase Invoice", "Expense Claim")

    /** P6: kinds that are always about money, whatever the document type (fail closed); a purchase may have none. */
    private val MONEY = setOf(About.PAYMENT, About.PETTY_CASH)

    private val MARK = Regex("[0-9a-f]{32}")

    /** A thrown "unreadable": every parser below turns one damaged field into a null result, never a default. */
    private class Damaged : RuntimeException()

    private fun Map<*, *>.text(key: String): String? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().ifEmpty { null }
        else -> throw Damaged()
    }

    private fun Map<*, *>.must(key: String): String = text(key) ?: throw Damaged()

    private fun Map<*, *>.yes(key: String): Boolean = when (this[key]) {
        true, "true" -> true
        false, "false" -> false
        else -> throw Damaged()
    }

    private fun person(value: Any?): Actor? = when (value) {
        null -> null
        is Map<*, *> -> Actor(value.text("user"), value.text("name"))
        else -> throw Damaged()
    }

    private fun parse(row: Any?): OtherItem {
        val map = row as? Map<*, *> ?: throw Damaged()
        val code = map.text("about")
        val actions = (map["actions"] as? List<*> ?: throw Damaged()).map { it as? String ?: throw Damaged() }.filter { it.isNotBlank() }
        // P8b: what a button says is the short line; two the same could not be told apart.
        if (actions.map(Inbox::short).toSet().size != actions.size) throw Damaged()
        val others = when (val list = map["others"]) {
            null -> emptyList()
            is List<*> -> list.map { person(it) ?: throw Damaged() }
            else -> throw Damaged()
        }
        return OtherItem(
            map.must("doctype"), map.must("name"), map.text("path"), About.of(code), code, map.must("title"), map.text("state"), map.must("version"),
            person(map["sent_by"]), map.text("since")?.let { Attendance.time(it) ?: throw Damaged() },
            map.text("amount")?.let(Money::parse), map.text("currency"),
            actions, map.yes("own"), others, map.text("mark")?.also { if (!MARK.matches(it)) throw Damaged() },
        )
    }

    private fun <T> readable(block: () -> T): T? = try {
        block()
    } catch (e: Damaged) {
        null
    } catch (e: IllegalArgumentException) {
        null // Money.parse refused it: not an amount
    }

    /** P1: one page; null when the page or any item in it cannot be read. */
    fun page(answer: Map<*, *>): OtherPage? = readable {
        val items = (answer["items"] as? List<*> ?: throw Damaged()).map(::parse)
        val more = answer.yes("more")
        OtherPage(items, more, answer.text("next").also { if (more && it == null) throw Damaged() })
    }

    /** One item (`approval`'s answer); null when it cannot be read. */
    fun item(answer: Map<*, *>): OtherItem? = readable { parse(answer) }

    /** P2: `approvals`' arguments for the page after [next] (none for the first). */
    fun listArgs(next: String?): Map<String, String?> = if (next == null) emptyMap() else mapOf("after" to next)

    /** P3: a `waiting` row this app opens as one of these approvals. */
    fun opensHere(item: WaitingItem): Boolean = item.about in PHONE && !Approvals.opensHere(item)

    /** P4: a kind this app knows how to show. */
    fun known(item: OtherItem): Boolean = item.about in PHONE

    /** P5: the amount as the person reads it; null when there is none. */
    fun amount(item: OtherItem): String? = item.amount?.let { if (item.currency == null || item.currency == "INR") Money.rupees(it) else "${Inbox.short(item.currency)} ${Money.indian(it)}" }

    /** P6. */
    fun amountHidden(item: OtherItem): Boolean = item.amount == null && (item.doctype in WITH_AMOUNT || item.about in MONEY)

    /** P5, P6: the amount's line on the page and in the row. */
    fun amountLine(item: OtherItem): String? = if (amountHidden(item)) "Amount hidden from you" else amount(item)

    /** The row's second line: who sent it, how long it waited, the amount. */
    fun rowLine(item: OtherItem, now: LocalDateTime): String = listOfNotNull(
        item.sentBy?.shown?.let { "From $it" }, item.since?.let { "waiting ${Format.waiting(it, now)}" }, amountLine(item),
    ).joinToString(" · ").ifEmpty { "Waiting" }

    /** P22. */
    fun othersLine(item: OtherItem): String? = item.others.mapNotNull { it.shown }.takeIf { it.isNotEmpty() }?.let { "Also waiting for: " + it.joinToString(", ") }

    /** P4, P6, P8: why it cannot be decided in the app; null when it can. */
    fun notHere(item: OtherItem): String? = when {
        !known(item) -> WEB
        item.own -> "You sent this. Someone else must decide it."
        amountHidden(item) -> "The amount is hidden from you, so it cannot be decided in the app. $WEB"
        item.actions.isEmpty() -> "You cannot decide this one now. Open it on the web if you think you should."
        else -> null
    }

    /** P10: exactly what the fingerprint signs. The amount comes before the title, which the sender wrote. */
    fun question(action: String, item: OtherItem): String =
        Inbox.short(action) + " " + (item.about?.noun?.lowercase() ?: "approval") + amount(item)?.let { " $it" }.orEmpty() + ": " + Inbox.short(item.title)

    /** P11. */
    fun args(item: OtherItem, action: String, requestId: String): Map<String, String?> = listOfNotNull(
        "doctype" to item.doctype, "name" to item.name, "action" to action, "version" to item.version, "request_id" to requestId,
        item.state?.let { "state" to it },
    ).toMap()

    /** One request ID per document, version and action: a retry of the same decision is the same request. */
    fun idKey(item: OtherItem, action: String): String = listOf("approval", item.doctype, item.name, item.version, action).joinToString("\n")

    private fun quoted(state: String?) = state?.let { "“${Inbox.short(it)}”" }

    /** P12, P13: a 200 answer (or `request_status`'s first answer); null when it is not one of the two. */
    fun accepted(action: String, answer: Map<*, *>): Said? = readable {
        val act = Inbox.short(action)
        when (answer.text("code")) {
            "done" -> Said("Done: $act." + quoted(answer.text("state"))?.let { " It is now $it." }.orEmpty(), done = true, reread = true)
            "queued" -> Said(
                "Done: $act. ERPNext finishes it in the background" + quoted(answer.text("next_state"))?.let { ", and then it becomes $it" }.orEmpty() +
                    ". This takes a few minutes; read the list again later.",
                done = true, reread = true,
            )
            else -> null
        }
    }

    /** P14: who decided first, when, and what it is now, from the refusal's `now`; only what could be read is said. */
    fun decidedLine(now: Map<*, *>?, clock: LocalDateTime): String {
        val by = readable { person(now?.get("decided_by"))?.shown }
        val at = readable { now?.text("decided_at")?.let(Attendance::time) }
        val state = readable { quoted(now?.text("state")) }
        return "Someone else decided this first" + (by?.let { " ($it" + (at?.let { t -> ", ${Format.inSentence(t, clock)}" } ?: "") + ")" } ?: "") + "." +
            (state?.let { " It is now $it." } ?: "") + " Nothing was decided by you."
    }

    /** P12 to P18: the answer to a decision, for the person. [now]: the refusal's `now`, when it sent one. */
    fun said(action: String, result: SaveResult, code: String?, now: Map<*, *>?, clock: LocalDateTime): Said = when {
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
            accepted(action, result.fields) ?: Said(NO_ANSWER_READ, false, keepId = true)
        code == "decided" -> Said(decidedLine(now, clock), false, reread = true)
        code == "changed" -> Said("This changed after you opened it. Nothing was decided. It has been read again: look at it, then decide.", false, lookAgain = true)
        code == "busy" -> Said("Someone else is deciding this right now. Nothing was decided by you yet. Try again in a moment: it is the same request, so it happens once.", false, keepId = true)
        code == "in_progress" -> Said(Requests.sentence(code)!!, false, keepId = true)
        code == "own_document" -> Said("This is your own document. Someone else must decide it. Nothing was decided.", false)
        code == "not_through_workflow" -> Said("This can only be moved through its approval steps. Nothing was decided. $WEB", false, web = true)
        code == "own_screen" -> Said("This is decided in its own screen. Nothing was decided. $WEB", false, web = true)
        code == "no_workflow" -> Said("This has no approval steps any more. Nothing was decided.", false, reread = true)
        code == "not_found" -> Said("This could not be found. It may be gone. Nothing was decided.", false, reread = true)
        code == "action_missing" || code == "version_needed" -> Said("This copy of the app sent the decision without what the server needs. Nothing was decided. Update the app.", false)
        Requests.sentence(code) != null -> Said(Requests.sentence(code)!!, false)
        code == "not_allowed" || result.outcome == Outcome.NOT_ALLOWED -> Said("You may not take this action on it now. Nothing was decided.", false, reread = true)
        // ERPNext's own sentence (a budget check, a missing field), as the Saver let a person read it.
        code == "refused" || result.outcome == Outcome.REFUSED -> Said(result.sentence + " Nothing was decided.", false, web = true)
        // P18b: the sign-in ended; nothing was carried out, and Try again could not help.
        result.outcome == Outcome.NOT_SIGNED_IN -> Said(result.sentence, false)
        // No connection, a lost answer, a server failure: it may have been done; the same request again.
        else -> Said(result.sentence, false, keepId = true)
    }

    /** P18: the reopened page's line when an earlier decision's answer was lost and the server has not done it. */
    fun resumed(action: String): String =
        "Your earlier decision (${Inbox.short(action)}) did not reach the server, or its answer was lost. Decide again: the same choice is the same request, so it is done only once."

    /** P21: `approval`'s refusal, by its code. */
    fun refusal(status: Int, code: String?): OtherOpen = when {
        status == 401 || status in 300..399 -> OtherOpen.Refused(SIGNED_OUT, web = false)
        code == "own_screen" -> OtherOpen.Refused("This is decided in its own screen. $WEB", web = true)
        code == "no_workflow" -> OtherOpen.Refused("This has no approval steps now. $WEB", web = true)
        code == "not_allowed" || code == "not_found" || status == 403 || status == 404 ->
            OtherOpen.Refused("You may not open this, or it no longer waits. It may be decided already.", web = false)
        else -> OtherOpen.Unreadable(UNREADABLE)
    }

    /**
     * P19, P20: `request_status`'s `found[]` (plain values): the first answer of this decision call, when the server
     * has one; null otherwise (then the same call goes again with the same ID).
     */
    fun firstAnswer(status: RequestStatus?, found: Any?): Map<*, *>? {
        if (status?.state != RequestProgress.DONE) return null
        return (found as? List<*>)?.firstNotNullOfOrNull { row ->
            (row as? Map<*, *>)?.takeIf { it["what"] == "call" && it["method"] == "approval_decide" }?.get("answer") as? Map<*, *>
        }
    }
}
