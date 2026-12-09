package com.example.erp.core

/*
 * The total time limit of one call (b59, report "Phone side" P0): from the name lookup through writing the request
 * to the last byte of the answer. The per-read limit alone never ends a server that trickles bytes. When the limit
 * passes, the app's connection ends the call and it answers as "no answer" (`Reply.NoConnection`, `sent` when the
 * request had begun to go out), so every retry, `request_status` and outbox rule applies unchanged. The limit only
 * ends a call: certificates, redirects and `Reply.Unsafe` are as before.
 *
 * Path table (one test per row in CallLimitsTest, named by its number):
 *
 * | #  | Way in                                                         | Expected                                       |
 * |----|----------------------------------------------------------------|------------------------------------------------|
 * | L1 | a read (GET), a revoke or a step of the app's own sign-in (no  | [READ_MS] in all                               |
 * |    | method name)                                                   |                                                |
 * | L2 | a save (a POST of the app's own calls), with a photo or not    | [SAVE_MS] in all                               |
 * | L3 | the face download's pages (up to 32 MB), read or save          | none in all: each read keeps its own 30 s, as  |
 * |    |                                                                | the face files do (Range resume)               |
 * | L4 | the token endpoint (a code for tokens, a renewal)              | [SAVE_MS] in all: a renewal whose answer is    |
 * |    |                                                                | lost may cost the sign-in (review SF1)         |
 * | L5 | a mail request ([MAIL], b61): the session, a refresh, a mail   | [MAIL_MS] in all (a mail's text with "Show     |
 * |    | opened                                                         | all" may be up to 2 MiB)                       |
 */
object CallLimits {
    /**
     * Small answers. India's slow tail (about 2.3 s a round trip at the 99th percentile) fits several times over, and a
     * hung read frees the screen, the outbox and the token renewal soon.
     */
    const val READ_MS = 20_000L

    /** A save may carry a selfie of about 0.5 MB (base64 inside JSON) on a slow mobile link. */
    const val SAVE_MS = 60_000L

    /** Mail (b61): one JMAP request, up to 2 MiB of answer, as the screens' 40 s. */
    const val MAIL_MS = 40_000L

    /** The name a mail request is limited by; never a server method name. */
    const val MAIL = "jmap"

    /** [save]: a POST of the app's own calls (not a sign-in form). Null: no total limit. */
    fun totalMs(method: String, save: Boolean): Long? = when {
        method == FacePhone.DOWNLOAD -> null
        method == MAIL -> MAIL_MS
        save || method == SignIn.TOKEN -> SAVE_MS
        else -> READ_MS
    }
}
