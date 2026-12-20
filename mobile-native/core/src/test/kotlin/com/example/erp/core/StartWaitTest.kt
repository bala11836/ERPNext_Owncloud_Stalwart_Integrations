package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of `StartWait`'s path table. */
class StartWaitTest {
    private val stuckRetry = Door.Stuck("s", retry = true)
    private val signedIn = Door.In(SignedIn("a@example.com", "Person A", false, emptyList(), listOf("Site A")))

    @Test
    fun sw1TheFirstFiveSecondsHaveNoLine() {
        val w = StartWait()
        assertNull(w.line(0, null, noAnswer = false))
        assertNull(w.line(4_999, true, noAnswer = false))
    }

    @Test
    fun sw2AfterFiveSecondsTheSlowLineCountsTheSeconds() {
        val w = StartWait()
        assertEquals("The company system is slow. Still trying… 5 s", w.line(5_000, true, noAnswer = false))
        assertEquals("The company system is slow. Still trying… 7 s", w.line(7_400, null, noAnswer = false))
    }

    @Test
    fun sw3ATryWithoutAnyAnswerIsSaidWhateverTheTime() {
        val w = StartWait()
        w.next(Door.Stuck("s", retry = true, noAnswer = true))
        assertEquals("No answer from the company system yet. Trying again by itself… 1 s", w.line(1_200, true, noAnswer = true))
        assertEquals("No answer from the company system yet. Trying again by itself… 23 s", w.line(23_000, null, noAnswer = true))
    }

    @Test
    fun sw3bATryTheServerAnsweredGetsTheNeutralLine() {
        val w = StartWait()
        w.next(stuckRetry) // try later, unreadable, unsafe, a server failure: the server did answer
        assertEquals("Trying again by itself… 23 s", w.line(23_000, true, noAnswer = false))
        assertEquals("Trying again by itself… 0 s", w.line(400, null, noAnswer = false))
    }

    @Test
    fun sw4NoSignalIsSaidInPlainWords() {
        val w = StartWait()
        assertEquals(StartWait.NO_SIGNAL, w.line(0, false, noAnswer = false))
        w.next(stuckRetry)
        assertEquals("over a failed try too", StartWait.NO_SIGNAL, w.line(40_000, false, noAnswer = true))
    }

    @Test
    fun sw5TheWaitsAre2_4_8_15_30ThenEvery30Seconds() {
        val w = StartWait()
        val waits = (1..7).map { w.next(stuckRetry) }
        assertEquals(listOf(2_000L, 4_000L, 8_000L, 15_000L, 30_000L, 30_000L, 30_000L), waits)
        assertEquals(7, w.failed)
    }

    @Test
    fun sw5EachWaitIsSpread0_8To1_2TimesWithAnInjectedRandom() {
        assertEquals("lowest draw: 0.8 times", 1_600L, StartWait(Spread { 0.0 }).next(stuckRetry))
        assertEquals("highest draw: just under 1.2 times (toLong rounds down)", 2_399L, StartWait(Spread { 0.9999999 }).next(stuckRetry))
        val mid = StartWait(Spread { 0.5 })
        mid.next(stuckRetry)
        assertEquals("the second wait, middle draw: 4 s as it is", 4_000L, mid.next(stuckRetry))
        assertEquals("never under Spread's 1 s floor", 1_600L, StartWait(Spread { 0.0 }).next(stuckRetry))
    }

    @Test
    fun sw6AnAnswerAtAnyTryEndsTheGateAndStartsTheCountAgain() {
        for (tries in 0..6) {
            for (answer in listOf<Door>(signedIn, Door.Out(), Door.Out("why"), Door.Update("1", "2"), Door.Stuck("s", retry = false))) {
                val w = StartWait()
                repeat(tries) { w.next(stuckRetry) }
                assertNull("$answer after $tries failed tries: no wait", w.next(answer))
                assertEquals(0, w.failed)
                assertNull("a new gate starts quiet", w.line(0, true, noAnswer = false))
                assertEquals("the next gate's first wait", 2_000L, w.next(stuckRetry))
            }
        }
    }

    @Test
    fun sw7ARunningTrySetsNoWait() {
        val w = StartWait()
        assertNull(w.next(Door.Busy))
        w.next(stuckRetry)
        assertNull(w.next(Door.Busy))
        assertEquals("the count is kept while it runs", 1, w.failed)
    }

    @Test
    fun sw8OnlyStuckWithRetryPlansATry() {
        for (door in listOf<Door>(signedIn, Door.Out(), Door.Busy, Door.Update("1", "2"), Door.Stuck("s", retry = false))) assertNull("$door", StartWait().next(door))
        assertEquals(2_000L, StartWait().next(stuckRetry))
        assertEquals(2_000L, StartWait().next(Door.Stuck("s", retry = true, noAnswer = true)))
    }
}
