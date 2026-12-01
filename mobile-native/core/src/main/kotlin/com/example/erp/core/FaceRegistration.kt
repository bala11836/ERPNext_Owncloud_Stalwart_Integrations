package com.example.erp.core

/*
 * Registering a worker's face through the server (P155; #218 / p155/roles-and-switch API.md): `face_agreement` gives
 * the agreement's version, `face_enrol` registers with the worker's ticked consent and a request ID (a resend is the
 * same registration), `face_people` gives each worker's state, and the site's project manager confirms on the server
 * (`face_registrations_pending`, `face_registration_decide`; their screen comes with the Inbox, a later piece). Plain
 * rules, free of Android.
 *
 * Path table (one test per row in FaceRegistrationTest, named by its number).
 *
 * | #   | Way in                                                        | Result                                                |
 * |-----|---------------------------------------------------------------|-------------------------------------------------------|
 * | R1  | a registration with the ticked consent and the agreement      | `face_enrol` with `employee`, the photo, the consent, |
 * |     | version, the live step and a request ID                       | the live step and the request ID                      |
 * | R2  | the server took it (`awaiting_confirmation`)                  | "Sent. Waiting for the project manager."              |
 * | R3  | the server refused it                                         | its sentence (by its code where the app knows it)     |
 * | R4  | no connection                                                 | "Registration needs the server. Try again with        |
 * |     |                                                               | signal." The same request ID goes again               |
 * | R5  | `face_people`                                                 | each worker's face: `registered`, `waiting`, `none`   |
 * | R6  | the person signed in has no employee record                   | nobody is registered from this phone                  |
 * | R7  | the person's own face                                         | never: "You cannot register your own face. HR         |
 * |     |                                                               | registers it."                                        |
 * | R8  | a worker whose face was deleted, by anyone but HR or the admin| never: only HR or the admin register them again       |
 * | R9  | `face_registrations_pending`, `face_registration_decide`      | the PM's calls, read and built here for the Inbox     |
 */

/** The server's answer to `face_enrol`. */
sealed interface Enrolled {
    data class Waiting(val kind: String?) : Enrolled
    data class Refused(val code: String?, val sentence: String) : Enrolled
    data object NoConnection : Enrolled
}

/** One waiting registration for the project manager (`face_registrations_pending`). */
data class WaitingRegistration(val employee: String, val employeeName: String?, val site: String?, val registeredBy: String?, val version: String?, val mayDecide: Boolean)

object FaceRegistration {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val ENROL = API + "face_enrol"
    const val PEOPLE = API + "face_people"
    const val AGREEMENT = API + "face_agreement"
    const val PENDING = API + "face_registrations_pending"
    const val DECIDE = API + "face_registration_decide"

    const val NEEDS_SERVER = "Registration needs the server. Try again with signal."
    const val SENT = "Sent. Waiting for the project manager."
    const val NO_RECORD = "Nobody can be registered from this phone: your sign-in has no employee record. Ask HR."
    const val OWN_FACE = "You cannot register your own face. HR registers it."
    const val AFTER_DELETION = "This worker's face was deleted. Only HR or the admin can register it again."

    private fun quote(text: String) = Attendance.json(mapOf("x" to text)).removePrefix("{\"x\":").removeSuffix("}")

    /** R1. [liveActions]: the live step's moves (`blink`, `turn_left`, `turn_right`); [passed] whether it was passed. */
    fun enrolArgs(employee: String, photo: String, agreementVersion: String, requestId: String, liveActions: List<String>, passed: Boolean, language: String = "English"): Map<String, String?> = mapOf(
        "employee" to employee,
        "photos" to "[" + quote(photo) + "]",
        "consent" to "{\"accepted\":true,\"identity_checked\":true,\"agreement_version\":${quote(agreementVersion)},\"language\":${quote(language)}}",
        "live_step" to liveActions.take(3).takeIf { it.isNotEmpty() }?.let { a -> "{\"challenge\":[" + a.joinToString(",") { quote(it) } + "],\"passed\":$passed}" },
        "request_id" to requestId,
    ).filterValues { it != null }

    /** R2-R4. */
    fun enrolled(reply: Reply): Enrolled = when {
        reply !is Reply.Answer -> Enrolled.NoConnection
        reply.status in 200..299 -> Enrolled.Waiting(reply.fields["kind"])
        else -> Enrolled.Refused(reply.fields["code"], refusal(reply.fields["code"], reply.message))
    }

    /** The sentence of a refused registration: the app's own where it knows the code, else the server's. */
    fun refusal(code: String?, server: String?): String = when (code) {
        "not_allowed" -> "You may not register this face. Ask HR."
        "hr_identity_check_needed" -> AFTER_DELETION
        "agreement_not_accepted" -> "Tick the worker's acceptance of the face agreement first."
        "identity_not_checked" -> "Check the worker's identity document first."
        "worker_has_no_site" -> "This worker has no site yet. Ask your admin to assign one."
        else -> server ?: "The server did not take this registration."
    }

    /** `face_agreement`: its version, or null when there is none to show. */
    fun agreementVersion(reply: Reply): String? = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.get("version")?.trim()?.takeIf { it.isNotEmpty() }

    /** R5: `face_people`'s `workers[]` (as plain values) to each worker's face; null when the answer is not readable. */
    fun people(workers: Any?): Map<String, WorkerFace>? {
        val list = workers as? List<*> ?: return null
        return list.mapNotNull { it as? Map<*, *> }.mapNotNull { w -> (w["employee"] as? String)?.let { it to FacePicks.workerFace(w["face_state"] as? String) } }.toMap()
    }

    /** R6-R8: why [employee] cannot be registered by [me] now, or null. [deletedBefore]: their face was deleted. */
    fun blocked(me: String?, employee: String, deletedBefore: Boolean, hrOrAdmin: Boolean): String? = when {
        me.isNullOrBlank() -> NO_RECORD
        me.trim().equals(employee.trim(), ignoreCase = true) -> OWN_FACE
        deletedBefore && !hrOrAdmin -> AFTER_DELETION
        else -> null
    }

    /** R9: `face_registrations_pending`'s `registrations[]` (plain values). */
    fun pending(registrations: Any?): List<WaitingRegistration>? = (registrations as? List<*>)?.mapNotNull { it as? Map<*, *> }?.mapNotNull { r ->
        val employee = r["employee"] as? String ?: return@mapNotNull null
        WaitingRegistration(employee, r["employee_name"] as? String, r["site"] as? String, r["registered_by"] as? String, r["version"]?.toString(), r["may_decide"] == true)
    }

    /** R9: `face_registration_decide`: Confirm, or Reject with a reason (needed, at most 500 characters). */
    fun decideArgs(employee: String, confirm: Boolean, reason: String?, version: String?, requestId: String): Map<String, String?> = mapOf(
        "employee" to employee, "decision" to if (confirm) "Confirm" else "Reject",
        "reason" to reason?.trim()?.take(500)?.takeIf { !confirm && it.isNotEmpty() }, "version" to version, "request_id" to requestId,
    ).filterValues { it != null }
}
