package com.example.erp.core

import java.util.Locale

/*
 * Face attendance: a name picked by the supervisor, and one's own check-in (the face SOP of 30 November 2026, step 8;
 * the MD's path table of 1 December 2026, session log entry 449). Plain rules, free of Android: the app's face rules
 * (`Rules.kt`) find whom the phone recognised and the score against the picked person; this page decides what then
 * happens. The scores, the floor (0.30) and the counts come in as numbers; the pick limit, the watch percent and the
 * time limits are admin settings (`AppSettings`, B53-B56).
 *
 * "Recognised" means the app's rules said so: at or above the match line (0.45) and clear of the next person or
 * stranger by the margin. "Not sure: A or B" is not recognised. The score is the AuraFace cosine of the live capture
 * against the picked person's registered face; null when that person is not registered, or their record is mixed or
 * old. The sentence for the supervisor never names anyone: least of all the person the phone recognised instead.
 *
 * Path table (one test per row in FacePicksTest, named by its number).
 *
 * Picks (team marking)
 * | #   | Situation                                                     | Result                                  | Counts as          |
 * |-----|---------------------------------------------------------------|-----------------------------------------|--------------------|
 * | K1  | recognised as the worker the supervisor then accepts          | accepted                                | not a pick         |
 * | K2  | picked, score at or above the line                            | accepted                                | a pick and a       |
 * |     |                                                               |                                         | failed attempt     |
 * | K3  | picked, from the floor to below the line                      | accepted                                | a pick and a       |
 * |     |                                                               |                                         | failed attempt     |
 * | K4  | picked, score below the floor                                 | not accepted; to the PM                 | a pick; NOT a      |
 * |     |                                                               |                                         | failed attempt     |
 * | K5  | the phone recognised another registered worker and the        | not accepted; to the PM and HR          | a pick             |
 * |     | supervisor picks a different name                             |                                         |                    |
 * | K6  | "Not sure: A or B", the supervisor picks A                    | K2 to K4 against A                      |                    |
 * | K7  | the picked worker has reached the pick limit since            | picking blocked: marked by hand with a  | nothing            |
 * |     | registration (default 5) and the face resembles them (a face  | photo, to the PM, until re-registered   |                    |
 * |     | below the floor is K4 first)                                  |                                         |                    |
 * | K8  | the picked worker is not registered, or has a mixed or old    | no face check: marked by hand with a    | nothing            |
 * |     | record                                                        | photo, to the PM                        |                    |
 * | K9  | not live, no face, a changed face or a failed session         | no pick possible; take again            | nothing            |
 * | K10 | a re-registration is approved                                 | the worker's picks start at 0           |                    |
 * |     |                                                               | (`picksSince`)                          |                    |
 * | K11 | one supervisor's picks in 7 days pass the watch percent of    | alert to HR, the PM and the admin       |                    |
 * |     | their team (default 10 %)                                     | (`watchAlert`)                          |                    |
 * | K12 | the clock set back (the registration or a pick dated after    | picking stops until the clock is right  |                    |
 * |     | now)                                                          | (`clockSetBack`); every pick still      |                    |
 * |     |                                                               | counts, and counts as recent            |                    |
 *
 * One's own check-in (the signed-in person is the "pick"; the same bands; never a pick)
 * | #   | Situation                                                     | Result                                                       |
 * |-----|---------------------------------------------------------------|--------------------------------------------------------------|
 * | M1  | recognised as oneself                                         | sent with the photo                                          |
 * | M2  | not recognised, score against oneself at or above the floor   | sent, counted as a failed attempt                            |
 * | M3  | score below the floor                                         | not sent as oneself; to the PM                               |
 * | M4  | recognised as another registered person                       | not sent; to the PM and HR; the other name never shown       |
 * | M5  | oneself not registered on this phone                          | live check only, the photo sent; the server checks it        |
 * | M6  | not live                                                      | not sent; take again                                         |
 *
 * Time limits (admin settings; `syncState`)
 * | #   | Situation                                                     | Result                                                       |
 * |-----|---------------------------------------------------------------|--------------------------------------------------------------|
 * | T1  | synced and in contact within the limits                       | face marking as usual                                        |
 * | T2  | no sync for the stop days (default 3)                         | face marking stops                                           |
 * | T3  | no server contact for the wipe days (default 7)               | the face data on the phone is wiped                          |
 */

/** What becomes of one capture. */
enum class FaceOutcome {
    ACCEPTED, ACCEPTED_FAILED_ATTEMPT, TO_PM, TO_PM_AND_HR, BLOCKED_BY_HAND, NOT_REGISTERED_BY_HAND, TAKE_AGAIN,
}

/** One decision: the outcome, whether it counts as a pick and as a failed attempt, and the sentence on the screen. */
class FaceDecision(val outcome: FaceOutcome, val pick: Boolean, val failedAttempt: Boolean, val words: String)

/** Whether face marking may go on, by the time since the last sync and the last server contact. */
enum class FaceSync { OK, STOP_FACE_MARKING, WIPE }

object FacePicks {
    private const val DAY = 86_400_000L
    private const val WATCH_DAYS = 7L

    /** One spelling of a name for every comparison, as the app's face rules (`Rules.key`) have it. */
    private fun key(name: String) = name.trim().split(' ', '\t', '\n').filter { it.isNotEmpty() }.joinToString(" ").lowercase(Locale.ROOT)

    /**
     * One capture. [live]: the capture was live and valid. [recognised]: whom the phone recognised (match line and
     * margin), or null. [picked]: the picked label, or the signed-in person's own label when [own]. [score]: against
     * the picked person, null when they are not registered or their record is mixed or old. [picks]: that person's
     * picks since registration ([picksSince]). The match line is not needed here: it decided [recognised].
     */
    fun decide(live: Boolean, recognised: String?, picked: String, own: Boolean, score: Double?, picks: Int, limit: Int, floor: Double): FaceDecision {
        fun d(outcome: FaceOutcome, words: String, pick: Boolean = false, failed: Boolean = false) = FaceDecision(outcome, pick, failed, words)
        val pick = !own
        return when {
            !live -> d(FaceOutcome.TAKE_AGAIN, "No good live face was seen. Take it again.")
            recognised != null && key(recognised) == key(picked) ->
                d(FaceOutcome.ACCEPTED, if (own) "Recognised. Sent with the photo." else "Recognised. Accepted.")
            recognised != null -> d(FaceOutcome.TO_PM_AND_HR,
                (if (own) "Not sent" else "Not accepted") + ": the phone recognised someone else. Tell your project manager and HR.", pick)
            score == null -> d(FaceOutcome.NOT_REGISTERED_BY_HAND,
                if (own) "Your face is not registered on this phone. The photo is sent and the server checks it."
                else "This worker has no face check on this phone (not registered, or the record must be registered again). Mark them by hand with a photo; the project manager sees it.")
            // Below the floor, or a broken score (NaN): the face is not theirs, so it is no failed attempt of theirs.
            // Before the pick limit (second review, 1 Dec): a blocked name must never let a face through that the
            // floor refuses.
            !(score >= floor) -> d(FaceOutcome.TO_PM,
                if (own) "Not sent as you: the photo does not resemble your registered face. Tell your project manager."
                else "Not accepted: the photo does not resemble this worker. Tell your project manager.", pick)
            // The limit holds only a face that resembles the worker: marked by hand with this photo, for the PM to see.
            !own && picks >= limit -> d(FaceOutcome.BLOCKED_BY_HAND,
                "Picking this worker's name is blocked ($picks picks since the last registration). The photo goes with a mark by hand; the project manager must see it. It opens again after re-registration.")
            else -> d(FaceOutcome.ACCEPTED_FAILED_ATTEMPT,
                if (own) "Sent. It counts as a failed attempt." else "Accepted. The picked name counts as a failed attempt.", pick, failed = true)
        }
    }

    /** A worker's picks since their registration [registeredAt] (K10: re-registration starts them at 0), whatever the
     *  phone's clock says now: a clock set back never makes picks disappear (second review, 1 Dec; [clockSetBack]). */
    @Suppress("UNUSED_PARAMETER") // [now] is kept so a caller cannot mistake the count for one that depends on it
    fun picksSince(pickTimes: List<Long>, registeredAt: Long, now: Long): Int = pickTimes.count { it >= registeredAt }

    /** K12: the phone's clock is before a recorded time (the registration or a pick): picking stops until the date and
     *  time are set right, so setting the clock back can never undo the pick limit (second review, 1 Dec). */
    fun clockSetBack(pickTimes: List<Long>, registeredAt: Long, now: Long): Boolean = registeredAt > now || pickTimes.any { it > now }

    /** True when one supervisor's [pickTimes] in the last 7 days pass [percent] of their team (K11). Picks dated after
     *  [now] count as recent (K12). */
    fun watchAlert(pickTimes: List<Long>, teamSize: Int, now: Long, percent: Int): Boolean {
        // A pick dated after now (the clock set back) counts as recent: it can only raise the alert, never hide it.
        val recent = pickTimes.count { now - it < WATCH_DAYS * DAY }
        return recent * 100L > percent.toLong() * teamSize
    }

    /** Face marking by the time since the last sync and the last server contact (epoch milliseconds). A time after
     *  [now] counts as no time passed. */
    fun syncState(lastSync: Long, lastContact: Long, now: Long, stopDays: Int, wipeDays: Int): FaceSync = when {
        now - lastContact >= wipeDays * DAY -> FaceSync.WIPE
        now - lastSync >= stopDays * DAY -> FaceSync.STOP_FACE_MARKING
        else -> FaceSync.OK
    }
}
