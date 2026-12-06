package com.example.erp.core

import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder
import java.time.Instant
import java.time.format.DateTimeParseException
import java.util.Base64

/*
 * The phone's own sign-up (P82, sir's contract of 2 Dec 2026: `custom_hr/API.md` "Phone sign-up" at 06100d2,
 * `phone_app.mobile_signup`). The person asks in the app ("Request access"), shows the check code to their project
 * manager, an admin approves, and the app's first `status` answer after that carries the invitation once. The app
 * then makes its key through the sign-in service's enrolment flow (`AuthFlow`). These are the rules, free of Android:
 * the install ID, what is sent, how every answer is read, the states and refusals in plain words, how often to ask,
 * and reading the invitation link.
 *
 * Path table (one test per row in SignupTest; the app's side, through the real connection, in SignUpTest):
 *
 * | #    | Way in                                                    | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | SU1  | the install ID                                            | 32 random bytes as 43 base64url letters; only 32-128 of         |
 * |      |                                                           | A-Z a-z 0-9 _ - is one                                          |
 * | SU2  | the form: mail, mobile (10-15 digits; + space - ( ) ok),   | each field checked as the server checks it; a problem is said   |
 * |      | first name (N20, sir 6 Dec: an English letter, a-z or A-Z,|                                                                 |
 * |      | first, then letters, spaces and . ' -, up to 60; as sent: | beside its field and nothing is sent                            |
 * |      | trimmed, each run of spaces made one),                    |                                                                 |
 * |      | optional surname, the photo                               |                                                                 |
 * | SU3  | the photo                                                 | a jpeg data URL under 3 MB, at least 100 px a side, else "take  |
 * |      |                                                           | it again"                                                       |
 * | SU4  | `request`'s fields                                        | exactly API.md's: email, mobile, first_name, surname, photo,    |
 * |      |                                                           | install_id, confirmation_version, request_id                    |
 * | SU5  | `request` answered `{signup_id, check_code, state,        | kept: the ID (48), the code (6 digits), the state, the end      |
 * |      | expires_at}` (also `repeated: true`)                      | (UTC); anything else in them: unreadable, nothing kept          |
 * | SU6  | `request` without an answer (lost or no connection)       | the same request ID and content for Try again                   |
 * | SU7  | every refusal code of `request` and `status`              | its own sentence; `request_id_mismatch` spends the ID;          |
 * |      |                                                           | `not_found` forgets the request; `rate_limited` asks slower     |
 * | SU8  | `status`'s fields                                         | signup_id and install_id                                        |
 * | SU9  | `status` answered for another sign-up ID                  | unreadable, nothing changed                                     |
 * | SU10 | each state                                                | its plain words; pending_identity shows the code                |
 * | SU11 | `approved` with `invitation_url`                          | the token taken from the link's fragment, never kept; the flow  |
 * |      |                                                           | is always the app's own (`erp-mobile-enrollment`)               |
 * | SU12 | an invitation link for another host, path, flow, with a   | refused: no token                                               |
 * |      | query, a token in the query, two tokens, a damaged token  |                                                                 |
 * | SU13 | `approved` without a link                                 | waiting: the next poll tries again ("ask the admin to approve   |
 * |      |                                                           | again" when it stays)                                           |
 * | SU14 | `approved` with a link that cannot be read                | the link is lost: "ask your admin to approve again"             |
 * | SU15 | when to ask again                                         | every 20 s while the screen is open; 60 s after no connection   |
 * |      |                                                           | or `rate_limited`; never after enrolled, refused, expired       |
 * | SU16 | the record kept on the phone                              | ID, code, state and end only (never the link); a damaged one is |
 * |      |                                                           | none                                                            |
 * | SU17 | a `status` answer lost (no connection, a gateway's 5xx)   | asked again after [Signup.POLL_SLOW_MS], well inside the 10     |
 * |      |                                                           | minutes in which the server hands a lost link to this install   |
 * |      |                                                           | once more (sir's P1, 4b916c8); after that the admin approves    |
 * |      |                                                           | again                                                           |
 */

/** `status`'s `state` (API.md), with what it means for the person. */
enum class SignupState(val wire: String, val words: String) {
    PENDING_IDENTITY("pending_identity", "Waiting for your project manager. Meet them with this phone and your ID, and show them this code."),
    IDENTITY_CONFIRMED("identity_confirmed", "Your project manager confirmed who you are. Now an admin approves."),
    APPROVED("approved", "Approved. The app makes your sign-in key now."),
    ENROLLED("enrolled", "Your key is made. Sign in with your fingerprint."),
    REFUSED("refused", "Your request was refused after the identity check. Speak to your admin before you ask again."),
    EXPIRED("expired", "This request ran out: it was not decided in time, the key was not made in time, or another request of yours was approved. Ask again."),
    ;

    /** No answer of the server changes these any more: nothing is asked again. */
    val closed: Boolean get() = this == ENROLLED || this == REFUSED || this == EXPIRED

    companion object {
        fun of(wire: String?): SignupState? = entries.firstOrNull { it.wire == wire }
    }
}

/** What the person typed, and the photo as a data URL (in memory only). */
data class SignupForm(val email: String, val mobile: String, val firstName: String, val surname: String, val photo: String?) {
    override fun toString(): String = "SignupForm(…)" // never in a log: it is a person's details
}

/** One sign-up as this phone keeps it: never the invitation link. */
data class SignupRecord(val signupId: String, val checkCode: String, val state: SignupState, val expiresAt: Instant) {
    /** SU16: one line for the phone's private file. */
    fun kept(): String = "$signupId $checkCode ${state.wire} $expiresAt"

    companion object {
        /** SU16: a damaged line is no record. */
        fun parse(text: String?): SignupRecord? {
            val parts = text?.split(' ') ?: return null
            if (parts.size != 4) return null
            val state = SignupState.of(parts[2]) ?: return null
            val end = Signup.instant(parts[3]) ?: return null
            return if (Signup.signupIdOk(parts[0]) && Signup.codeOk(parts[1])) SignupRecord(parts[0], parts[1], state, end) else null
        }
    }
}

/** The invitation's token, taken from the link's fragment. Held in memory only and never written out. */
class Invitation(val token: String) {
    override fun toString(): String = "Invitation(…)"
}

/** What a `request` or `status` answer means. */
sealed interface SignupAnswer {
    /** [linkLost]: `approved` carried a link that could not be read (SU14); it is spent. */
    data class Got(val record: SignupRecord, val invitation: Invitation?, val repeated: Boolean = false, val linkLost: Boolean = false) : SignupAnswer

    /** [newId]: the next try is a new request (SU7); [forget]: the sign-up is gone, ask again. */
    data class Refused(val sentence: String, val newId: Boolean = false, val forget: Boolean = false) : SignupAnswer

    /** SU6: nothing came back; [sent] the request had left the phone whole, so it may have been taken. */
    data class Lost(val sent: Boolean) : SignupAnswer

    /** SU5, SU9: an answer that is not one. */
    data object Unreadable : SignupAnswer
}

object Signup {
    const val REQUEST = "erpnext_drive_integrations.phone_app.mobile_signup.request"
    const val STATUS = "erpnext_drive_integrations.phone_app.mobile_signup.status"

    /** The sign-in service's enrolment flow (the contract's; the app never takes one from a link). */
    const val FLOW = "erp-mobile-enrollment"
    const val INVITE_PATH = "/erp-mobile-invite"

    /** The SOP's confirmation text (`docs/sop/onboarding-identity-and-biometrics.md`, draft 1 of 26 Nov 2026) and its version. */
    const val CONFIRMATION_VERSION = "1"
    const val CONFIRMATION = "I confirm that the only fingerprints and face enrolled on this phone are my own, that I removed any others " +
        "before this onboarding, and that I will not let anyone else add theirs. I understand that adding another fingerprint or " +
        "face makes the app delete my sign-in key, and that I then have to be onboarded again."

    /** SU15: within API.md's 15 to 60 seconds. SU17: the slow one stays far inside `link_refetch_minutes` (1 to 30, 10). */
    const val POLL_MS = 20_000L
    const val POLL_SLOW_MS = 60_000L

    /** The server's photo limits (`decode_photo`): the data URL at most 4,000,000 characters, the picture under 3 MB. */
    const val PHOTO_MAX_BYTES = 3_000_000
    const val PHOTO_MAX_TEXT = 4_000_000
    const val PHOTO_MIN_SIDE = 100
    private const val JPEG = "data:image/jpeg;base64,"

    private val encoder = Base64.getUrlEncoder().withoutPadding()

    private fun idChar(c: Char) = c in 'A'..'Z' || c in 'a'..'z' || c in '0'..'9' || c == '_' || c == '-'

    /** SU1: made once from 32 random bytes of the phone's secure source. */
    fun installId(random: ByteArray): String {
        require(random.size == 32) { "32 random bytes" }
        return encoder.encodeToString(random)
    }

    /** SU1. Plain steps, no regex (E20). */
    fun installIdOk(text: String?): Boolean = text != null && text.length in 32..128 && text.all(::idChar)

    internal fun signupIdOk(text: String?): Boolean = text != null && text.length == 48 && text.all(::idChar)

    internal fun codeOk(text: String?): Boolean = text != null && text.length == 6 && text.all { it in '0'..'9' }

    /** `2026-12-05T10:00:00Z`, the server's form; null for anything else. */
    internal fun instant(text: String?): Instant? = try {
        if (text == null || !text.endsWith("Z") || text.length > 30) null else Instant.parse(text)
    } catch (e: DateTimeParseException) {
        null
    }

    /** SU2: as `signup_rules.email`: 1-64 of A-Z a-z 0-9 . _ % + - before the "@", two or more labels after, at most 140. */
    fun emailOk(text: String): Boolean {
        val mail = text.trim()
        val at = mail.indexOf('@')
        if (mail.length > 140 || at < 1 || at != mail.lastIndexOf('@') || at > 64) return false
        if (!mail.substring(0, at).all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it in "._%+-" }) return false
        val labels = mail.substring(at + 1).split('.')
        return labels.size >= 2 && labels.all { label -> label.length in 1..63 && label.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' } }
    }

    /** SU2: as `signup_rules.mobile`: 10 to 24 of digits, spaces, ( ) and -, one + in front, and 10 to 15 digits. */
    fun mobileOk(text: String): Boolean {
        val number = text.trim()
        val rest = number.removePrefix("+")
        val digits = rest.count { it in '0'..'9' }
        return rest.length in 10..24 && rest.all { it in '0'..'9' || it in " ()-" } && digits in 10..15
    }

    /** N20 (sir's round 7, 6 Dec): the hint under every name field. */
    const val NAME_HINT = "As on your identity document, in English letters."

    private fun english(c: Char) = c in 'A'..'Z' || c in 'a'..'z'

    /** N20 (sir, 6 Dec): a name as the server keeps it, and as it is sent: trimmed, each run of spaces made one. */
    fun name(text: String): String = text.trim().replace(SPACES, " ")

    private val SPACES = Regex(" {2,}")

    /**
     * SU2, N20 (sir, 6 Dec: English letters only; lower case taken): the name as it is sent ([name]) starts with an
     * English letter, a-z or A-Z, then only those letters, spaces and . ' -, up to 60. Accents and other scripts are
     * refused (`name_invalid`). Empty: [required] says.
     */
    fun nameOk(text: String, required: Boolean): Boolean {
        val name = name(text)
        if (name.isEmpty()) return !required
        return name.length <= 60 && english(name.first()) && name.all { english(it) || it in " .'-" }
    }

    /** SU3: the in-app camera's jpeg, measured by the app ([width], [height] of the picture itself). */
    fun photoOk(photo: String?, width: Int, height: Int): Boolean {
        if (photo == null || !photo.startsWith(JPEG) || photo.length > PHOTO_MAX_TEXT) return false
        val bytes = (photo.length - JPEG.length) / 4 * 3 // base64 without line breaks: at most this many bytes
        return bytes < PHOTO_MAX_BYTES && minOf(width, height) >= PHOTO_MIN_SIDE
    }

    /** SU2, SU3: the problems of the form, one sentence per field, in the order of the screen. Empty: it may be sent. */
    fun problems(form: SignupForm, photoWidth: Int, photoHeight: Int): Map<String, String> = buildMap {
        if (!emailOk(form.email)) put("email", "Enter your work mail address, like name@example.com.")
        if (!mobileOk(form.mobile)) put("mobile", "Enter your mobile number: 10 to 15 digits.")
        if (!nameOk(form.firstName, required = true)) put("first_name", "Enter your first name as on your identity document, in English letters.")
        if (!nameOk(form.surname, required = false)) put("surname", "Enter your surname as on your identity document, in English letters, or leave it empty.")
        if (form.photo == null) put("photo", "Take a photo of your face.")
        else if (!photoOk(form.photo, photoWidth, photoHeight)) put("photo", "Take the photo of your face again.")
    }

    /** SU4: `request`'s fields, exactly as API.md names them. The request ID is also the call's tracking number. */
    fun requestArgs(form: SignupForm, installId: String, requestId: String): Map<String, String?> = linkedMapOf(
        "email" to form.email.trim(), "mobile" to form.mobile.trim(), "first_name" to name(form.firstName), "surname" to name(form.surname),
        "photo" to form.photo, "install_id" to installId, "confirmation_version" to CONFIRMATION_VERSION, "request_id" to requestId,
    )

    /** SU8. */
    fun statusArgs(record: SignupRecord, installId: String): Map<String, String?> = linkedMapOf("signup_id" to record.signupId, "install_id" to installId)

    /** SU7: every refusal code of `request` and `status` (API.md) to its sentence. */
    fun refusal(code: String?): SignupAnswer.Refused = when (code) {
        "not_available" -> SignupAnswer.Refused("Sign-up from the app is switched off on the server. Ask your admin.")
        "install_id_invalid" -> SignupAnswer.Refused("This copy of the app could not identify itself. Update the app.")
        "request_id_needed", "request_id_invalid" -> SignupAnswer.Refused(Requests.sentence(code)!!, newId = true)
        "request_id_mismatch" -> SignupAnswer.Refused(Requests.sentence(code)!!, newId = true)
        "rate_limited" -> SignupAnswer.Refused("Too many requests from this phone or network just now. Wait a while, then try again.")
        "email_invalid" -> SignupAnswer.Refused("The server could not use this mail address. Enter your work mail address.", newId = true)
        "mobile_invalid" -> SignupAnswer.Refused("The server could not use this mobile number. Enter your mobile number.", newId = true)
        "name_invalid" -> SignupAnswer.Refused("The server could not use this name. Enter it as on your identity document, in English letters (A to Z).", newId = true)
        "confirmation_needed" -> SignupAnswer.Refused("Confirm with your fingerprint that only your own fingerprints and face are on this phone.", newId = true)
        "photo_invalid" -> SignupAnswer.Refused("The server could not use this photo. Take the photo of your face again.", newId = true)
        "not_found" -> SignupAnswer.Refused("The server no longer knows this request. Ask for access again.", forget = true)
        else -> SignupAnswer.Refused("The server did not take this. Ask your admin.")
    }

    /**
     * SU5, SU7, SU9, SU11, SU13, SU14: one answer of `request` or `status`, as the connection hands it on (every field
     * text). [asked]: the sign-up ID a `status` was for (null for `request`). [erpHost]: the host the invitation link
     * must be on.
     */
    fun answer(reply: Reply, erpHost: String, asked: String? = null): SignupAnswer {
        if (reply is Reply.NoConnection) return SignupAnswer.Lost(reply.sent)
        reply as Reply.Answer
        // A gateway's failure or limit without the server's code (502, 503, 429 from the proxy): no answer, try again.
        if (reply.fields["code"] == null && (reply.status >= 500 || reply.status == 429)) return SignupAnswer.Lost(sent = true)
        if (reply.status >= 400) return refusal(reply.fields["code"])
        if (reply.status !in 200..299) return SignupAnswer.Unreadable
        val f = reply.fields
        val state = SignupState.of(f["state"]) ?: return SignupAnswer.Unreadable
        val end = instant(f["expires_at"]) ?: return SignupAnswer.Unreadable
        val id = f["signup_id"]
        if (!signupIdOk(id) || !codeOk(f["check_code"]) || (asked != null && id != asked)) return SignupAnswer.Unreadable
        // `request` always answers pending_identity (API.md): anything else is not its answer.
        if (asked == null && state != SignupState.PENDING_IDENTITY) return SignupAnswer.Unreadable
        val record = SignupRecord(id!!, f["check_code"]!!, state, end)
        val link = f["invitation_url"]
        if (link == null || state != SignupState.APPROVED) return SignupAnswer.Got(record, null, repeated = Requests.repeated(f))
        val invitation = invitation(link, erpHost)
        return SignupAnswer.Got(record, invitation, linkLost = invitation == null)
    }

    /**
     * SU11, SU12: the token of `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment`, taken
     * from the fragment only (a browser never sends it to a server). The flow named must be the app's own; the app runs
     * it at its own sign-in address, never at one from the link.
     */
    fun invitation(link: String, erpHost: String): Invitation? {
        val uri = try {
            URI(link)
        } catch (e: URISyntaxException) {
            return null
        }
        if (uri.scheme != "https" || uri.rawAuthority != erpHost || uri.rawPath != INVITE_PATH || uri.rawQuery != null || uri.rawUserInfo != null) return null
        val values = mutableMapOf<String, String>()
        for (part in uri.rawFragment.orEmpty().split('&')) {
            if (part.isEmpty()) continue
            val (name, value) = try {
                URLDecoder.decode(part.substringBefore('='), "UTF-8") to URLDecoder.decode(part.substringAfter('=', ""), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return null
            }
            if (values.put(name, value) != null) return null // a name twice: refused
        }
        val token = values["itoken"] ?: return null
        if (values["flow"] != FLOW || values.keys != setOf("itoken", "flow")) return null
        // authentik's invitation key: a UUID, here any 16 to 128 of its letters.
        if (token.length !in 16..128 || !token.all { it in 'a'..'f' || it in 'A'..'F' || it in '0'..'9' || it == '-' }) return null
        return Invitation(token)
    }

    /** SU15: when to ask `status` again; null: never (a closed state, or nothing to ask). */
    fun nextPollMs(answer: SignupAnswer): Long? = when (answer) {
        is SignupAnswer.Got -> if (answer.record.state.closed) null else POLL_MS
        is SignupAnswer.Refused -> if (answer.forget) null else POLL_SLOW_MS
        is SignupAnswer.Lost, SignupAnswer.Unreadable -> POLL_SLOW_MS
    }

    /** SU10, SU13, SU14: what the waiting screen says for a record. [linkLost], [waitedForLink]: see SU13 and SU14. */
    fun words(record: SignupRecord, linkLost: Boolean = false, waitedForLink: Boolean = false): String = when {
        record.state != SignupState.APPROVED -> record.state.words
        linkLost -> "Approved, but the key's link could not be read on this phone. Ask your admin to approve your request again."
        waitedForLink -> "Approved, but the key's link has not come. If this stays, ask your admin to approve your request again."
        else -> record.state.words
    }
}
