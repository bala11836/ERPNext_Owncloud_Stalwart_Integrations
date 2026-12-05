package com.example.erp.core

/*
 * The project manager's and the admin's side of the phone sign-up (P82, sir's API.md "Phone sign-up" at 91d5286,
 * contract 5ce39daadfb9): a request waits in their Inbox (`waiting`, doctype `Phone Sign-up Request`, reason
 * `verify`); its page is `detail`; the project manager confirms the identity (`confirm_identity`, the check code typed
 * from the person's phone, the document's type, the phone's list checked), the admin approves (`approve`), either
 * refuses (`refuse`, with a reason). Every decision is signed with the fingerprint and sent once per request ID. The
 * buttons are exactly the server's `actions`. These are the rules, free of Android.
 *
 * Path table (one test per row in SignupCheckTest; through the real connection in SignupCheckScreenTest):
 *
 * | #    | Way in                                                    | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | SC1  | an Inbox row of doctype `Phone Sign-up Request`           | opens this page (not the web); its heading says what to do       |
 * | SC2  | `detail` read                                             | name, state, version and actions required; a damaged item is    |
 * |      |                                                           | unreadable, never empty; the photo only as a jpeg/png/webp data |
 * |      |                                                           | URL                                                             |
 * | SC3  | the buttons                                               | exactly the item's `actions` (confirm_identity, approve, refuse)|
 * | SC4  | confirm: the code, the document, the phone's list         | 6 digits, one of the six documents, the list ticked; otherwise  |
 * |      |                                                           | the problem is said and nothing is sent                         |
 * | SC5  | the fields of each call                                   | exactly API.md's, with `version` and `request_id`               |
 * | SC6  | the fingerprint question                                  | names the person and the decision                               |
 * | SC7  | `done`                                                    | the decision's own sentence; the list is read again             |
 * | SC8  | `check_code_wrong` refused                                | "not the code on their phone", type it again (a new request ID) |
 * | SC9  | `check_code_wrong` answered (the last allowed miss)        | the request is refused: said, the list read again               |
 * | SC10 | `busy` (409), `in_progress`, no answer                    | Try again with the same request ID                              |
 * | SC11 | `decided`, `changed`, `expired`                           | said; read it again                                             |
 * | SC12 | every other refusal code                                  | its own sentence                                                |
 * | SC13 | refuse without a reason, or one over 280 letters           | said; nothing sent                                              |
 */

/** One sign-up request as `detail` (or `pending`) gives it. [photo] only for the project manager while the check waits. */
data class SignupItem(
    val name: String,
    val state: String,
    val version: String,
    val actions: Set<String>,
    val personName: String,
    val email: String?,
    val mobile: String?,
    val kind: String?,
    val requestedAt: String?,
    val expiresAt: String?,
    val checkerRole: String?,
    val photo: String?,
) {
    override fun toString(): String = "SignupItem($name)" // a person's details: never printed
}

/** A decision on a sign-up request. [action] is the server's word in `actions`, [method] its call. */
enum class SignupDecision(val action: String, val method: String, val word: String) {
    CONFIRM("confirm_identity", SignupChecks.CONFIRM, "Confirm identity"),
    APPROVE("approve", SignupChecks.APPROVE, "Approve"),
    REFUSE("refuse", SignupChecks.REFUSE, "Refuse"),
}

/** What the page says after a decision; [keepId]: Try again is the same request; [reread]: read the request again. */
data class SignupSaid(val sentence: String, val done: Boolean = false, val keepId: Boolean = false, val reread: Boolean = false)

object SignupChecks {
    const val DOCTYPE = "Phone Sign-up Request"
    private const val API = "erpnext_drive_integrations.phone_app.mobile_signup."
    const val PENDING = API + "pending"
    const val DETAIL = API + "detail"
    const val CONFIRM = API + "confirm_identity"
    const val APPROVE = API + "approve"
    const val REFUSE = API + "refuse"

    /** The documents a project manager may check (API.md); the type only, never the number. */
    val DOCUMENTS = listOf("Aadhaar", "PAN card", "Driving licence", "Voter ID", "Passport", "Company ID card")
    const val REASON_MAX = 280

    /** SC1. */
    fun isSignup(item: WaitingItem): Boolean = item.doctype == DOCTYPE

    /** SC1. */
    fun heading(item: WaitingItem): String = if (item.reason == "verify") "Phone sign-up to check" else "Phone sign-up waiting"

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** SC2: one item as plain values (lists may come as a list or as JSON text already read by the app). */
    fun item(row: Map<*, *>?): SignupItem? {
        row ?: return null
        val name = row.text("name") ?: return null
        val state = row.text("state") ?: return null
        val version = row.text("version") ?: return null
        val actions = (row["actions"] as? List<*>)?.map { it as? String ?: return null }?.toSet() ?: return null
        val person = row.text("person_name") ?: listOfNotNull(row.text("first_name"), row.text("surname")).joinToString(" ").ifEmpty { return null }
        val photo = row.text("photo")?.takeIf { p -> listOf("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,").any { p.startsWith(it) } }
        return SignupItem(name, state, version, actions, person, row.text("email"), row.text("mobile"), row.text("kind"), row.text("requested_at"), row.text("expires_at"), row.text("checker_role"), photo)
    }

    /** SC3: the decisions this person may make on it, in the page's order. */
    fun choices(item: SignupItem): List<SignupDecision> = SignupDecision.entries.filter { it.action in item.actions }

    /** SC4, SC13: the problem with what was typed, or null. */
    fun problem(decision: SignupDecision, code: String, document: String?, listSeen: Boolean, reason: String): String? = when (decision) {
        SignupDecision.CONFIRM -> when {
            code.trim().length != 6 || !code.trim().all { it in '0'..'9' } -> "Type the 6 digits shown on the person's phone."
            document !in DOCUMENTS -> "Choose the original document you checked."
            !listSeen -> "Check the phone's fingerprints and faces with the person first, and tick that only theirs are left."
            else -> null
        }
        SignupDecision.APPROVE -> null
        SignupDecision.REFUSE -> when {
            reason.isBlank() -> "Say why the request is refused."
            reason.trim().length > REASON_MAX -> "Say it in at most $REASON_MAX letters."
            else -> null
        }
    }

    /** SC5: the call's fields, exactly API.md's. */
    fun args(decision: SignupDecision, item: SignupItem, code: String, document: String?, reason: String, requestId: String): Map<String, String?> = when (decision) {
        SignupDecision.CONFIRM -> linkedMapOf(
            "name" to item.name, "check_code" to code.trim(), "id_document" to document, "phone_list_seen" to "1", "version" to item.version, "request_id" to requestId,
        )
        SignupDecision.APPROVE -> linkedMapOf("name" to item.name, "version" to item.version, "request_id" to requestId)
        SignupDecision.REFUSE -> linkedMapOf("name" to item.name, "reason" to reason.trim(), "version" to item.version, "request_id" to requestId)
    }

    /** The key a decision's request ID is kept under: the same content is the same request (Try again). */
    fun idKey(decision: SignupDecision, item: SignupItem, code: String, document: String?, reason: String): String =
        listOf("signup", item.name, item.version, decision.action, code.trim(), document.orEmpty(), reason.trim()).joinToString("\u0000")

    /** SC6. */
    fun question(decision: SignupDecision, item: SignupItem, document: String?): String = when (decision) {
        SignupDecision.CONFIRM -> "Confirm that you met ${item.personName} in person, checked their original ${document ?: "document"}, and that only their fingerprints and face are on their phone."
        SignupDecision.APPROVE -> "Approve ERP Mobile for ${item.personName} on the phone they asked from."
        SignupDecision.REFUSE -> "Refuse the phone sign-up of ${item.personName}."
    }

    /** SC7 to SC12: what an answer means. [code] is the refusal's code, or the answered `code` of a saved call. */
    fun said(decision: SignupDecision, outcome: Outcome, code: String?, fallback: String): SignupSaid {
        if (outcome == Outcome.SAVED || outcome == Outcome.STORED_DIFFERENTLY) return when (code) {
            "check_code_wrong" -> SignupSaid("That was the last wrong code allowed, so the request is refused. The person asks again from their phone.", done = true, reread = true)
            else -> SignupSaid(
                when (decision) {
                    SignupDecision.CONFIRM -> "Identity confirmed. An admin approves next."
                    SignupDecision.APPROVE -> "Approved. The person's phone makes its key the next time the app is open."
                    SignupDecision.REFUSE -> "Refused. The person is told."
                },
                done = true, reread = true,
            )
        }
        return when (code) {
            "busy", "in_progress" -> SignupSaid("Nothing was done yet: the server was busy with this request. Tap Try again: it is the same request, so it is done once.", keepId = true)
            "check_code_wrong" -> SignupSaid("That is not the code on the person's phone. Read it again from their screen and type it again.")
            "decided" -> SignupSaid("This request was decided already, or it moved on. Read it again.", reread = true)
            "changed" -> SignupSaid("This request changed since you opened it. Read it again.", reread = true)
            "expired" -> SignupSaid("This request waited too long and has run out. The person asks again.", reread = true)
            "person_inactive" -> SignupSaid("This person left or their account is switched off, so nothing was done.")
            "own_request" -> SignupSaid("This is your own request. Someone else decides it.")
            "not_allowed" -> SignupSaid("This request is not for you to decide.")
            "not_found" -> SignupSaid("This request is no longer there.", reread = true)
            "id_document_needed" -> SignupSaid("Choose the original document you checked.")
            "phone_list_needed" -> SignupSaid("Tick that the phone's fingerprints and faces were checked.")
            "reason_needed" -> SignupSaid("Say why the request is refused.")
            "version_needed" -> SignupSaid("This copy of the app sent the decision without the request's version. Update the app.")
            "second_approver_needed" -> SignupSaid("You confirmed this person's identity, so another admin approves.")
            "no_erp_user" -> SignupSaid("The person has no ERP user yet. Make it with their full mail address, then approve.")
            "account_changed" -> SignupSaid("The person's account is not the one fixed at the identity check. Check it on the web.")
            "no_signin_account" -> SignupSaid("The person has no account in the sign-in service yet. Add it there first, then approve.")
            "signin_admin_account" -> SignupSaid("The person is a sign-in administrator: their key is issued by a sign-in administrator, not here.")
            "signin_service_not_configured" -> SignupSaid("The sign-in service is not set up for phone sign-up. Tell the operator. Nothing was approved.")
            "signin_service_error" -> SignupSaid("The sign-in service did not answer or refused. Nothing was approved. Try again later.")
            "not_available" -> SignupSaid("Phone sign-up is switched off on the server.")
            null -> SignupSaid(fallback, keepId = outcome == Outcome.NO_CONNECTION || outcome == Outcome.SERVER_FAILED)
            else -> Requests.sentence(code)?.let { SignupSaid(it, keepId = code == "in_progress") } ?: SignupSaid("The server did not take this. Ask your admin.")
        }
    }
}
