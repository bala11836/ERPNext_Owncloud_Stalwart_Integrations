package com.example.erp.app

import androidx.compose.ui.test.junit4.ComposeContentTestRule
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertTrue
import org.robolectric.RuntimeEnvironment

/**
 * A page's own signed send that the server answers `busy` first, as [Account] handles it: the outbox keeps the decision
 * during the wait, takes it out on the final answer, and only then the page gets that answer. The test's writer calls
 * [sending] on the send's own thread; [finish] lets it end once the page has drawn the hold.
 */
internal class BusyFirst(private val compose: ComposeContentTestRule) : AutoCloseable {
    private val drawn = CountDownLatch(1)
    private val answer = CountDownLatch(1)
    private val box: OutboxStore

    init {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        box = OutboxStore.of(RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
    }

    fun sending(method: String, args: Map<String, String?>) {
        val id = args["request_id"]!!
        assertTrue(box.keepDecision(method, args, id, "eyJ1Ijoi.MEUCIQ"))
        drawn.await(20, TimeUnit.SECONDS)
        box.remove(id)
        answer.await(20, TimeUnit.SECONDS)
    }

    /** The outbox is done with it. [seen]: the page draws that before its answer comes; else both are there at the next frame. */
    fun finish(seen: Boolean = false) {
        compose.waitUntil(WAIT_MS) { box.waiting.isNotEmpty() }
        compose.waitForIdle()
        if (!seen) answer.countDown()
        drawn.countDown()
        // As on a phone, the answer follows within a millisecond, before the next frame: nothing is drawn here until both are there.
        if (!seen) {
            val end = System.nanoTime() + TimeUnit.SECONDS.toNanos(20)
            while (box.waiting.isNotEmpty() && System.nanoTime() < end) Thread.sleep(5)
            Thread.sleep(300)
        }
        compose.waitUntil(WAIT_MS) { box.waiting.isEmpty() }
        compose.waitForIdle()
        answer.countDown()
    }

    /** Later the outbox holds another decision on the same document, and finishes it. */
    fun laterHold(method: String, args: Map<String, String?>) {
        assertTrue(box.keepDecision(method, args + ("request_id" to LATER), LATER, "eyJ1Ijoi.MEUCIQ"))
        compose.waitForIdle()
        box.remove(LATER)
        compose.waitForIdle()
    }

    override fun close() {
        drawn.countDown()
        answer.countDown()
        box.forget()
        Session.lock()
    }

    private companion object {
        const val WAIT_MS = 30_000L
        const val LATER = "req-later-0000001"
    }
}
