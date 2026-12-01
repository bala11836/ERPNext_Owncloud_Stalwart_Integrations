package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FacePicks.kt (K, M and T rows). */
class FacePicksTest {
    private val floor = 0.30
    private val limit = AppSettings.FACE_PICK_LIMIT.default
    private val day = 86_400_000L
    private val now = 100 * day

    /** A team pick of "Worker A". */
    private fun pick(score: Double?, recognised: String? = null, picks: Int = 0, live: Boolean = true) =
        FacePicks.decide(live, recognised, "Worker A", own = false, score = score, picks = picks, limit = limit, floor = floor)

    /** One's own check-in as "Worker A". */
    private fun own(score: Double?, recognised: String? = null, live: Boolean = true) =
        FacePicks.decide(live, recognised, "Worker A", own = true, score = score, picks = 99, limit = limit, floor = floor)

    private fun check(d: FaceDecision, outcome: FaceOutcome, pick: Boolean, failed: Boolean) {
        assertEquals(d.words, outcome, d.outcome)
        assertEquals("pick: ${d.words}", pick, d.pick)
        assertEquals("failed attempt: ${d.words}", failed, d.failedAttempt)
        assertFalse("names nobody: ${d.words}", "Worker" in d.words)
    }

    @Test
    fun k01RecognisedAndAccepted() {
        check(pick(0.80, recognised = "Worker A"), FaceOutcome.ACCEPTED, pick = false, failed = false)
        // One spelling: spaces and capitals do not make another person.
        check(pick(0.80, recognised = " worker  a "), FaceOutcome.ACCEPTED, pick = false, failed = false)
    }

    @Test
    fun k02PickedAboveTheLine() = check(pick(0.50), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)

    @Test
    fun k03PickedFromTheFloorToTheLine() {
        check(pick(0.30), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)
        check(pick(0.4499), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)
    }

    @Test
    fun k04PickedBelowTheFloor() {
        check(pick(0.2999), FaceOutcome.TO_PM, pick = true, failed = false)
        check(pick(-0.1), FaceOutcome.TO_PM, pick = true, failed = false)
        // A broken score is never taken as a resemblance.
        check(pick(Double.NaN), FaceOutcome.TO_PM, pick = true, failed = false)
    }

    @Test
    fun k05RecognisedAsAnotherWorker() {
        // check() also proves the sentence names nobody: the other worker's name is never shown.
        check(pick(0.90, recognised = "Worker B"), FaceOutcome.TO_PM_AND_HR, pick = true, failed = false)
        // Even at the pick limit, the other face goes to HR, not only to hand marking.
        check(pick(0.90, recognised = "Worker B", picks = limit), FaceOutcome.TO_PM_AND_HR, pick = true, failed = false)
    }

    @Test
    fun k06NotSureThenPicked() {
        // "Not sure: Worker A or Worker B" is not recognised: the score against A decides, as K2 to K4.
        check(pick(0.47, recognised = null), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)
        check(pick(0.10, recognised = null), FaceOutcome.TO_PM, pick = true, failed = false)
    }

    @Test
    fun k07PickLimitReached() {
        check(pick(0.80, picks = limit), FaceOutcome.BLOCKED_BY_HAND, pick = false, failed = false)
        check(pick(0.80, picks = limit + 3), FaceOutcome.BLOCKED_BY_HAND, pick = false, failed = false)
        check(pick(0.80, picks = limit - 1), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)
        // Second review, 1 Dec: at the limit a face below the floor is still refused, never let through by hand.
        check(pick(0.10, picks = limit), FaceOutcome.TO_PM, pick = true, failed = false)
        check(pick(Double.NaN, picks = limit), FaceOutcome.TO_PM, pick = true, failed = false)
        assertEquals(5, limit)
    }

    @Test
    fun k08NotRegisteredOrMixed() = check(pick(null), FaceOutcome.NOT_REGISTERED_BY_HAND, pick = false, failed = false)

    @Test
    fun k09NotLive() {
        check(pick(0.90, live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
        check(pick(0.90, recognised = "Worker A", live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
        check(pick(null, recognised = "Worker B", picks = limit, live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)
    }

    @Test
    fun k10ReregistrationStartsAtZero() {
        val picks = listOf(now - 9 * day, now - 8 * day, now - 7 * day, now - 6 * day, now - 5 * day)
        assertEquals(5, FacePicks.picksSince(picks, registeredAt = 0, now = now))
        assertEquals(0, FacePicks.picksSince(picks, registeredAt = now - day, now = now))
        assertEquals(2, FacePicks.picksSince(picks, registeredAt = now - 6 * day, now = now))
        check(pick(0.80, picks = FacePicks.picksSince(picks, now - day, now)), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = true, failed = true)
    }

    @Test
    fun k11SupervisorWatch() {
        val percent = AppSettings.FACE_WATCH_PERCENT.default
        assertEquals(10, percent)
        val three = listOf(now - 6 * day, now - day, now)
        // A team of 30: 3 picks are 10 %, not past it; a fourth passes it.
        assertFalse(FacePicks.watchAlert(three, 30, now, percent))
        assertTrue(FacePicks.watchAlert(three + (now - 2 * day), 30, now, percent))
        // Older than 7 days: not counted.
        assertFalse(FacePicks.watchAlert(three + (now - 7 * day), 30, now, percent))
        assertTrue(FacePicks.watchAlert(three + (now - 7 * day + 1), 30, now, percent))
        assertFalse(FacePicks.watchAlert(emptyList(), 30, now, percent))
    }

    @Test
    fun k12ClockSetBack() {
        // Second review, 1 Dec: a clock set back never makes picks disappear; it stops picking instead.
        val future = listOf(now + 1, now + day, now + 30 * day)
        assertTrue(FacePicks.watchAlert(future, 1, now, 10))
        assertEquals(3, FacePicks.picksSince(future, registeredAt = 0, now = now))
        assertTrue(FacePicks.clockSetBack(future, registeredAt = 0, now = now))
        assertTrue(FacePicks.clockSetBack(emptyList(), registeredAt = now + day, now = now))
        assertFalse(FacePicks.clockSetBack(listOf(now - day, now), registeredAt = now - 2 * day, now = now))
    }

    @Test
    fun m01RecognisedAsOneself() = check(own(0.80, recognised = "Worker A"), FaceOutcome.ACCEPTED, pick = false, failed = false)

    @Test
    fun m02NotRecognisedFromTheFloor() {
        check(own(0.30), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = false, failed = true)
        check(own(0.60), FaceOutcome.ACCEPTED_FAILED_ATTEMPT, pick = false, failed = true)
    }

    @Test
    fun m03BelowTheFloor() = check(own(0.2999), FaceOutcome.TO_PM, pick = false, failed = false)

    @Test
    fun m04RecognisedAsAnotherPerson() {
        val d = own(0.10, recognised = "Worker B")
        check(d, FaceOutcome.TO_PM_AND_HR, pick = false, failed = false)
        assertTrue(d.words, d.words.startsWith("Not sent"))
    }

    @Test
    fun m05NotRegisteredOnThisPhone() {
        // One's own check-in is never blocked by the pick limit: oneself is not a pick.
        val d = own(null)
        check(d, FaceOutcome.NOT_REGISTERED_BY_HAND, pick = false, failed = false)
        assertTrue(d.words, "server checks it" in d.words)
    }

    @Test
    fun m06NotLive() = check(own(0.90, recognised = "Worker A", live = false), FaceOutcome.TAKE_AGAIN, pick = false, failed = false)

    private fun sync(sinceSync: Long, sinceContact: Long) = FacePicks.syncState(now - sinceSync, now - sinceContact, now,
        AppSettings.FACE_STOP_DAYS.default, AppSettings.FACE_WIPE_DAYS.default)

    @Test
    fun t01WithinTheLimits() {
        assertEquals(FaceSync.OK, sync(0, 0))
        assertEquals(FaceSync.OK, sync(3 * day - 1, 7 * day - 1))
        // A sync dated in the future (the clock set back) counts as no time passed.
        assertEquals(FaceSync.OK, sync(-day, -day))
    }

    @Test
    fun t02NoSyncStopsFaceMarking() {
        assertEquals(FaceSync.STOP_FACE_MARKING, sync(3 * day, 0))
        assertEquals(FaceSync.STOP_FACE_MARKING, sync(6 * day, 7 * day - 1))
    }

    @Test
    fun t03NoContactWipes() {
        assertEquals(FaceSync.WIPE, sync(0, 7 * day))
        assertEquals(FaceSync.WIPE, sync(30 * day, 30 * day))
    }
}
