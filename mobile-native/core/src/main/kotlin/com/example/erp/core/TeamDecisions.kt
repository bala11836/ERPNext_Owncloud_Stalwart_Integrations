package com.example.erp.core

import java.time.LocalDateTime

/*
 * Team requests in the app (R8 of the web-only gaps plan, 13 Dec 2026; API.md "Team requests and the approval screen",
 * P159): a worker's first team (`Setup`) or a change of team (`Change`), asked by the project's HR Exec, the HR Head or
 * the admin, decided by whom the approval screen names, never by the person who asked. Read with `team_requests`
 * (Pending, those the person may see) and decided with `team_request_decide`, a signed decision (SignedDecision SD1,
 * Outbox C18: only online, never queued by the app's own hand). The server's `waiting` does not list team requests
 * today, so Inbox reads `team_requests` beside it and lists those with `can_decide` (server need T1 in the README).
 *
 * Path table (one test per row in TeamDecisionsTest):
 *
 * | #   | Way in                                                 | Result                                                       |
 * |-----|--------------------------------------------------------|--------------------------------------------------------------|
 * | T1  | `team_requests` rows                                   | name, site, worker, department, kind, new department, both   |
 * |     |                                                        | team leads and who asked (names only, never user IDs), when, |
 * |     |                                                        | remarks, machine, `version`, `can_decide` read               |
 * | T2  | a row without name, worker or kind, a kind not Setup or| the whole list unreadable (null): never shorter              |
 * |     | Change, a yes/no that is neither, a name that is no    |                                                              |
 * |     | text, no list                                          |                                                              |
 * | T3  | Inbox                                                  | only rows with `can_decide`, as waiting rows of doctype      |
 * |     |                                                        | [DOCTYPE]; one `waiting` already lists is not listed twice   |
 * | T4  | the page                                               | the row read again by its name (`team_requests`); gone: the  |
 * |     |                                                        | request no longer waits; `can_decide` false: [NOTHING_FOR_YOU] |
 * |     |                                                        | and Read it again; never the web                             |
 * | T5  | the fingerprint question                               | the decision, first team or change, the worker, the site, the|
 * |     |                                                        | new lead; a remark shortened; no hidden characters           |
 * | T6  | the fields sent                                        | name, decision (Approve or Reject), version, request_id, a   |
 * |     |                                                        | remark only when typed; no version: nothing is sent          |
 * | T7  | a remark over 2,000 characters                         | not sent; the rule says why                                  |
 * | T8  | the answer                                             | done: the decision's own sentence; `own_request`,            |
 * |     |                                                        | `already_decided`, `changed`, `version_needed`, `not_found`, |
 * |     |                                                        | `not_allowed`, the team rule codes: their sentences; the rest|
 * |     |                                                        | as Approvals (kept, retry, key phone, request IDs)           |
 */

/** One team request as `team_requests` gives it. Names are shown; the user IDs behind them are not kept. */
data class PendingTeamRequest(
    val name: String,
    val site: String?,
    val employee: String,
    val employeeName: String,
    val department: String?,
    /** True for a change of team, false for a worker's first team. */
    val change: Boolean,
    val newDepartment: String?,
    val currentLead: String?,
    val newLead: String?,
    val machineRequired: Boolean,
    val remarks: String?,
    val requestedBy: String?,
    val requestedAt: LocalDateTime?,
    /** The `version` (the revision) the decision sends back; null: none was sent, so nothing can be decided. */
    val version: String?,
    val canDecide: Boolean,
)

object TeamDecisions {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    const val LIST = HR + "team_requests"
    const val DECIDE = HR + "team_request_decide"
    const val DOCTYPE = "Field Team Request"
    private const val MARK = "team:"

    const val HEADING = "Team request to decide"
    const val NOTHING_FOR_YOU = "Nothing here is yours to decide now: someone else decides it, or it changed meanwhile. Read it again to see the latest."
    const val GONE = "This team request no longer waits: it was decided or closed."
    const val NOT_READ = "Team requests waiting for you could not be read."

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** T1, T2: the rows (plain values, the answer's list); null when any of it cannot be read. */
    fun rows(value: Any?): List<PendingTeamRequest>? = (value as? List<*>)?.map { item ->
        val r = item as? Map<*, *> ?: return null
        for (key in listOf("site", "department", "new_department", "remarks", "requested_at")) if (r[key] != null && r[key] !is String) return null
        PendingTeamRequest(
            name = r.text("name") ?: return null,
            site = r.text("site"),
            employee = r.text("employee") ?: return null,
            employeeName = r.text("employee_name") ?: r.text("employee")!!,
            department = r.text("department"),
            change = when (r.text("kind")) {
                "Change" -> true
                "Setup" -> false
                else -> return null
            },
            newDepartment = r.text("new_department"),
            currentLead = Format.person(r, "current_supervisor") { return null },
            newLead = Format.person(r, "new_supervisor") { return null },
            machineRequired = yesNo(r["machine_required"]) ?: return null,
            remarks = r.text("remarks"),
            requestedBy = Format.person(r, "requested_by") { return null },
            requestedAt = r.text("requested_at")?.let { Attendance.time(it) ?: return null },
            version = when (val v = r["version"] ?: r["revision"]) {
                is Number -> v.toLong().toString()
                is String -> v.trim().takeIf { it.isNotEmpty() }
                else -> null
            },
            canDecide = yesNo(r["can_decide"]) ?: return null,
        )
    }

    /** T3: the rows this person decides, as Inbox rows. */
    fun waiting(rows: List<PendingTeamRequest>): List<WaitingItem> = rows.filter { it.canDecide }.map {
        WaitingItem(MARK + it.name, "approval", null, DOCTYPE, it.name, it.requestedAt, null)
    }

    /** T3: Inbox's rows with the team requests `waiting` does not list already, oldest first. */
    fun merge(items: List<WaitingItem>, team: List<WaitingItem>): List<WaitingItem> {
        val listed = items.filter { it.doctype == DOCTYPE }.map { it.name }.toSet()
        return (items + team.filter { it.name !in listed }).sortedBy { it.since ?: LocalDateTime.MAX }
    }

    fun isTeam(item: WaitingItem): Boolean = item.doctype == DOCTYPE

    /** What the page's heading says. */
    fun heading(r: PendingTeamRequest): String = if (r.change) "Team change to decide" else "First team to decide"

    /** The lines the person reads before deciding. */
    fun lines(r: PendingTeamRequest, siteLabel: String?): List<String> = listOfNotNull(
        siteLabel?.let { "Site: $it" },
        r.department?.let { "Department: $it" },
        r.newDepartment?.let { "New department: $it" },
        if (r.change) r.currentLead?.let { "Now in the team of: $it" } else "No team yet.",
        "New team lead: ${r.newLead ?: "not named"}",
        "Needs a machine.".takeIf { r.machineRequired },
        listOfNotNull(r.requestedBy?.let { "Asked by $it" } ?: "Asked", r.requestedAt?.let { Format.date(it.toLocalDate()) + ", " + Attendance.clock(it) }).joinToString(", "),
        r.remarks?.let { "Remarks: $it" },
    )

    /** T7: why a remark cannot go; null when it can. */
    fun remarkProblem(remark: String): String? = if (remark.trim().length > Attendance.MAX_REMARKS) "At most 2,000 characters." else null

    private const val REMARK_SHOWN = 60

    /** T5: exactly what the fingerprint signs. */
    fun question(approve: Boolean, r: PendingTeamRequest, siteLabel: String?, remark: String): String {
        val said = Inbox.short(remark).let { if (it.length > REMARK_SHOWN) it.take(REMARK_SHOWN).trimEnd() + "..." else it }
        return (if (approve) "Approve " else "Reject ") + (if (r.change) "team change: " else "first team: ") +
            listOfNotNull(Inbox.short(r.employeeName), siteLabel?.let(Inbox::short), r.newLead?.let { "new team lead " + Inbox.short(it) }).joinToString(", ") +
            (if (said.isNotEmpty()) ". Remark: $said" else "")
    }

    /** T6: the fields of one decision; null without a version (nothing is sent). */
    fun args(approve: Boolean, r: PendingTeamRequest, remark: String, requestId: String): Map<String, String?>? {
        val version = r.version ?: return null
        return listOfNotNull(
            "name" to r.name, "decision" to (if (approve) "Approve" else "Reject"), "version" to version, "request_id" to requestId,
            remark.trim().takeIf { it.isNotEmpty() }?.let { "remarks" to it },
        ).toMap()
    }

    /** One request ID per request, version, decision and remark: a retry is the same request. */
    fun idKey(approve: Boolean, r: PendingTeamRequest, remark: String): String = listOf(DECIDE, r.name, r.version.orEmpty(), approve.toString(), remark.trim()).joinToString("\n")

    /** T8: the answer, for the person. */
    fun said(approve: Boolean, result: SaveResult, code: String?): Said = when {
        result.kept -> Said(result.sentence, false, keepId = true, kept = true)
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> Said(
            if (approve) "Approved. The worker's team is set now, and the new team lead is told." else "Rejected. Nothing changes for the worker; the person who asked is told.",
            done = true,
        )
        code == "own_request" -> Said("You asked for this yourself, so someone else decides it. Nothing was decided.", false)
        code == "already_decided" -> Said("This team request was decided already. Nothing was decided now.", false, reread = true)
        code == "changed" -> Said("This request, or the worker's team, changed after you opened it. Nothing was decided. Look at it again.", false, lookAgain = true)
        code == "version_needed" -> Said("This request came without its version. Nothing was decided. Look at it again.", false, lookAgain = true)
        code == "not_found" -> Said("This team request could not be found. It may be gone. Nothing was decided.", false, reread = true)
        code == "not_allowed" -> Said("Only the approver your company named for team requests decides this. Nothing was decided.", false)
        code == "other_department" -> Said("The new team lead does not mark for this worker's department at this site. Nothing was decided.", false)
        code == "employee_inactive" -> Said("This worker is no longer active. Nothing was decided.", false, reread = true)
        else -> Approvals.said(Verdict.APPROVE, result, code)
    }
}
