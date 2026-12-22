package com.example.erp.app

import android.Manifest
import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import com.example.erp.core.OtherApprovals
import com.example.erp.core.SignedDecision
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** b137 (core SignedDecision SD19): the waiting-to-send reminder: a count only, again at a network and before the window ends. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DecisionReminderTest {
    private val app: Application = RuntimeEnvironment.getApplication()
    private val id = "req-0000000000000001"
    private val args = mapOf("doctype" to "Payment Entry", "name" to "ACC-PAY-0042", "action" to "Approve", "request_id" to id)
    private val jobs get() = app.getSystemService(JobScheduler::class.java)

    private fun entry(): Notification? =
        shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.firstOrNull { it.id == DecisionReminder.ENTRY_ID }?.notification

    private fun box() = OutboxStore.of(app).also { it.user = { "a@example.com" } }

    @Before
    fun setUp() {
        OutboxStoreTest.newStore()
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString("wrapped", "x").commit()
        Session.open(ByteArray(32) { 7 })
        box().forget()
        DecisionReminder.online = { false }
    }

    @After
    fun tearDown() {
        box().forget()
        DecisionReminder.cancel(app)
        Session.lock()
        DecisionReminder.online = { true }
        DecisionReminder.started.set(0)
        DecisionReminder.now = System::currentTimeMillis
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
    }

    @Test
    fun aKeptDecisionLeavesOnePlainEntryWithNoDetails() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        val shown = entry()!!
        val title = shown.extras.getString(Notification.EXTRA_TITLE)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title)
        // Rule 6: no document, name or amount anywhere in the entry.
        val all = listOfNotNull(title, shown.extras.getCharSequence(Notification.EXTRA_TEXT), shown.extras.getCharSequence(Notification.EXTRA_BIG_TEXT), shown.extras.getCharSequence(Notification.EXTRA_SUB_TEXT), shown.tickerText).joinToString(" ")
        for (secret in listOf("ACC-PAY-0042", "Payment", "Approve", id)) assertFalse(secret, all.contains(secret))
        assertNull("no second line", shown.extras.getCharSequence(Notification.EXTRA_TEXT))
        assertEquals(Notification.VISIBILITY_PUBLIC, shown.visibility)
        assertEquals(DecisionReminder.CHANNEL, shown.channelId)
        assertNotNull("a tap opens the app", shown.contentIntent)
        // Again when a network returns, and 2 hours before the window ends.
        assertNotNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    @Test
    fun nothingWaitingLeavesNoEntry() {
        DecisionReminder.left(app)
        assertNull(entry())
        assertNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        // A check-in waiting is sent by the background job: no reminder for it.
        assertFalse(box().keepDecision(com.example.erp.core.Attendance.CHECK_IN, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertNull(entry())
    }

    @Test
    fun theJobsBringItBackOnlyWhileTheAppIsClosedAndAWipeTakesIt() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        DecisionReminder.back(app)
        assertNull("back in front: the entry goes", entry())
        DecisionReminder.remind(app)
        assertNull("the app is in front: it sends itself", entry())
        DecisionReminder.left(app)
        Session.lock()
        DecisionReminder.remind(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        // Locked as it leaves: the count kept at the last open leave stands.
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertNotNull(entry())
        // Past the last window: nothing is said any more.
        DecisionReminder.now = { System.currentTimeMillis() + SignedDecision.RESEND_MS + 60_000 }
        DecisionReminder.remind(app)
        assertNull(entry())
        DecisionReminder.now = System::currentTimeMillis
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.left(app)
        assertNotNull(entry())
        SendSafe.wipe(app)
        assertNull("every wipe takes it", entry())
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    /**
     * Opus P319: a job that runs soon after leaving, while the session is still open (inside the lock-away minutes),
     * still brings the sounding entry: it is never planned again, so holding it back would lose it.
     */
    @Test
    fun aJobSoonAfterLeavingStillSoundsWhileTheSessionIsOpen() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertTrue("still open", Session.isOpen)
        DecisionReminder.remind(app)
        val late = entry()!!
        assertEquals("1 decision is waiting to send. Open the app to send it.", late.extras.getString(Notification.EXTRA_TITLE))
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
    }

    /** Owner's review of P319: a decision whose own window ended is left out of the count, not only after the last one. */
    @Test
    fun aDecisionWhoseWindowEndedIsNotCounted() {
        val method = OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("purchases" to 4, "other" to 24), "methods" to mapOf(method to "by_document"),
            "documents" to mapOf("Purchase Order" to "purchases", "Leave Application" to "other"), "by_document" to "by_document",
        ))
        try {
            val second = "req-0000000000000002"
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Purchase Order", "name" to "PO-1", "action" to "Approve", "request_id" to id), id, "eyJ1Ijoi.MEUCIQ"))
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Leave Application", "name" to "LA-1", "action" to "Approve", "request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
            DecisionReminder.left(app)
            assertEquals("2 decisions are waiting to send. Open the app to send them.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
            Session.lock()
            // Five hours on: the purchase's 4 hours have ended, the leave's 24 have not.
            DecisionReminder.now = { System.currentTimeMillis() + 5 * 3_600_000L }
            DecisionReminder.remind(app)
            assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
    }

    /** Opus P319: a job that runs while the app is in front but locked is not lost: its sounding entry comes. */
    @Test
    fun aJobWhileInFrontButLockedStillReminds() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        DecisionReminder.back(app)
        Session.lock()
        DecisionReminder.remind(app)
        val late = entry()!!
        assertEquals("1 decision is waiting to send. Open the app to send it.", late.extras.getString(Notification.EXTRA_TITLE))
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
        // The person leaves without unlocking: the reminder stays.
        DecisionReminder.left(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
    }

    /** Opus P319: an old copy of the app that stops late never takes "in front" from the new one. */
    @Test
    fun anOldCopyStoppingLateKeepsTheNewOneInFront() {
        DecisionReminder.back(app) // the old copy
        DecisionReminder.back(app) // the new copy starts before the old one stops
        DecisionReminder.left(app) // the old copy stops late
        assertTrue(DecisionReminder.inFront)
        DecisionReminder.left(app)
        assertFalse(DecisionReminder.inFront)
        DecisionReminder.left(app)
        assertFalse("never below zero", DecisionReminder.inFront)
        DecisionReminder.back(app)
        assertTrue(DecisionReminder.inFront)
    }

    /** Opus b137: it sounds once at most; leaving the app posts it silently, only the jobs' entry may sound. */
    @Test
    fun itAlertsOnlyOnceAndLeavingIsSilent() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        val left = entry()!!
        assertTrue("only once", left.flags and Notification.FLAG_ONLY_ALERT_ONCE != 0)
        assertEquals("silent as the person leaves", Notification.GROUP_ALERT_SUMMARY, left.groupAlertBehavior)
        Session.lock()
        // Opus b137: a job takes the silent entry first (only-alert-once would hush an update of it): with alerts
        // blocked, nothing new is posted and the silent one is gone.
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        DecisionReminder.remind(app)
        assertNull("the silent entry was taken before posting", entry())
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        DecisionReminder.left(app)
        assertEquals(Notification.GROUP_ALERT_SUMMARY, entry()!!.groupAlertBehavior)
        DecisionReminder.remind(app)
        val late = entry()!!
        assertTrue("only once", late.flags and Notification.FLAG_ONLY_ALERT_ONCE != 0)
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
    }

    /** Opus b137: everything sent while the app is open: no entry at the next leave, none from a job, no stale count. */
    @Test
    fun everythingSentLeavesNoReminderAndNoStaleCount() {
        val second = "req-0000000000000002"
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args + ("request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        DecisionReminder.back(app)
        // One is answered: the count follows (a job while locked says 1, not 2).
        box().remove(id)
        DecisionReminder.started.set(0) // the app is no longer in front (as at onStop, without its silent entry)
        Session.lock()
        DecisionReminder.remind(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.back(app)
        // The last one is answered: nothing is said any more, by a leave or by a job.
        box().remove(second)
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        DecisionReminder.started.set(0)
        Session.lock()
        DecisionReminder.remind(app)
        assertNull(entry())
        DecisionReminder.left(app)
        assertNull(entry())
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.left(app)
        assertNull(entry())
    }

    @Test
    fun withSignalNoNetworkJobIsPlanned() {
        DecisionReminder.online = { true }
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertNotNull(entry())
        assertNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }
}
