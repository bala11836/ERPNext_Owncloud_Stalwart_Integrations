package com.example.erp.core

import java.time.LocalDateTime

/*
 * The admin's lists on the key phone (sir's API.md "The admin's phone: block a person now and the lists", "Mobile number
 * check"; plan native-app-unplanned-pieces-2026-12-08, 4a and 5). Phones: every phone with the face part
 * (`admin_face_phones`), with "Remove the face part" (`face_phone_revoke`, reason 3 to 300) and "Lift the removal"
 * (`face_phone_lift`, reason 10 to 300, on the key phone after the day's check-in), each signed with the fingerprint
 * and sent once under one request ID. "Block this person now" (`person_block`) waits for the MD (MD-3). Receivers: the
 * number-check receiver phones (`admin_number_check_receivers`), read only, with "Send the test message" for one that
 * waits for it (`number_check_receiver_test`: the messaging app opens with the text ready; no SMS permission). Only the
 * number's last four digits are ever shown. The server decides again on every call; these rules only read its answers.
 *
 * Path table (one test per row in AdminListsTest, named by its number):
 *
 * | #    | Part                | Valid row                                                    | Invalid row / edge                                    |
 * |------|---------------------|--------------------------------------------------------------|-------------------------------------------------------|
 * | AL1  | the phones list     | rows with name and state; full_name, times, reasons, kind;   | no list, a row without name or state, a flag that is   |
 * |      |                     | face_granted and lifted as true/false                        | no true/false, a time that is no time: unreadable      |
 * | AL2  | a phone's state     | Active, Refused, Revoked, Revoked and lifted: words and tone | another word: "State not known", no button             |
 * | AL3  | phone buttons       | Active, Refused, lifted: Remove; Revoked not lifted: Lift    | unknown state: none                                    |
 * | AL4  | the reason          | Remove 3 to 300, Lift 10 to 300 characters after trimming,   | 2 / 9, 301, only spaces: not sent                      |
 * |      |                     | counted as the server counts them (an emoji is one)          |                                                       |
 * | AL5  | what is sent        | name, reason (trimmed), request_id                           | a step the state does not allow, a reason problem: no |
 * | AL6  | phone refusals      | each code its sentence (Remove: not_allowed, refused; Lift:  | an unknown code: the request-ID sentences, else null; |
 * |      |                     | not_allowed, lift_reason, refused, and the key-phone codes)  | `refused` on Lift and not_found: read the list again  |
 * | AL7  | the receivers list  | rows with name, enabled, state; count and limit              | no list, a row without name or enabled, a battery not |
 * |      |                     |                                                              | 0 to 100, a time that is no time, no limit: unreadable |
 * | AL8  | a receiver's state  | "Waiting for its test message"/testing, Confirmed/confirmed; | another word: "State not known"; switched off is said |
 * |      |                     | on or off                                                    | first, whatever the state                              |
 * | AL9  | the number          | the last four digits only: "Number ending 4321"              | fewer than four digits, none: "No number"              |
 * | AL10 | the test button     | on and waiting for its test message only                     | confirmed, off, unknown: no button                     |
 * | AL11 | the header          | "2 of 5 receiver phones are in use."; none in use: the      | a limit of 0: the count alone                          |
 * |      |                     | sentence that nobody can verify a number                     |                                                       |
 * | AL12 | the test message    | `to` (+ and 6 to 15 digits) and `text` exactly as sent       | no `to`, no `text`, a `to` with anything else: null    |
 * | AL13 | list refusals       | not_available, phone_only, not_allowed, signed out, no       | anything else: the server could not answer             |
 * |      |                     | connection: each its sentence                                |                                                       |
 * | AL14 | receiver refusals   | not_allowed, not_found, receiver_confirmed: their sentences  | an unknown code: null                                  |
 */

enum class FacePhoneState(val word: String, val tone: Tone) {
    ACTIVE("Face part on", Tone.GOOD),
    REFUSED("Refused at registration", Tone.CARE),
    REVOKED("Face part removed", Tone.WRONG),
    LIFTED("Removal lifted: it must register again", Tone.WAITING),
    UNKNOWN("State not known. Open it on a computer.", Tone.CARE),
}

/** One phone of `admin_face_phones`. [name] is what Remove and Lift take; [user] is never shown (a mail address). */
data class FacePhoneRow(
    val name: String,
    val user: String?,
    val fullName: String?,
    val serverState: String,
    val faceGranted: Boolean,
    val attestedAt: LocalDateTime?,
    val lastContact: LocalDateTime?,
    val revokedAt: LocalDateTime?,
    val revokedReason: String?,
    val revokedKind: String?,
    val lifted: Boolean,
    val liftedAt: LocalDateTime?,
    val liftReason: String?,
) {
    /** Who it belongs to: the name, never the mail address. */
    val person: String get() = fullName ?: "Name not known"

    val state: FacePhoneState
        get() = when (serverState) {
            "Active" -> FacePhoneState.ACTIVE
            "Refused" -> FacePhoneState.REFUSED
            "Revoked" -> if (lifted) FacePhoneState.LIFTED else FacePhoneState.REVOKED
            else -> FacePhoneState.UNKNOWN
        }
}

enum class PhoneStep(val button: String, val min: Int, val done: String) {
    REMOVE("Remove the face part", 3, "Removed. The phone deletes the workers' faces at its next contact."),
    LIFT("Lift the removal", 10, "Lifted. The person can register this phone again."),
}

enum class ReceiverState { TESTING, CONFIRMED, UNKNOWN }

/** One receiver of `admin_number_check_receivers`. [number] is never shown whole ([AdminLists.numberEnding]). */
data class ReceiverRow(
    val name: String,
    val fullName: String?,
    val number: String?,
    val enabled: Boolean,
    val state: ReceiverState,
    val batteryPct: Int?,
    val charging: Boolean?,
    val lastHeard: LocalDateTime?,
    val lastUsedAt: LocalDateTime?,
) {
    val person: String get() = fullName ?: "Name not known"
}

data class Receivers(val items: List<ReceiverRow>, val limit: Int)

/** The test message for one receiver: [to] and [text] exactly as the server wrote them. */
data class TestMessage(val to: String, val text: String)

object AdminLists {
    const val PHONES = "erpnext_drive_integrations.custom_hr.api.admin_face_phones"
    const val REMOVE = "erpnext_drive_integrations.custom_hr.face_api.face_phone_revoke"
    const val LIFT = "erpnext_drive_integrations.custom_hr.face_api.face_phone_lift"
    const val RECEIVERS = "erpnext_drive_integrations.phone_app.api.admin_number_check_receivers"
    const val RECEIVER_TEST = "erpnext_drive_integrations.phone_app.api.number_check_receiver_test"
    const val REASON_MAX = 300

    const val NOBODY_CAN_VERIFY = "Nobody can verify a number until one receiver is in use."
    const val REMOVE_WARNING = "It deletes the workers' faces on that phone at its next contact. The person and the phone cannot register again until you lift it."

    /** A text, trimmed; null when missing or empty. Anything not a text: [BAD]. */
    private object BAD

    private fun Map<String, Any?>.text(key: String): Any? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> BAD
    }

    private fun Map<String, Any?>.flag(key: String): Any? = when (val v = this[key]) {
        is Boolean -> v
        else -> BAD
    }

    /** A time as the server writes it, or null when missing; [BAD] when it is no time. */
    private fun Map<String, Any?>.time(key: String): Any? = when (val t = text(key)) {
        null -> null
        is String -> Attendance.time(t) ?: BAD
        else -> BAD
    }

    private fun rows(value: Any?): List<Map<String, Any?>>? = (value as? List<*>)?.map { row ->
        (row as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
    }

    /** AL1: `admin_face_phones`' items; null when they cannot be read. */
    fun phones(value: Any?): List<FacePhoneRow>? = rows(value)?.map { row ->
        val values = listOf("name", "user", "full_name", "state", "revoked_reason", "revoked_kind", "lift_reason").associateWith { row.text(it) }
        val times = listOf("attested_at", "last_contact", "revoked_at", "lifted_at").associateWith { row.time(it) }
        val flags = listOf("face_granted", "lifted").associateWith { row.flag(it) }
        if ((values.values + times.values + flags.values).any { it === BAD }) return null
        FacePhoneRow(
            name = values["name"] as? String ?: return null,
            user = values["user"] as String?,
            fullName = values["full_name"] as String?,
            serverState = values["state"] as? String ?: return null,
            faceGranted = flags["face_granted"] as Boolean,
            attestedAt = times["attested_at"] as LocalDateTime?,
            lastContact = times["last_contact"] as LocalDateTime?,
            revokedAt = times["revoked_at"] as LocalDateTime?,
            revokedReason = values["revoked_reason"] as String?,
            revokedKind = values["revoked_kind"] as String?,
            lifted = flags["lifted"] as Boolean,
            liftedAt = times["lifted_at"] as LocalDateTime?,
            liftReason = values["lift_reason"] as String?,
        )
    }

    /** AL3: what the admin may do on [phone]: Remove when it is not removed now, Lift when it is; nothing for an unknown state. */
    fun steps(phone: FacePhoneRow): List<PhoneStep> = when (phone.state) {
        FacePhoneState.ACTIVE, FacePhoneState.REFUSED, FacePhoneState.LIFTED -> listOf(PhoneStep.REMOVE)
        FacePhoneState.REVOKED -> listOf(PhoneStep.LIFT)
        FacePhoneState.UNKNOWN -> emptyList()
    }

    /** Why the phone was removed, in words; null when it is not. */
    fun kindWords(kind: String?): String? = when (kind) {
        "manual" -> "Removed by HR or the admin"
        "attestation" -> "Removed by itself: the phone failed its security check"
        null -> null
        else -> "Removed"
    }

    /** AL4: why the reason cannot go, or null. Counted as the server counts it: trimmed, one per character (an emoji is one). */
    fun reasonProblem(step: PhoneStep, reason: String): String? {
        val n = reason.trim().let { it.codePointCount(0, it.length) }
        return when {
            n < step.min -> "Give a reason of at least ${if (step.min == 3) "three" else "ten"} characters."
            n > REASON_MAX -> "At most 300 characters."
            else -> null
        }
    }

    /** What the reason field keeps of what was typed: one character over the most, so the problem is said; never half an emoji. */
    fun limit(typed: String): String =
        if (typed.codePointCount(0, typed.length) <= REASON_MAX + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, REASON_MAX + 1))

    /** AL5: the fields of one step, or null when it may not be sent. */
    fun args(phone: FacePhoneRow, step: PhoneStep, reason: String, requestId: String): Map<String, String?>? {
        if (step !in steps(phone) || reasonProblem(step, reason) != null) return null
        return mapOf("name" to phone.name, "reason" to reason.trim(), "request_id" to requestId)
    }

    /** One request ID per phone, step and reason: a retry is the same request. */
    fun idKey(phone: FacePhoneRow, step: PhoneStep, reason: String): String = listOf(phone.name, step.name, reason.trim()).joinToString("\n")

    /** AL6: the plain sentence for a refused step. */
    fun refusal(step: PhoneStep, code: String?): String? = when (code) {
        "not_allowed" -> "Only HR or the admin can do this."
        "lift_reason" -> reasonProblem(PhoneStep.LIFT, "")
        "refused" -> if (step == PhoneStep.LIFT) "This phone's face part is not removed now. Read the list again." else "The reason was not taken. Write 3 to 300 characters."
        "not_found" -> "This phone is no longer in the list. Read the list again."
        "phone_only", "apple_pay_limit" -> "Do this on your key phone."
        "no_check_in" -> "Check in for today first, then do this."
        "away_today" -> "You are absent or on leave today, so you cannot do this."
        "key_suspended" -> "Your own key is suspended. Ask HR or the admin."
        else -> Requests.sentence(code)
    }

    /** AL6: after these the phone on screen is out of date: only reading the list again helps. */
    fun stale(step: PhoneStep, code: String?): Boolean = code == "not_found" || (step == PhoneStep.LIFT && code == "refused")

    /** AL7: `admin_number_check_receivers`' answer (its fields as text, the list nested); null when it cannot be read. */
    fun receivers(items: Any?, limit: String?): Receivers? {
        val max = limit?.trim()?.toIntOrNull()?.takeIf { it >= 0 } ?: return null
        val list = rows(items)?.map { row ->
            val values = listOf("name", "full_name", "number", "state").associateWith { row.text(it) }
            val times = listOf("last_heard", "last_used_at").associateWith { row.time(it) }
            if ((values.values + times.values).any { it === BAD }) return null
            val battery = when (val b = row["battery_pct"]) {
                null -> null
                is Int, is Long -> (b as Number).toInt().takeIf { it in 0..100 } ?: return null
                else -> return null
            }
            val charging = when (val c = row["charging"]) {
                null -> null
                is Boolean -> c
                else -> return null
            }
            ReceiverRow(
                name = values["name"] as? String ?: return null,
                fullName = values["full_name"] as String?,
                number = values["number"] as String?,
                enabled = row.flag("enabled") as? Boolean ?: return null,
                state = receiverState(values["state"] as String?),
                batteryPct = battery,
                charging = charging,
                lastHeard = times["last_heard"] as LocalDateTime?,
                lastUsedAt = times["last_used_at"] as LocalDateTime?,
            )
        } ?: return null
        return Receivers(list, max)
    }

    /** AL8: the list sends the record's own words; the receiver's check-in sends `testing`/`confirmed`. Both are read. */
    fun receiverState(text: String?): ReceiverState = when (text) {
        "Waiting for its test message", "testing" -> ReceiverState.TESTING
        "Confirmed", "confirmed" -> ReceiverState.CONFIRMED
        else -> ReceiverState.UNKNOWN
    }

    /** AL8: the receiver's state in words with its tone; switched off first. */
    fun stateWords(row: ReceiverRow): Pair<Tone, String> = when {
        !row.enabled -> Tone.PLAIN to "Switched off"
        row.state == ReceiverState.TESTING -> Tone.WAITING to "Testing: send the test message"
        row.state == ReceiverState.CONFIRMED -> Tone.GOOD to "In use"
        else -> Tone.CARE to "State not known. Open it on a computer."
    }

    /** AL9: only the last four digits are shown. */
    fun numberEnding(number: String?): String {
        val digits = number.orEmpty().filter(Char::isDigit)
        return if (digits.length < 4) "No number" else "Number ending ${digits.takeLast(4)}"
    }

    /** The battery in words: "Battery 45 %, charging"; null when the phone has not said. */
    fun batteryWords(row: ReceiverRow): String? = row.batteryPct?.let { pct ->
        "Battery $pct %" + when (row.charging) {
            true -> ", charging"
            false -> ", not charging"
            null -> ""
        }
    }

    /** AL10: the test message is offered only to a receiver that is on and waits for it. */
    fun canTest(row: ReceiverRow): Boolean = row.enabled && row.state == ReceiverState.TESTING

    /** AL11: the line above the list. */
    fun header(receivers: Receivers): String {
        val inUse = receivers.items.count { it.enabled && it.state == ReceiverState.CONFIRMED }
        if (inUse == 0) return NOBODY_CAN_VERIFY
        val phones = if (inUse == 1) "receiver phone is" else "receiver phones are"
        return if (receivers.limit > 0) "$inUse of ${receivers.limit} $phones in use." else "$inUse $phones in use."
    }

    private val NUMBER = Regex("\\+?\\d{6,15}")

    /** AL12: the test message's answer; null when it cannot be used. Nothing trimmed or changed. */
    fun testMessage(fields: Map<String, String?>): TestMessage? {
        val to = fields["to"]?.takeIf { NUMBER.matches(it) } ?: return null
        val text = fields["text"]?.takeIf { it.isNotBlank() } ?: return null
        return TestMessage(to, text)
    }

    /** AL13: why a list cannot be shown, in words; null when it was answered. */
    fun listProblem(reply: Reply): String? {
        if (reply is Reply.Answer && reply.status !in 200..299) {
            when (reply.fields["code"]) {
                "not_available" -> return "Number checks are not switched on."
                "phone_only" -> return "Open this on your key phone."
                "not_allowed" -> return "Only the admin sees this list."
            }
        }
        return HrRead.why(reply)?.sentence
    }

    /** AL14: the plain sentence of a refused test message; null for a code this app does not know. */
    fun testRefusal(code: String?): String? = when (code) {
        "not_allowed" -> "Only the admin sets up receivers."
        "not_found" -> "This receiver is gone or switched off. Read the list again."
        "receiver_confirmed" -> "This receiver is already in use. Read the list again."
        "not_available" -> "Number checks are not switched on."
        else -> null
    }
}
