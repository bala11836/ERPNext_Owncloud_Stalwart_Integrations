package com.example.erp.core

import java.time.LocalDate

/*
 * Presence incidents (P172/P173; sir, 2 December 2026; API.md "Device and presence security"): a person away today
 * (absent or on leave) who acted in the app. HR and the admin see them (`presence_incidents`, GET) and decide each on
 * the key phone (`presence_incident_decide`, POST): Suspend (HR confirms: the key is suspended), Clear (the activity
 * was legitimate) or Lift (a suspension ends), always with a reason of 5 to 1,000 characters, the version seen and a
 * request ID. Never by the person it concerns. The server decides again; these rules only offer what it would take.
 *
 * Path table (one test per row in PresenceTest, named by its number):
 *
 * | #   | Part            | Valid row                                            | Invalid row / edge                                  |
 * |-----|-----------------|------------------------------------------------------|-----------------------------------------------------|
 * | PI1 | the list        | rows with name, user, state and version; why and day | a row without name, user, state or version, a day   |
 * |     |                 | read; an unknown state word allows nothing           | that is no date, no list: unreadable (null)         |
 * | PI2 | who may decide  | anyone the server lists it to, except the person     | the person it concerns: no decision at all          |
 * | PI3 | which decision  | Open: Suspend or Clear; Suspended: Lift              | Cleared, Lifted, unknown: none                      |
 * | PI4 | the reason      | 5 to 1,000 characters after trimming                 | 4 characters, 1,001, only spaces: not sent          |
 * | PI5 | what is sent    | name, decision, reason (trimmed), version, request_id| a decision the state does not allow: nothing        |
 * | PI6 | refusals        | each code of API.md its plain sentence               | an unknown code: the server's own words, or a fixed |
 * |     |                 |                                                      | sentence                                            |
 */

enum class IncidentState(val server: String?, val word: String, val tone: Tone) {
    OPEN("Open", "Open", Tone.CARE),
    SUSPENDED("Suspended", "Key suspended", Tone.WRONG),
    CLEARED("Cleared", "Cleared", Tone.GOOD),
    LIFTED("Lifted", "Suspension lifted", Tone.PLAIN),
    UNKNOWN(null, "Unknown", Tone.CARE);

    companion object {
        fun of(text: String?): IncidentState = entries.firstOrNull { it.server != null && it.server == text?.trim() } ?: UNKNOWN
    }
}

enum class IncidentDecision(val server: String, val button: String, val done: String) {
    SUSPEND("Suspend", "Suspend the key", "The key is suspended."),
    CLEAR("Clear", "Clear: it was legitimate", "Cleared. The rest of the day passes."),
    LIFT("Lift", "Lift the suspension", "The suspension is lifted. The key works again."),
}

data class Incident(
    val name: String,
    val user: String,
    val employee: String?,
    val site: String?,
    val day: LocalDate?,
    /** `absent` or `on_leave`, as the server says it. */
    val why: String?,
    val state: IncidentState,
    val decidedBy: String?,
    val reason: String?,
    val version: String,
)

object Presence {
    const val LIST = "erpnext_drive_integrations.custom_hr.api.presence_incidents"
    const val DECIDE = "erpnext_drive_integrations.custom_hr.api.presence_incident_decide"
    const val REASON_MIN = 5
    const val REASON_MAX = 1000

    private fun Map<String, Any?>.text(key: String): String? = when (val v = this[key]) {
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> null
    }

    /** PI1: `presence_incidents`' rows; null when it cannot be read. */
    fun incidents(value: Any?): List<Incident>? {
        val list = value as? List<*> ?: return null
        return list.map { item ->
            val row = (item as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
            val day = row.text("day")?.let { Attendance.day(it) ?: return null }
            Incident(
                name = row.text("name") ?: return null,
                user = row.text("user") ?: return null,
                employee = row.text("employee"),
                site = row.text("site"),
                day = day,
                why = row.text("why"),
                state = row.text("state")?.let(IncidentState::of) ?: return null,
                decidedBy = row.text("decided_by"),
                reason = row.text("decision_reason"),
                version = row.text("version") ?: return null,
            )
        }
    }

    /** "Absent" or "On leave"; the server's word otherwise. */
    fun whyWords(why: String?): String = when (why) {
        "absent" -> "Absent today"
        "on_leave" -> "On leave today"
        null -> "Away today"
        else -> why
    }

    /** PI2, PI3: what [me] may decide on [incident]; never the person it concerns. */
    fun decisions(incident: Incident, me: String?): List<IncidentDecision> = when {
        me == null || incident.user == me -> emptyList()
        incident.state == IncidentState.OPEN -> listOf(IncidentDecision.SUSPEND, IncidentDecision.CLEAR)
        incident.state == IncidentState.SUSPENDED -> listOf(IncidentDecision.LIFT)
        else -> emptyList()
    }

    /** PI4: why the reason cannot go, or null. */
    fun reasonProblem(reason: String): String? = reason.trim().length.let {
        when {
            it < REASON_MIN -> "Give the reason in at least $REASON_MIN characters."
            it > REASON_MAX -> "At most 1,000 characters."
            else -> null
        }
    }

    /** PI5: the fields of one decision, or null when it may not be sent. */
    fun args(incident: Incident, decision: IncidentDecision, reason: String, me: String?, requestId: String): Map<String, String?>? {
        if (decision !in decisions(incident, me) || reasonProblem(reason) != null) return null
        return mapOf("name" to incident.name, "decision" to decision.server, "reason" to reason.trim(), "version" to incident.version, "request_id" to requestId)
    }

    /** One request ID per incident, version, decision and reason: a retry is the same request. */
    fun idKey(incident: Incident, decision: IncidentDecision, reason: String): String = listOf(incident.name, incident.version, decision.server, reason.trim()).joinToString("\n")

    /** PI6: the plain sentence for a refusal's code. */
    fun refusal(code: String?): String? = when (code) {
        "decision_invalid" -> "Choose Suspend, Clear or Lift."
        "reason_needed" -> "Give the reason in 5 to 1,000 characters."
        "not_found" -> "This incident is no longer there. Refresh the list."
        "not_allowed" -> "Only HR or the admin decides this, and never the person it concerns."
        "changed" -> "This incident changed after you opened it. Refresh before deciding."
        "decided" -> "This incident is already decided. Refresh the list."
        "signin_service_error" -> "The sign-in service could not do it. Nothing was changed. Try again later."
        "phone_only" -> "Decide this on your key phone."
        "no_check_in" -> "Check in for today first, then decide."
        "away_today" -> "You are absent or on leave today, so you cannot decide this."
        "key_suspended" -> "Your own key is suspended. Ask HR or the admin."
        "apple_pay_limit" -> "Decide this on your key phone."
        else -> Requests.sentence(code)
    }
}
