package com.example.erp.app

import android.content.Context
import com.example.erp.app.fence.FenceWatch
import com.example.erp.core.AppSettings
import com.example.erp.core.FenceTimes
import com.example.erp.core.Reply
import com.example.erp.core.SendToken
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.time.ZoneId
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** A phone that cannot write its plain files while [full], as Android's own: the copy in memory changes, the file does not, and the write says so. */
internal class FullPhone(base: Context) : android.content.ContextWrapper(base) {
    @Volatile var full = true
    val refused = java.util.concurrent.atomic.AtomicInteger()

    override fun getApplicationContext(): Context = this

    override fun getSharedPreferences(name: String?, mode: Int): android.content.SharedPreferences {
        val real = super.getSharedPreferences(name, mode)
        return object : android.content.SharedPreferences by real {
            override fun edit(): android.content.SharedPreferences.Editor {
                val edit = real.edit()
                return object : android.content.SharedPreferences.Editor by edit {
                    override fun putString(key: String?, value: String?) = apply { edit.putString(key, value) }
                    override fun remove(key: String?) = apply { edit.remove(key) }
                    override fun commit(): Boolean = edit.commit() && !full.also { if (it) refused.incrementAndGet() }
                }
            }
        }
    }
}

/** P288 on the phone (core FenceTimes F1, F3, F5, F8): the sealed plan and events, the job's pass, permission off. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class FenceWatchTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "a@example.com"
    private val zone = ZoneId.systemDefault()
    private var watched: List<FenceTimes.Site>? = null
    private var stopped = 0

    private val start: Map<String, Any?> = mapOf(
        "fence_times" to true,
        "check_in_sites" to listOf(
            mapOf("name" to "SITE-A", "label" to "Site A", "latitude" to 12.9, "longitude" to 77.6, "radius_m" to 150.0, "shifts" to listOf(mapOf("name" to "Day", "start" to "09:00", "end" to "18:00"))),
        ),
    )
    private val on = AppSettings.parse(mapOf("fence_times" to "yes")).settings

    private lateinit var chipBefore: SendSafe.Chip

    @Before
    fun setUp() {
        chipBefore = SendSafe.chip
        SendSafe.chip = PlayedChip()
        assertTrue(SendSafe.ready(app))
        FenceWatch.fences = object : FenceWatch.Fences {
            override fun available(context: Context) = true
            override fun watch(context: Context, sites: List<FenceTimes.Site>) { watched = sites }
            override fun stop(context: Context) { stopped++ }
        }
    }

    @After
    fun tearDown() {
        // The chip as it was before this test, also when the wipe throws: a played chip left behind changes later classes.
        try {
            SendSafe.wipe(app)
        } finally {
            SendSafe.chip = chipBefore
        }
    }

    private fun ms(at: String) = LocalDateTime.parse(at).atZone(zone).toInstant().toEpochMilli()

    private fun planned() {
        assertTrue(SendBox.keepToken(app, SendToken("A".repeat(43), me, 1L)))
        FenceWatch.update(app, me, FenceTimes.CONTRACTS.first(), start, on, 0)
    }

    @Test
    fun permissionOffWatchesNothing() {
        planned()
        assertEquals(me, FenceWatch.plan(app)?.user)
        // F8: the test phone has no location allowed: nothing is registered, and This phone says Off.
        assertFalse(FenceWatch.allowed(app))
        assertNull(watched)
        assertEquals(FenceTimes.State.NOT_ALLOWED, FenceWatch.shown(app)?.first)
    }

    @Test
    fun noTokenOrSwitchedOffKeepsNoPlan() {
        FenceWatch.update(app, me, FenceTimes.CONTRACTS.first(), start, on, 0)
        assertNull("no send-only token: not the key phone", FenceWatch.plan(app))
        planned()
        val before = stopped
        FenceWatch.update(app, me, FenceTimes.CONTRACTS.first(), start, AppSettings.DEFAULTS, 0)
        assertNull("switched off", FenceWatch.plan(app))
        assertEquals("the circles go", before + 1, stopped)
    }

    @Test
    fun theStartAnswerMustSayItAppliesAndAWipeStopsTheCircles() {
        assertTrue(SendBox.keepToken(app, SendToken("A".repeat(43), me, 1L)))
        FenceWatch.update(app, me, FenceTimes.CONTRACTS.first(), start + ("fence_times" to false), on, 0)
        assertNull("agreement version 6 not accepted", FenceWatch.plan(app))
        planned()
        val before = stopped
        SendSafe.wipe(app)
        assertEquals(before + 1, stopped)
        SendSafe.chip = PlayedChip()
        assertTrue(SendSafe.ready(app))
    }

    /** P323: a sign-out that is not finished: the plan may still open, but nobody is watched and no crossing is kept. */
    @Test
    fun whileASignOutIsUnfinishedNobodyIsWatched() {
        org.robolectric.Shadows.shadowOf(app as android.app.Application).grantPermissions(android.Manifest.permission.ACCESS_FINE_LOCATION, android.Manifest.permission.ACCESS_BACKGROUND_LOCATION)
        planned()
        assertEquals("watched before", 1, watched?.size)
        watched = null
        val note = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE)
        note.edit().putBoolean(Account.WIPE_STARTED, true).commit()
        try {
            val before = stopped
            FenceWatch.rewatch(app)
            assertNull(watched)
            assertFalse(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:45:00"), 10f))
            assertEquals("the circles go", before + 2, stopped)
            assertFalse(FenceWatch.waiting(app))
        } finally {
            note.edit().clear().commit()
        }
    }

    @Test
    fun aMadeUpLocationIsDropped() {
        planned()
        assertFalse(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T09:30:00"), 10f, mock = true))
        assertFalse(FenceWatch.waiting(app))
    }

    @Test
    fun onlyInsideTheShiftIsKeptAndSentOnce() {
        planned()
        assertFalse("outside the shift window", FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T06:00:00"), 10f))
        assertFalse("not a site of the plan", FenceWatch.heard(app, "SITE-B", true, ms("2026-12-16T09:00:00"), 10f))
        assertTrue(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:45:00"), 10f))
        assertTrue(FenceWatch.heard(app, "SITE-A", false, ms("2026-12-16T18:10:00"), null))
        assertTrue(FenceWatch.waiting(app))
        val sent = mutableListOf<Map<String, String?>>()
        var answer: Reply = Reply.Answer(200, fields = mapOf("name" to "FFE-1"))
        val transport = Transport { method, args, id ->
            assertEquals(FenceTimes.EVENT, method)
            assertEquals(args["request_id"], id)
            sent += args
            answer.also { answer = Reply.NoConnection("gone") }
        }
        // F5: the first is taken and goes; the second gets no answer and waits under the same ID.
        assertEquals(FenceTimes.Step.KEEP, FenceWatch.send(app, me, transport))
        val left = FenceWatch.events(app)!!
        assertEquals(1, left.size)
        assertEquals(sent[1]["request_id"], left.single().id)
        assertFalse("never a position", sent.any { it.keys.any { k -> "lat" in k || "lon" in k } })
        // The token goes: the events go with it.
        SendBox.forgetToken(app)
        assertFalse(FenceWatch.waiting(app))
        assertNull(FenceWatch.plan(app))
    }

    /** P370, the owner's C3 of 23 Dec 2026, point 2: only the time that cannot be read stays, and is said; the others go, and new ones are kept. */
    @Test
    fun p370_c3_oneTimeThatCannotBeReadNeverHoldsTheOthersBack() {
        planned()
        assertTrue(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:45:00"), 10f))
        val good = SendSafe.get(app, SendSafe.FENCE_EVENTS)!!
        val bad = """{"id":"e-bad","entered":"later"}"""
        assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, "[$bad," + good.drop(1)))
        assertEquals(listOf("Site entry and exit times", "Site entry and exit times that cannot be read"), FenceWatch.unsentWords(app))
        assertEquals("both are counted", 2, FenceWatch.unsentCount(app))
        assertTrue("a new one is kept", FenceWatch.heard(app, "SITE-A", false, ms("2026-12-16T18:10:00"), null))
        val sent = mutableListOf<String?>()
        assertEquals(FenceTimes.Step.DONE, FenceWatch.send(app, me, Transport { _, args, _ -> sent += args["request_id"]; Reply.Answer(200, fields = mapOf("name" to "FFE-1")) }))
        assertEquals("both good ones went", 2, sent.size)
        assertFalse("nothing is left to send: the job ends", FenceWatch.waiting(app))
        assertTrue(FenceWatch.unreadable(app))
        assertEquals("the bad one is still there", "[$bad]", SendSafe.get(app, SendSafe.FENCE_EVENTS))
        assertEquals(listOf("Site entry and exit times that cannot be read"), FenceWatch.unsentWords(app))
        // No list at all: one such row, and still nothing is held back.
        assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, "not a list"))
        assertTrue(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:50:00"), 10f))
        assertEquals(1, FenceWatch.events(app)!!.size)
        assertTrue(FenceWatch.unreadable(app))
    }

    private val bad = """{"id":"e-bad","entered":"later"}"""

    /** One time that can be read and one that cannot; the list as it is stored. */
    private fun oneOfEach(): String {
        planned()
        assertTrue(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:45:00"), 10f))
        val mixed = "[$bad," + SendSafe.get(app, SendSafe.FENCE_EVENTS)!!.drop(1)
        assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, mixed))
        return mixed
    }

    /** The owner's yes of 24 Dec 2026: a chip that does not answer now: nothing goes, and nothing is called removed. */
    @Test
    fun p370_p2_aChipThatDoesNotAnswerRemovesNothing() {
        val mixed = oneOfEach()
        val changes = FenceWatch.changes
        (SendSafe.chip as PlayedChip).made = false
        assertFalse(FenceWatch.dropUnreadable(app))
        (SendSafe.chip as PlayedChip).made = true
        assertEquals(mixed, SendSafe.get(app, SendSafe.FENCE_EVENTS))
        assertEquals(changes, FenceWatch.changes)
        assertTrue(FenceWatch.dropUnreadable(app))
        assertFalse(FenceWatch.unreadable(app))
        assertEquals("the readable one stays", 1, FenceWatch.events(app)!!.size)
    }

    /** A full phone: with and without readable times beside it, what cannot be read is still there and still said, without a restart. */
    @Test
    fun p370_p2_aFullPhoneRemovesNothingAndStillSaysSo() {
        val mixed = oneOfEach()
        for (kept in listOf(mixed, "[$bad]", "not a list")) {
            assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, kept))
            val phone = FullPhone(app)
            assertFalse(kept, FenceWatch.dropUnreadable(phone))
            assertEquals("as the file still holds it", kept, SendSafe.get(app, SendSafe.FENCE_EVENTS))
            assertTrue(kept, FenceWatch.unreadable(app))
            phone.full = false
            assertTrue(kept, FenceWatch.dropUnreadable(phone))
            assertFalse(kept, FenceWatch.unreadable(app))
        }
        assertFalse("nothing is left", SendSafe.has(app, SendSafe.FENCE_EVENTS))
    }

    /** A new time noted while the unreadable one is removed is never lost. */
    @Test
    fun p370_p2_aNewTimeKeptAtTheSameMomentStays() {
        val mixed = oneOfEach()
        val good = FenceWatch.events(app)!!.single()
        val chip = SendSafe.chip as PlayedChip
        repeat(200) { round ->
            assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, mixed))
            var other: Thread? = null
            // While the removal reads the list, the new time already waits to be written.
            chip.onUnwrap = {
                if (other == null) {
                    other = kotlin.concurrent.thread { FenceWatch.keep(app, good.copy(id = "e-new")) }
                    val until = System.nanoTime() + 2_000_000_000
                    while (other!!.state == Thread.State.RUNNABLE && System.nanoTime() < until) Thread.yield()
                }
            }
            assertTrue(FenceWatch.dropUnreadable(app))
            other!!.join(10_000)
            chip.onUnwrap = {}
            assertEquals("round $round", setOf(good.id, "e-new"), FenceWatch.events(app)!!.map { it.id }.toSet())
            assertFalse("round $round", FenceWatch.unreadable(app))
        }
    }

    /** P370, point 2: the sealed list itself is damaged: said, and new times are kept and sent; a chip that does not answer now is no damage. */
    @Test
    fun p370_c3_aListDamagedAsAWholeIsSaidAndNeverHoldsNewTimesBack() {
        planned()
        assertTrue(FenceWatch.heard(app, "SITE-A", true, ms("2026-12-16T08:45:00"), 10f))
        (SendSafe.chip as PlayedChip).made = false
        assertNull("the key does not answer", SendSafe.read(app, SendSafe.FENCE_EVENTS))
        assertNull("not known", FenceWatch.unsentCount(app))
        assertEquals(listOf("Site entry and exit times"), FenceWatch.unsentWords(app))
        assertEquals(FenceTimes.Step.KEEP, FenceWatch.send(app, me, Transport { _, _, _ -> error("nothing is sent") }))
        (SendSafe.chip as PlayedChip).made = true
        val prefs = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE)
        for (damaged in listOf("%%%", prefs.getString(SendSafe.TOKEN, null)!!)) {
            prefs.edit().putString(SendSafe.FENCE_EVENTS, damaged).commit()
            assertEquals("", SendSafe.read(app, SendSafe.FENCE_EVENTS))
            assertEquals(listOf("Site entry and exit times that cannot be read"), FenceWatch.unsentWords(app))
            assertTrue("a new one is kept", FenceWatch.heard(app, "SITE-A", false, ms("2026-12-16T18:10:00"), null))
            val sent = mutableListOf<String?>()
            assertEquals(FenceTimes.Step.DONE, FenceWatch.send(app, me, Transport { _, args, _ -> sent += args["request_id"]; Reply.Answer(200, fields = mapOf("name" to "FFE-1")) }))
            assertEquals(1, sent.size)
            assertNull("a whole list that cannot be read is not one time", FenceWatch.unsentCount(app))
            assertFalse(FenceWatch.waiting(app))
            assertTrue("still said", FenceWatch.unreadable(app))
        }
    }
}
