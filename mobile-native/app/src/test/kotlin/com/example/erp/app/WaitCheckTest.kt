package com.example.erp.app

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Approvals
import com.example.erp.core.Reply
import com.example.erp.core.SendToken
import com.example.erp.core.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** A1, A2: the background check of "what waits for me" with the send-only token, and its one quiet count. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class WaitCheckTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "a@example.com"
    private val calls = mutableListOf<String>()
    private var reply: () -> Reply = { listing(1, 2) }

    private fun mark(n: Int) = "%032x".format(n)

    /** `waiting`'s answer listing these marks (made-up rows, nothing real). */
    private fun listing(vararg marks: Int) = Reply.Answer(200, fields = mapOf("items" to marks.joinToString(",", "[", "]") {
        """{"mark":"${mark(it)}","reason":"decide","doctype":"Field Attendance Entry","docname":"ATT-$it","about":"attendance"}"""
    }))

    private fun shown(): Map<Int, String?> =
        shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.associate { it.id to it.notification.extras.getString(Notification.EXTRA_TITLE) }

    private fun pending() = app.getSystemService(JobScheduler::class.java).allPendingJobs

    @Before
    fun setUp() {
        shadowOf(RuntimeEnvironment.getApplication()).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        AlertCenter.prepare(app)
        SendSafe.chip = PlayedChip()
        SendJob.lockKey = { true }
        SendJob.connect = { _ -> Transport { method, _, _ -> calls += method; reply() } }
        WaitCheck.person = { me }
        WaitCheck.hidden = { false }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        Session.lock()
        AlertCenter.clear(app)
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, System.currentTimeMillis())))
    }

    @After
    fun tearDown() {
        SendSafe.wipe(app)
        AlertCenter.clear(app)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() }
    }

    @Test
    fun somethingNewWithoutAnAlert_oneQuietCountThatOpensInbox() {
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(listOf(Approvals.WAITING), calls)
        assertEquals(mapOf(AlertCenter.MISSED_ID to "2 waiting for you"), shown())
        val entry = app.getSystemService(NotificationManager::class.java).activeNotifications.single().notification
        assertEquals(AlertKind.APPROVALS_LIST.id, entry.channelId)
        assertEquals("the tap opens Inbox", com.example.erp.core.Lead.INBOX.name, shadowOf(entry.contentIntent).savedIntent.getStringExtra(AlertCenter.OPEN_PLACE))
    }

    @Test
    fun countUnchanged_noNotification() {
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(2, calls.size)
        assertEquals(emptyMap<Int, String?>(), shown())
        // One went, one came: something new again.
        reply = { listing(1, 3) }
        WaitCheck.runOnce(app)
        assertEquals(mapOf(AlertCenter.MISSED_ID to "2 waiting for you"), shown())
    }

    @Test
    fun anAlertAlreadyShowing_noSecondOne() {
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "mark" to mark(1)))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "returned", "mark" to mark(2)))
        val before = shown()
        WaitCheck.runOnce(app)
        assertEquals(before, shown())
    }

    @Test
    fun theInboxReadingCountsAsSeen_andTakesTheCountAway() {
        WaitCheck.runOnce(app)
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = setOf(mark(1), mark(2), mark(3))))
        assertEquals(emptyMap<Int, String?>(), shown())
        reply = { listing(1, 2, 3) }
        WaitCheck.runOnce(app)
        assertEquals("seen in Inbox already", emptyMap<Int, String?>(), shown())
    }

    @Test
    fun signedOut_noCall() {
        SendSafe.wipe(app) // what every sign-out does
        assertFalse(WaitCheck.runOnce(app))
        WaitCheck.person = { null }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun anotherPersonsToken_noCall() {
        WaitCheck.person = { "b@example.com" }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
    }

    @Test
    fun lockedOrHidden_noCall() {
        WaitCheck.hidden = { true } // past the offline hours
        assertFalse(WaitCheck.runOnce(app))
        WaitCheck.hidden = { false }
        SendJob.lockKey = { false } // the chip destroyed the lock's key
        assertFalse(WaitCheck.runOnce(app))
        SendJob.lockKey = { null } // the key store did not answer: later
        assertTrue(WaitCheck.runOnce(app))
        SendJob.lockKey = { true }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() } // no key: nobody
        assertFalse(WaitCheck.runOnce(app))
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        Session.open(ByteArray(32)) // the open app reads Inbox itself
        try {
            assertFalse(WaitCheck.runOnce(app))
        } finally {
            Session.lock()
        }
        assertEquals(emptyList<String>(), calls)
    }

    @Test
    fun busyOrNoAnswer_later_refusedOrDamaged_nothing() {
        reply = { Reply.NoConnection("none") }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(503) }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(429) }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(403, fields = mapOf("code" to "send_only")) }
        assertFalse(WaitCheck.runOnce(app))
        reply = { Reply.Answer(200, fields = mapOf("items" to "[{\"mark\":\"x\"}]")) }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyMap<Int, String?>(), shown())
        assertNotNull("the token stays: the send job decides about it", SendBox.token(app))
    }

    @Test
    fun plannedOnlyWhenTheServerLetsTheTokenReadIt() {
        WaitCheck.follow(app, """["self_check_in","request_status"]""")
        assertTrue(pending().isEmpty())
        WaitCheck.now(app)
        assertTrue("not planned: onDeletedMessages calls nothing either", pending().isEmpty())
        WaitCheck.follow(app, """["self_check_in","waiting"]""")
        val job = pending().single()
        assertEquals(WaitCheck.ID, job.id)
        assertTrue(job.isPeriodic && job.isPersisted)
        assertTrue("no person, token or mark in the system's job file", job.extras.isEmpty && job.transientExtras.isEmpty)
        assertTrue(job.requiredNetwork!!.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED))
        WaitCheck.follow(app, """["waiting"]""")
        assertEquals("kept, not planned again", 1, pending().size)
        WaitCheck.follow(app, null)
        assertTrue("a token answer without it: none", pending().isEmpty())
        WaitCheck.follow(app, """["waiting"]""")
        SendSafe.wipe(app)
        assertTrue("a wipe ends it", pending().isEmpty())
    }

    @Test
    fun onDeletedMessages_theCheckRuns() {
        WaitCheck.follow(app, """["waiting"]""")
        Robolectric.setupService(AlertService::class.java).onDeletedMessages()
        assertNotNull("one check once a network is there", app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.NOW_ID))
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(listOf(Approvals.WAITING), calls)
        assertEquals(mapOf(AlertCenter.MISSED_ID to "2 waiting for you"), shown())
    }

    @Test
    fun noTokenAtTheCheck_itEndsItself() {
        WaitCheck.follow(app, """["waiting"]""")
        SendBox.forgetToken(app)
        WaitCheck.follow(app, """["waiting"]""")
        SendSafe.remove(app, SendSafe.TOKEN)
        assertFalse(WaitCheck.runOnce(app))
        assertNull(app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
    }
}
