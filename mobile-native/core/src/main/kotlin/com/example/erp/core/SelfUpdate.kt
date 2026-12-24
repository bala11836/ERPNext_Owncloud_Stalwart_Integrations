package com.example.erp.core

/*
 * P384 (the MD, 24 Dec 2026; the owner's yes the same day): the app updates itself from the company's own download page
 * (P143). This file is the part without a screen: when a release is offered, what each answer to the file request means,
 * and the checks before Android is asked. The sentences are not here: they wait for the owner's answer to the text table.
 * An update erases nothing; the app only ever deletes its own update folder.
 *
 * Path table: every way in and out, each with a test (`core` SelfUpdateTest for the rules, `app` AppUpdateTest for the
 * same paths against a pretend server and a pretend phone).
 *
 * | #   | Way in or out                                              | What happens                                                |
 * |-----|------------------------------------------------------------|-------------------------------------------------------------|
 * | U1  | `latest_app_version` newer than the app (SignIn S32), with | offered; [UpdateOffer.required] when the app is below       |
 * |     | a SHA-256                                                  | `minimum_app_version` (S20)                                 |
 * | U2  | the same version, an older one, none, or not a version     | nothing offered                                             |
 * | U3  | `latest_app_sha256` missing or not 64 hex digits           | nothing offered: the app never installs a file it cannot    |
 * |     |                                                            | check (the line with the page's address stays, as today)    |
 * | U4  | a server that is not https                                 | nothing offered                                             |
 * | U5  | where the file comes from                                  | the app's own server, [PATH], always; never an address from |
 * |     |                                                            | an answer; no sign-in token, tracking number or app version |
 * | U6  | the phone does not let this app install (first time)       | ALLOW, before anything is downloaded; asked again before    |
 * |     |                                                            | the file is handed over; the file stays                     |
 * | U7  | mobile data, not agreed to                                 | ASK_DATA with the bytes left; nothing more is downloaded    |
 * | U8  | not enough free space ([spaceNeeded])                      | NO_ROOM with the bytes needed; nothing more is downloaded   |
 * | U9  | larger than [MAX_BYTES]                                    | TOO_BIG; the part deleted                                   |
 * | U10 | no signal, or the file cut short                           | tried again by itself ([RETRY_MS]) from where it stopped;   |
 * |     |                                                            | then LOST, the part kept                                    |
 * | U11 | the app is closed or killed at any moment                  | the part stays; the next run goes on from it, and a whole   |
 * |     |                                                            | file is not downloaded again; old sessions are abandoned    |
 * | U12 | a redirect; 404; 429; any other refusal                    | REDIRECTED; GONE (part deleted); TOO_MANY; SERVER           |
 * | U13 | another range than asked, or more bytes than said          | DAMAGED; the part deleted                                   |
 * | U14 | the certificate of the server refused (the app's TLS rules)| UNSAFE, or CLOCK when only its dates are wrong; part kept   |
 * | U15 | the file's SHA-256 is not the one the owner entered        | NOT_THE_RELEASE; deleted                                    |
 * | U16 | Android cannot read the file as an app                     | UNREADABLE; deleted                                         |
 * | U17 | another package name                                       | OTHER_APP; deleted                                          |
 * | U18 | other signing certificates: one differs, one more, one     | OTHER_KEY; deleted                                          |
 * |     | fewer, none read                                           |                                                             |
 * | U19 | a versionCode not higher than the installed one            | NOT_NEWER; deleted                                          |
 * | U20 | work on this phone not sent yet                            | sending starts and is waited for ([SEND_WAIT_MS]); what     |
 * |     |                                                            | still waits is said (UNSENT) and the person decides         |
 * | U21 | the bytes given to Android are not the checked ones        | the session is abandoned; NOT_THE_RELEASE; deleted          |
 * | U22 | Android asks the person                                    | ASKED, with Android's own window                            |
 * | U23 | the person says no, or Play Protect stops it (Android uses | CANCELLED or BLOCKED; the checked file kept                 |
 * |     | one status for both on some versions)                      |                                                             |
 * | U24 | Android has no room, takes too long, or fails              | NO_ROOM, FAILED; the checked file kept                      |
 * | U25 | Android says the file does not fit this phone or app       | NOT_FOR_PHONE; deleted                                      |
 * | U26 | a late answer of an earlier session                        | ignored                                                     |
 * | U27 | installed (the app is replaced and restarted by Android)   | the update folder deleted, everything else untouched        |
 * | U28 | the person stops the download                              | OFFER; the part kept                                        |
 */

/** A release the app may install: its [version], and the [sha256] the owner entered. [required]: the app is too old to go on. */
data class UpdateOffer(val version: String, val sha256: String, val required: Boolean = false)

/** What Android reads from an app: its package name, versionCode and the SHA-256 (hex) of each signing certificate. */
data class ApkFacts(val packageName: String, val versionCode: Long, val signers: Set<String>)

/** Where the update stands. [keeps]: the downloaded file stays for the next try. */
enum class UpdateStep(val keeps: Boolean = true) {
    OFFER, ALLOW, ASK_DATA, DOWNLOADING, CHECKING, SENDING, UNSENT, HANDED, ASKED,
    LOST, SERVER, TOO_MANY, REDIRECTED, UNSAFE, CLOCK, NO_ROOM, CANCELLED, BLOCKED, FAILED,
    GONE(false), TOO_BIG(false), DAMAGED(false), NOT_THE_RELEASE(false), UNREADABLE(false), OTHER_APP(false), OTHER_KEY(false), NOT_NEWER(false), NOT_FOR_PHONE(false),
}

object SelfUpdate {
    /** The file on the app's own server (API.md, "The download page"): public, GET, with range requests. */
    const val PATH = "/app-download/app.apk"

    /** ponytail: test builds are about 291 MB, the release about 162 MB; raise it if a build ever grows past it. */
    const val MAX_BYTES = 500_000_000L

    /** U10: the waits before each next try while nothing arrives; any arrived byte starts them again. */
    val RETRY_MS = longArrayOf(2_000, 4_000, 8_000, 15_000, 30_000)

    /** U20: how long sending may take before the person is asked, and how often it is looked at. */
    const val SEND_WAIT_MS = 60_000L
    const val SEND_LOOK_MS = 1_000L

    private val SHA256 = Regex("[0-9a-f]{64}")
    private val RANGE = Regex("bytes (\\d{1,15})-(\\d{1,15})/(\\d{1,15})")

    /** U1 to U4: the start answer's fields as sent; null: nothing the app may install by itself. */
    fun offer(appVersion: String, latest: String?, sha256: String?, minimum: String?, server: String): UpdateOffer? {
        val version = latest?.trim()?.takeIf { it.length <= 40 } ?: return null
        val sum = sha256?.trim()?.lowercase()?.takeIf(SHA256::matches) ?: return null
        if (!server.startsWith("https://") || !SignIn.newerRelease(appVersion, version)) return null
        return UpdateOffer(version, sum, SignIn.mustUpdate(appVersion, minimum))
    }

    /** U8: what is still to come, Android's own copy while it installs, and room for the phone itself. */
    fun spaceNeeded(left: Long, total: Long): Long = left + total + FaceAddon.HEADROOM

    /**
     * The whole file's size from an answer of [status] to a request from [from] bytes on, or null when the answer does not
     * say it or is not the range asked for (U13). A 200 is the whole file from its start.
     */
    fun total(status: Int, contentRange: String?, contentLength: Long, from: Long): Long? {
        if (status == 200) return contentLength.takeIf { it > 0 }
        val (first, last, size) = RANGE.matchEntire(contentRange.orEmpty())?.destructured?.toList()?.map(String::toLong) ?: return null
        return size.takeIf { first == from && last == size - 1 }
    }

    /** U12: a refusal of the file. */
    fun refused(status: Int): UpdateStep = when (status) {
        in 300..399 -> UpdateStep.REDIRECTED
        404 -> UpdateStep.GONE
        429 -> UpdateStep.TOO_MANY
        else -> UpdateStep.SERVER
    }

    /**
     * U15 to U19: null when the file may be handed to Android. [sha256] is the file's own; [file] null: Android could not
     * read it. Every signer must be the installed app's, no more and no fewer.
     */
    fun problem(file: ApkFacts?, installed: ApkFacts, sha256: String, offer: UpdateOffer): UpdateStep? = when {
        sha256 != offer.sha256 -> UpdateStep.NOT_THE_RELEASE
        file == null -> UpdateStep.UNREADABLE
        file.packageName != installed.packageName -> UpdateStep.OTHER_APP
        file.signers.isEmpty() || file.signers != installed.signers -> UpdateStep.OTHER_KEY
        file.versionCode <= installed.versionCode -> UpdateStep.NOT_NEWER
        else -> null
    }
}
