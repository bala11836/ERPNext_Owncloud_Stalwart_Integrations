package com.example.erp.app

import com.example.erp.core.AppSettings
import com.example.erp.core.Door
import com.example.erp.core.Heartbeat
import com.example.erp.core.Reply
import com.example.erp.core.SignedIn
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The network rule's heartbeat against a pretend server: sent when the rule is on, on the key phone, signed in; never
 * when the rule is off or on a phone that is not the key phone; stopped by `phone_only` until the next start answer.
 */
class PhoneBeatTest {
    private val sent = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val arrived = Semaphore(0)
    private val server = Transport { method, args, _ ->
        sent += method to args
        arrived.release()
        answers.poll() ?: Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "0"))
    }
    private val ruleOn = AppSettings.DEFAULTS.with(AppSettings.SAME_NETWORK_RULE, true)!!
    private var keyPhone = true
    private var settings = ruleOn
    private val beat = PhoneBeat(server, keyPhone = { keyPhone }, signedIn = { true }, settings = { settings })

    private fun signedIn() = Door.In(SignedIn("someone@example.com", "Someone", false, emptyList(), emptyList()))

    @After
    fun stop() = beat.follow(Door.Out())

    @Test
    fun sentWhenTheRuleIsOnWithNoFields() {
        assertEquals(20, beat.beat())
        assertEquals(listOf(Heartbeat.CALL to emptyMap<String, String?>()), sent.toList())
    }

    @Test
    fun neverWhenTheRuleIsOff() {
        settings = AppSettings.DEFAULTS
        assertNull(beat.beat())
        assertEquals(0, sent.size)
    }

    @Test
    fun neverOnAPhoneThatIsNotTheKeyPhone() {
        keyPhone = false
        assertNull(beat.beat())
        assertEquals(0, sent.size)
    }

    @Test
    fun phoneOnlyStopsUntilTheNextStartAnswer() {
        answers += Reply.Answer(403, "Only your phone sends this.", mapOf("code" to "phone_only"))
        assertNull(beat.beat())
        assertNull(beat.beat())
        assertEquals(1, sent.size)
        arrived.drainPermits()
        // A new start answer lifts the stop and sends at once.
        beat.follow(signedIn())
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        assertEquals(2, sent.size)
    }

    @Test
    fun endedOtherSignInsAreCountedForTheSessionsScreen() {
        answers += Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "15", "ended" to "2"))
        assertEquals(15, beat.beat())
        assertEquals(2, beat.ended)
        beat.follow(Door.Out())
        assertEquals(0, beat.ended)
    }
}
