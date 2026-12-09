package com.example.erp.core

/**
 * A whole attendance sheet approved in one signed step (`review_many`, API.md "review and review_many"; b72).
 *
 * Read live with `approvals` for one site, never from a kept copy; only online: a decision is never sent later
 * (Outbox C15, SendClass.NEVER). One request ID per sheet as the person saw it, so a resend after a lost answer is
 * carried out once. Behaviour follows the server's `code` and `rule`, never its sentence.
 *
 * Path table (one test each in SheetReviewTest):
 * | Row | Case                                                    | Rule                                                         |
 * |-----|---------------------------------------------------------|--------------------------------------------------------------|
 * | S1  | `approvals` rows                                        | read; a damaged row makes the sheet unreadable (null)        |
 * | S2  | rows I may not decide, or without a revision            | shown, never counted, never sent                             |
 * | S3  | the call                                                | names as {name, revision}, decision Approve, the request ID  |
 * | S4  | the same sheet again                                    | the same ID key; another revision or entry: another key      |
 * | S5  | all done                                                | each `done` is approved; the summary counts them             |
 * | S6  | partial                                                 | per entry: done, or its refusal in plain words               |
 * | S7  | every refusal code and rule                             | `changed`, `not_allowed`, `refused` with `rule`; unknown too |
 * | S8  | no connection, lost answer, refusal at the top          | nothing claimed; a lost answer keeps the ID                  |
 * | S9  | a 2xx answer without a readable list                    | nothing claimed done; read the sheet again                   |
 */
object SheetReview {
    const val APPROVALS = "erpnext_drive_integrations.custom_hr.api.approvals"
    const val METHOD = "erpnext_drive_integrations.custom_hr.api.review_many"

    /** The server takes at most this many in one call (`selection_size`); `approvals` answers at most as many. */
    const val MOST = 200

    /** One row of `approvals`. [cautions]: what is out of the ordinary, in words. */
    data class Row(
        val name: String, val employeeName: String, val date: String, val shift: String?, val status: String?,
        val revision: Int?, val canReview: Boolean, val cautions: List<String>,
    )

    /** One entry's answer: [done] by the server's `code`; [sentence] for the person. */
    data class Result(val name: String, val done: Boolean, val sentence: String)

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }
    private fun Map<*, *>.yes(key: String): Boolean = when (val v = this[key]) {
        is Boolean -> v
        is Number -> v.toInt() == 1
        is String -> v.trim() == "1" || v.trim().equals("true", ignoreCase = true)
        else -> false
    }
    private fun Map<*, *>.whole(key: String): Int? = when (val v = this[key]) {
        is Number -> v.toInt()
        is String -> v.trim().toDoubleOrNull()?.toInt()
        else -> null
    }

    /** S1: `approvals`' rows; null when the answer or any row cannot be read. */
    fun rows(answer: Any?): List<Row>? = (answer as? List<*>)?.map { r ->
        r as? Map<*, *> ?: return null
        Row(
            r.text("name") ?: return null, r.text("employee_name") ?: return null, r.text("attendance_date") ?: return null,
            r.text("shift"), r.text("attendance_status"), r.whole("revision"), r.yes("can_review"),
            listOfNotNull(
                "Flagged by the engineer.".takeIf { r.yes("verification_flagged") },
                when (r.text("face_chosen_by")) {
                    "by_hand" -> "Marked by hand, not by face."
                    "picked" -> "The name was picked after the face was not recognised."
                    else -> null
                },
                "Marked by someone who no longer marks here.".takeIf { r.yes("captured_by_removed") },
                Attendance.OTHER_TEAM.takeIf { r.yes("other_team_mark") },
            ),
        )
    }

    /** S2: the rows this step decides: mine, each with the revision I saw, at most [MOST]. */
    fun mine(rows: List<Row>): List<Row> = rows.filter { it.canReview && it.revision != null }.distinctBy { it.name }.take(MOST)

    /** What the fingerprint signs: how many, at which site. */
    fun question(count: Int, site: String): String = "Approve $count attendance ${if (count == 1) "entry" else "entries"}: ${Inbox.short(site)}"

    /** S3: the call's fields. */
    fun args(rows: List<Row>, requestId: String): Map<String, String?> = mapOf(
        "names" to rows.joinToString(",", "[", "]") { Attendance.json(mapOf("name" to it.name, "revision" to it.revision)) },
        "decision" to Verdict.APPROVE.server,
        "request_id" to requestId,
    )

    /** S4: which request ID a retry uses: one per site and exactly these entries at these revisions. */
    fun idKey(site: String, rows: List<Row>): String = (listOf("review_many", site) + rows.map { "${it.name}@${it.revision}" }.sorted()).joinToString("\n")

    /** S5 to S7: each entry's answer; null when the list cannot be read (S9). */
    fun results(answer: Any?): List<Result>? = (answer as? List<*>)?.map { r ->
        r as? Map<*, *> ?: return null
        val name = r.text("name") ?: return null
        val code = r.text("code") ?: return null
        if (code == "done" && r["ok"] != false) Result(name, true, "Approved.")
        else Result(name, false, entrySentence(code, r.text("rule"), r.text("error")))
    }

    private val NO_TRACE = Trace("", "", 0, emptyList())

    /** S7: one entry's refusal in plain words: the rule's own code first (P158), then the three codes; the same table as `review`. */
    fun entrySentence(code: String, rule: String?, error: String?): String {
        val refused = SaveResult(Outcome.REFUSED, readable(error) ?: "The server did not accept this one, and gave no reason.", NO_TRACE)
        return Approvals.said(Verdict.APPROVE, refused, rule?.takeIf { it != "refused" } ?: code).sentence
    }

    /** S5, S6: the summary over the entries. */
    fun summary(results: List<Result>): String {
        val done = results.count { it.done }
        val not = results.size - done
        return listOfNotNull(
            "$done approved.".takeIf { done > 0 },
            "$not not approved: see why below.".takeIf { not > 0 },
        ).joinToString(" ").ifEmpty { "Nothing was approved." }
    }

    /** S9: a 2xx answer whose list could not be read. */
    const val UNREADABLE = "The answer could not be read, so the app cannot tell what was approved. Read the sheet again."

    /** S8: the whole call failed or was refused at the top: the same table as one decision. */
    fun whole(result: SaveResult, code: String?): Said = Approvals.said(Verdict.APPROVE, result, code)
}
