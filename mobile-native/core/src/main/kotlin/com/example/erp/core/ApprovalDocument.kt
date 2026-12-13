package com.example.erp.core

import java.math.BigDecimal

/**
 * R11, R13, R15 (P-B1, MD 13 Dec: everything in the app): the whole document behind one approval, read before
 * deciding, and the corrected copy (amendment) of a cancelled one. The server's P238 calls (contract b584ec7f6d4e):
 * `approval_document` (GET, as the person: the fields the printed form shows, every table with its lines, at most 500
 * a table with `more`, the attachments; numbers as exact decimal text) and `approval_amend` (POST, a signed decision
 * like `approval_decide`: on the key phone, after the day's check-in, on the version seen, with a reason, once per
 * request ID). One attachment's bytes come through Frappe's own `download_file` (the web's permission check). Nothing
 * is kept on the phone: an opened attachment lives in the app's private folder until Close or the next lock.
 *
 * Path table (one test per row in ApprovalDocumentTest; the screen's side in ServerApprovalsTest):
 *
 * | Row | What comes                                                      | The app                                                              |
 * |:----|:----------------------------------------------------------------|:---------------------------------------------------------------------|
 * | D1  | `fields`: field, label, type, value                             | each in the server's order, by its label                             |
 * | D2  | `tables`: columns and rows, `more`                              | one table each; a row named by its item, description or account, then its other columns in order; `more`: said that only the first 500 lines came |
 * | D3  | Currency, Float, Percent: exact decimal text; Int; Check        | Currency with Indian grouping and every decimal sent, never rounded; Float as sent; Percent with "%"; Int as sent; Check Yes or No |
 * | D4  | header: title, state, docstatus, amount, currency, money, amended_from | the amount through Money.shown; Draft, Submitted or Cancelled said; "Amended from" named; a money document without its amount: the last guard's words |
 * | D5  | text with markup, hidden or turning characters, very long text | tags and hidden characters gone; at most [VALUE_MAX] characters, "…" when cut |
 * | D6  | another document, a damaged part, or not a document at all     | unreadable: nothing is shown as this document, never a shorter page  |
 * | D7  | `attachments`: file_name, file_url, size                        | each by its name and size; one without its address or size is named, not opened |
 * | D8  | opening an attachment                                           | a picture or a PDF opens inside the app once its first bytes match; any other kind is named, with why it does not open yet |
 * | D9  | a cancelled document (docstatus 2)                              | "Make a corrected copy" with a reason (5 to 500 characters), one fingerprint, one request ID kept for Try again; a money document without its amount: not offered |
 * | D10 | `approval_amend`'s answers                                      | done (the new draft named; `repeated` the same), each refusal in plain words; a lost answer: Try again with the same ID |
 */
data class DocLine(val label: String, val value: String)

/** One row of a table: its name (item, description, account) and its other filled columns. */
data class DocRow(val name: String, val lines: List<DocLine>)

/** [more]: the server sent only its first 500 lines. */
data class DocTable(val label: String, val rows: List<DocRow>, val more: Boolean)

/** One attachment. [url] and [size] are null when it cannot be fetched (D7). */
data class DocFile(val name: String, val url: String?, val size: Long?, val view: DriveView)

data class WholeDocument(
    val doctype: String,
    val name: String,
    val title: String?,
    val state: String?,
    /** 0 draft, 1 submitted, 2 cancelled. */
    val docstatus: Int,
    val version: String,
    val amount: BigDecimal?,
    val currency: String?,
    val money: Boolean,
    val amendedFrom: String?,
    val lines: List<DocLine>,
    val tables: List<DocTable>,
    val files: List<DocFile>,
)

/** The whole document's reading: the document, or the sentence and whether Try again can help. */
sealed interface DocGot {
    data class Yes(val document: WholeDocument) : DocGot
    data class No(val sentence: String, val again: Boolean = true) : DocGot
}

/** What one amendment sends, apart from its request ID: a Try again resends exactly this. */
data class Amendment(val doctype: String, val name: String, val version: String, val reason: String)

object ApprovalDocument {
    private const val API = "erpnext_drive_integrations.notifications.api."
    const val READ = API + "approval_document"
    const val AMEND = API + "approval_amend"
    const val FETCH = "frappe.core.doctype.file.file.download_file"

    /** D5: the most characters of one value on the page. */
    const val VALUE_MAX = 1000

    /** Rows of one table drawn at a time; "Show more lines" draws the next. */
    const val ROWS_AT_ONCE = 50

    /** D9: the server's `AMEND_REASON`. */
    const val REASON_MIN = 5
    const val REASON_MAX = 500

    const val UNREADABLE = "The whole document could not be read: no connection, or the answer was damaged."
    const val NO_FILES = "No attachments."
    const val NOT_SHOWN = "The app shows pictures and PDF files. This kind of file does not open on the phone yet."
    const val NO_ADDRESS = "This attachment has no file the app can fetch."
    const val NOT_WHAT_IT_SAYS = "This file is not the kind its name says, so it is not shown."
    const val FILE_NOT_ALLOWED = "The company system did not let you open this attachment."
    const val MORE_LINES = "This table has more lines than the app receives at once. The first 500 are shown."
    const val AMOUNT_MISSING = "The company system did not send this document's amount to you. Ask your admin to let your role read the amount."
    const val REASON_SHORT = "Write why, in at least 5 characters."

    /** D2: the columns that name a row, the first one filled wins. */
    private val ROW_NAMES = listOf("item_name", "item_code", "description", "account_head", "account", "expense_type", "leave_type")

    private val TAG = Regex("<[^>]*>")
    private val SPACES = Regex("\\s+")
    private val ENTITIES = mapOf("&nbsp;" to " ", "&lt;" to "<", "&gt;" to ">", "&quot;" to "\"", "&#39;" to "'", "&amp;" to "&")
    private val DECIMAL = Regex("-?\\d+(\\.\\d+)?")

    /** A thrown "unreadable": one damaged part makes the whole answer unreadable, never a shorter page. */
    private class Damaged : RuntimeException()

    fun args(doctype: String, name: String): Map<String, String?> = mapOf("doctype" to doctype, "name" to name)

    fun fetchArgs(file: DocFile): Map<String, String?> = mapOf("file_url" to file.url)

    private fun Map<*, *>.string(key: String): String? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().ifEmpty { null }
        else -> throw Damaged()
    }

    private fun Map<*, *>.must(key: String): String = string(key) ?: throw Damaged()

    private fun list(value: Any?): List<Map<*, *>> = when (value) {
        null -> emptyList()
        is List<*> -> value.map { it as? Map<*, *> ?: throw Damaged() }
        else -> throw Damaged()
    }

    private fun whole(value: Any?): Long? = when (value) {
        null -> null
        is Int -> value.toLong()
        is Long -> value
        is String -> value.trim().toLongOrNull() ?: throw Damaged()
        is Double -> value.takeIf { it % 1.0 == 0.0 }?.toLong() ?: throw Damaged()
        else -> throw Damaged()
    }

    private fun yes(value: Any?): Boolean = when (value) {
        null, false, "false" -> false
        true, "true" -> true
        else -> throw Damaged()
    }

    /** D1 to D7: `approval_document`'s answer for [doctype] [name]; null when it is not that document or is damaged. */
    fun document(answer: Map<String, Any?>, doctype: String, name: String): WholeDocument? = try {
        if (answer["doctype"] != doctype || answer["name"] != name) throw Damaged()
        val amount = answer.string("amount")?.let { if (DECIMAL.matches(it)) BigDecimal(it) else throw Damaged() }
        val lines = list(answer["fields"]).mapNotNull { f -> line(f.must("label"), f.string("type"), f["value"]) }
        val tables = list(answer["tables"]).map { t ->
            val columns = list(t["columns"]).map { c -> Triple(c.must("field"), c.must("label"), c.string("type")) }
            DocTable(clean(t.must("label")), list(t["rows"]).mapIndexed { i, r -> row(r, columns, i) }, yes(t["more"]))
        }
        WholeDocument(
            doctype, name, answer.string("title")?.let(Inbox::short), answer.string("state")?.let(Inbox::short),
            whole(answer["docstatus"])?.toInt()?.takeIf { it in 0..2 } ?: throw Damaged(), answer.must("version"),
            amount, answer.string("currency"), yes(answer["money"]), answer.string("amended_from")?.let(Inbox::short),
            lines, tables, files(answer["attachments"]) ?: throw Damaged(),
        )
    } catch (e: Damaged) {
        null
    }

    private fun row(map: Map<*, *>, columns: List<Triple<String, String, String?>>, index: Int): DocRow {
        val named = ROW_NAMES.firstOrNull { text(map[it]) != null }
        val lines = columns.filter { it.first != named }.mapNotNull { (field, label, type) -> line(label, type, map[field]) }
        return DocRow(named?.let { text(map[it]) } ?: "Line ${index + 1}", lines)
    }

    /** D3, D5: one value as the person reads it by its type; null when it holds nothing; throws on a damaged value. */
    private fun line(label: String, type: String?, value: Any?): DocLine? {
        val shown = when {
            value == null -> null
            value is Map<*, *> || value is List<*> -> throw Damaged()
            type == "Check" -> when (value) {
                true, "true" -> "Yes"
                false, "false" -> "No"
                else -> throw Damaged()
            }
            type == "Currency" || type == "Float" || type == "Percent" -> {
                val text = (value as? String)?.trim()?.takeIf { DECIMAL.matches(it) } ?: throw Damaged()
                val n = BigDecimal(text)
                when (type) {
                    "Currency" -> Money.indian(n, n.scale().coerceIn(0, Money.MOST_DECIMALS))
                    "Percent" -> n.toPlainString() + "%"
                    else -> n.toPlainString()
                }
            }
            type == "Int" -> whole(value).toString()
            else -> text(value as? String ?: value.toString())
        }
        return shown?.let { DocLine(clean(label), it) }
    }

    private fun clean(label: String) = text(label) ?: "Field"

    /** D5: a text someone wrote, made safe to show: no markup, no hidden or turning characters, at most [VALUE_MAX]. */
    fun text(value: Any?): String? {
        var plain = (value as? String ?: return null).replace(TAG, " ")
        for ((entity, char) in ENTITIES) plain = plain.replace(entity, char)
        val clean = plain.split(SPACES).map(Inbox::short).filter { it.isNotEmpty() }.joinToString(" ")
        if (clean.isEmpty()) return null
        return if (clean.length <= VALUE_MAX) clean else clean.substring(0, if (Character.isHighSurrogate(clean[VALUE_MAX - 1])) VALUE_MAX - 1 else VALUE_MAX) + "…"
    }

    /** D7: the attachments; null when the list cannot be read. */
    fun files(list: Any?): List<DocFile>? = try {
        list(list).map { map ->
            val url = map.string("file_url")?.takeIf { it.startsWith("/") && it.none(Char::isISOControl) }
            val name = text(map["file_name"]) ?: url?.substringAfterLast('/')?.let(::text) ?: "Attachment"
            DocFile(name, url, whole(map["size"])?.takeIf { it > 0 }, view(name))
        }
    } catch (e: Damaged) {
        null
    }

    /** D8: how an attachment opens, by its name's ending (its first bytes are checked again once fetched). */
    fun view(name: String): DriveView = when (name.substringAfterLast('.', "").lowercase(java.util.Locale.ROOT)) {
        "pdf" -> DriveView.PDF
        "png", "jpg", "jpeg", "gif", "webp" -> DriveView.PICTURE
        else -> DriveView.COMPUTER_ONLY
    }

    /** D7, D8: why an attachment is not fetched; null when it may be. */
    fun notOpened(file: DocFile): String? = when {
        file.view != DriveView.PICTURE && file.view != DriveView.PDF -> NOT_SHOWN
        file.url == null || file.size == null -> NO_ADDRESS
        else -> null
    }

    /** "bill.pdf · 840 KB"; no size when it is unknown. */
    fun fileLine(file: DocFile): String = listOfNotNull(file.name, file.size?.let(DriveFiles::size)).joinToString(" · ")

    /** D4: the amount as the person reads it, or the last guard's words; null for a document without one. */
    fun amountLine(doc: WholeDocument): String? = doc.amount?.let { Money.shown(it, doc.currency) } ?: if (doc.money) AMOUNT_MISSING else null

    /** D4: the document's stage in words, with its workflow state. */
    fun stage(doc: WholeDocument): String = when (doc.docstatus) {
        2 -> "Cancelled"
        1 -> "Submitted"
        else -> "Draft"
    } + (doc.state?.let { " · $it" } ?: "")

    // ---------- D9, D10: a corrected copy of a cancelled document ----------

    /** D9: offered only for a cancelled document whose amount, if it is money, came. */
    fun amendable(doc: WholeDocument): Boolean = doc.docstatus == 2 && !(doc.money && doc.amount == null)

    /** D9: why the typed reason cannot go yet; null when it can. */
    fun reasonProblem(reason: String): String? = if (reason.split(SPACES).filter { it.isNotEmpty() }.joinToString(" ").length < REASON_MIN) REASON_SHORT else null

    fun amendment(doc: WholeDocument, reason: String): Amendment = Amendment(doc.doctype, doc.name, doc.version, reason.trim().take(REASON_MAX))

    fun amendArgs(a: Amendment, requestId: String): Map<String, String?> =
        mapOf("doctype" to a.doctype, "name" to a.name, "version" to a.version, "reason" to a.reason, "request_id" to requestId)

    /** One request ID per amendment as sent. */
    fun key(a: Amendment): String = listOf("amend", a.doctype, a.name, a.version, a.reason).joinToString("\n")

    /** D9: exactly what the fingerprint signs. */
    fun question(doc: WholeDocument, reason: String): String =
        "Make a corrected copy of ${Inbox.short(doc.name)}" + (doc.title?.let { ": $it" } ?: "") + ". Reason: " + Inbox.short(reason)

    /** D10: the answer to an amendment, for the person. [amended]: an `already_amended` refusal's new draft. */
    fun said(result: SaveResult, code: String?, amended: String?): Said = when {
        result.kept -> Said(result.sentence, false, keepId = true, kept = true)
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
            result.fields.takeIf { it["code"] == "done" }?.get("name")
                ?.let { Said("Done: the corrected copy ${Inbox.short(it)} is made as a draft. The sender checks it and sends it for approval again.", true) }
                ?: Said(OtherApprovals.NO_ANSWER_READ, false, keepId = true)
        else -> when (code) {
            "not_cancelled" -> Said("Only a cancelled document gets a corrected copy. Cancel it first on its approval page. Nothing was made.", false)
            "already_amended" -> Said("A corrected copy was made already" + (amended?.let { ": ${Inbox.short(it)}" } ?: "") + ". Nothing new was made.", false)
            "amend_off" -> Said("Your company does not make corrected copies of this kind of document in the app. Ask your admin. Nothing was made.", false)
            "not_allowed" -> Said("You may not make a corrected copy of this document. Nothing was made.", false)
            "changed" -> Said("This document changed after you opened it. Nothing was made. It has been read again: look at it, then try again.", false, lookAgain = true)
            "busy" -> Said("Someone else is working on this document right now. Nothing was made yet. Try again in a moment: it is the same request, so it happens once.", false, keepId = true)
            "reason_needed" -> Said("Write why, in at least 5 characters. Nothing was made.", false)
            "no_workflow" -> Said("This document has no approval steps any more. Nothing was made.", false)
            "own_screen" -> Said("This document is handled in its own screen, not here. Nothing was made.", false)
            "not_found" -> Said("This document could not be found. It may be gone. Nothing was made.", false)
            "version_needed", "request_id_needed" -> Said("This copy of the app sent the request without what the company system needs. Nothing was made. Update the app.", false)
            "request_id_mismatch" -> Said("The app sent this request under another one's number. Nothing was made. Open the document again.", false)
            "refused" -> Said(result.sentence + " Nothing was made.", false)
            else -> OtherApprovals.refusalSaid(code)?.let { Said(it.sentence.replace("Nothing was decided.", "Nothing was made."), false) } ?: when (result.outcome) {
                Outcome.NOT_SIGNED_IN -> Said("You are signed out. Sign in again; nothing was made.", false)
                Outcome.NOT_ALLOWED -> Said("You may not make a corrected copy of this document. Nothing was made.", false)
                Outcome.REFUSED -> Said(result.sentence + " Nothing was made.", false)
                // No connection, a lost answer, a server failure: it may have been made; the same request again.
                else -> Said(result.sentence, false, keepId = true)
            }
        }
    }
}
