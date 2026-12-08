package com.example.erp.app

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** b55: a screen's read always ends within [OfflineReads.limitMs], also when the server never answers. */
class OfflineReadsTest {
    private val never = CountDownLatch(1)

    @Before
    fun short() {
        OfflineReads.limitMs = 300
    }

    @After
    fun back() {
        never.countDown()
        OfflineReads.limitMs = OfflineReads.LIMIT_MS
    }

    /** A call that would wait for ever unless its read is past its time (then it answers at once, as [KeptCopies.around]). */
    private fun call(): String = if (OfflineReads.current()?.late == true) "late" else "slow".also { never.await(30, TimeUnit.SECONDS) }

    @Test
    fun aReadThatNeverAnswersEndsAsLateAndKeepsNothing() = runBlocking {
        var kept = false
        val started = System.nanoTime()
        val got = OfflineReads.read({ _: String -> true }) { OfflineReads.current()!!.stage { kept = true }; call() }
        assertEquals("late", got.value)
        assertTrue((System.nanoTime() - started) / 1_000_000 < 5_000)
        assertFalse(kept)
    }

    @Test
    fun aReadInTimeIsItsOwnAnswerAndKept() = runBlocking {
        var kept = false
        val got = OfflineReads.read({ _: String -> true }) { OfflineReads.current()!!.stage { kept = true }; "now" }
        assertEquals("now", got.value)
        assertTrue(kept)
    }

    @Test
    fun withinGivesTheLateAnswerWhenTheReadNeverEnds() = runBlocking {
        assertEquals("late", OfflineReads.within({ "late" }) { call() })
        assertEquals(null, OfflineReads.within({ "late" }) { null })
    }
}
