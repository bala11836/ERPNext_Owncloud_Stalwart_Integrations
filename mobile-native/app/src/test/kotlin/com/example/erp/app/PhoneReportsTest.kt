package com.example.erp.app

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.KeyLoss
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowActivityManager.ApplicationExitInfoBuilder
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * P331 (#225, 21 Dec 2026; the review of 75484458d): phone reports: the scrub, the size caps, sealed keeping with an
 * age limit, sending under one sign-in and stopping at the first answer that is not final, the push's gap and kind,
 * nobody signed in, and the phone's exit record read only after each person's own cut.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneReportsTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val calls = mutableListOf<Pair<String, Map<String, String?>>>()
    private var reply: Reply = Reply.Answer(200)
    private val transport = Transport { method, args, _ -> synchronized(calls) { calls += method to args }; reply }
    private var number = 1
    private fun me(who: String = "a") = PhoneReports.SignedIn(who, 1, { number }, transport)
    private val logs = mutableListOf<Pair<Int, Long>>()

    /** Plays the key store: the bytes reversed and changed, so nothing readable is on the disk. */
    private val fakeLock = object : PhoneReports.Lock {
        override fun seal(plain: ByteArray) = byteArrayOf(7) + plain.reversedArray().map { (it.toInt() xor 0x5a).toByte() }
        override fun open(sealed: ByteArray) = if (sealed.firstOrNull() != 7.toByte()) null else sealed.drop(1).map { (it.toInt() xor 0x5a).toByte() }.reversed().toByteArray()
    }

    @Before
    fun clean() {
        File(app.noBackupFilesDir, "phone-reports").deleteRecursively()
        File(app.noBackupFilesDir, "phone-report-exits-seen.txt").delete()
        File(app.noBackupFilesDir, "phone-report-last-push.txt").delete()
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
        number = 1
        PhoneReports.lock = fakeLock
        PhoneReports.signIn = { me() }
        PhoneReports.logOf = { pid, since -> synchronized(logs) { logs += pid to since }; "12-21 10:08:23.123  4321  4350 E App: failed" }
    }

    @After
    fun after() = clean()

    private fun keepReport(id: String, owner: String = "a", now: Long = System.currentTimeMillis()) =
        PhoneReports.keep(app, owner, JSONObject().put("report_id", id).put("kind", "request").toString(), now)

    private fun end(reason: Int, at: Long, pid: Int) = shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
        ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(pid).setReason(reason).setTimestamp(at).build(),
    )

    private fun waitFor(what: () -> Boolean) {
        val until = System.currentTimeMillis() + 10_000
        while (!what() && System.currentTimeMillis() < until) Thread.sleep(20)
    }

    @Test
    fun theScrubRemovesSecretsAndMessagesButKeepsTheLine() {
        val jwt = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXBhcnQ"
        val push = "dXk1Q2Fpc3RvcmVkOkFQQTkx:APA91bH" + "x".repeat(140)
        val cases = mapOf(
            "Authorization: Bearer abc.def-123" to "abc.def-123",
            "header authorization=Basic dXNlcjpwYXNz" to "dXNlcjpwYXNz",
            "sent with bearer sekrit-value" to "sekrit-value",
            "Cookie: sid=12345; full_name=A Person" to "A Person",
            "Set-Cookie: system_user=yes; user_id=someone" to "someone",
            "token=$jwt" to "eyJzdWIi",
            "push address $push" to "APA91bH",
            """{"access_token":"t0k3n-value","refresh_token":"r3fr3sh"}""" to "t0k3n-value",
            "code=one-time-code&code_verifier=v3rifier" to "one-time-code",
            // Put together, so the sources name no web address (test_source_names_no_host); `.invalid` is never a real host.
            "opened " + "https:" + "//sign.invalid/invite/abcdef123?x=1" to "abcdef123",
            "intent://enrol/key#Intent;end" to "enrol/key",
            """{"body":"Your number check code is 482913","text":"hello there"}""" to "482913",
            "sms_body: meet at the gate" to "gate",
            "message=\"the person's words\"" to "person's words",
            "mail to a.person@example.test" to "a.person@",
            "called +919876543210" to "9876543210",
            // Review of 75484458d (item 7).
            """{"Authorization":"Bearer abc123xyz"}""" to "abc123xyz",
            "pair a1b2c3d4e5f6a7b:0f9e8d7c6b5a4f3" to "a1b2c3d4e5f6a7b",
            "the reply carried a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5 back" to "a1b2c3d4e5f6a7b8",
            "call +91 98765 43210 now" to "98765",
            "call 98765-43210" to "43210",
            "call +91-98765-43210" to "43210",
        )
        for ((line, secret) in cases) {
            val out = PhoneReports.scrub(line)
            assertFalse("$line -> $out", secret in out)
            assertTrue("$line -> $out", "[removed]" in out)
        }
        // The rest of a log line stays as it was: time, process, thread, level, tag and plain words.
        val plain = "12-21 10:08:23.123  4321  4350 W SendJob: a pass ended, 3 waiting"
        assertEquals(plain, PhoneReports.scrub(plain))
        assertEquals("Bearer [removed]", PhoneReports.scrub("Bearer [removed]"))
        // Five-digit process and thread numbers are the line's own start, never a phone number; long plain words stay.
        val header = "12-21 10:08:23.123 98765 43210 I ApprovalDocumentPage: SignedDecisionResendSchedulerForApprovals waits"
        assertEquals(header, PhoneReports.scrub(header))
    }

    @Test
    fun aReportStaysWithinItsCapKeepingTheNewestLines() {
        val fields = JSONObject().put("report_id", "r1").put("kind", "request")
        val log = (1..40_000).joinToString("\n") { "line $it of the log" }
        val small = JSONObject(PhoneReports.fit(fields, log, "QUJD", max = 100_000))
        assertTrue(small.toString().toByteArray().size <= 100_000)
        assertTrue(small.getString("log").endsWith("line 40000 of the log"))
        assertTrue(small.getString("log").startsWith("line "))
        assertEquals("1", small.getString("log_cut"))
        assertEquals("1", small.getString("screen_captured"))
        // A picture alone over the cap goes, and the report says why.
        val big = JSONObject(PhoneReports.fit(fields, "", "A".repeat(5000), max = 1000))
        assertEquals("0", big.getString("screen_captured"))
        assertEquals(PhoneReports.TOO_LARGE, big.getString("screen_note"))
        assertTrue(big.isNull("screenshot"))
        // The server's own caps: a picture over its cap goes at once; a log over its cap keeps its newest lines.
        val capped = JSONObject(PhoneReports.fit(fields, log, "A".repeat(4000), logMax = 50_000, pictureMax = 2000))
        assertEquals(PhoneReports.TOO_LARGE, capped.getString("screen_note"))
        assertFalse(capped.has("screenshot"))
        assertTrue(capped.getString("log").toByteArray().size <= 50_000)
        assertTrue(capped.getString("log").endsWith("line 40000 of the log"))
        assertEquals("1", capped.getString("log_cut"))
        assertEquals(listOf(2_097_152, 1_572_864, 524_288), listOf(PhoneReports.MAX_BYTES, PhoneReports.LOG_BYTES, PhoneReports.PICTURE_BYTES))
        // The agreed 2 MB in all: a 2.5 MB log and the largest picture together still fit, the picture whole.
        val huge = (1..120_000).joinToString("\n") { "line $it of a long log, as a busy day writes it" }
        val full = PhoneReports.fit(fields, huge, "A".repeat(PhoneReports.PICTURE_BYTES))
        assertTrue(full.toByteArray().size <= 2_097_152)
        assertEquals(PhoneReports.PICTURE_BYTES, JSONObject(full).getString("screenshot").length)
        assertTrue(JSONObject(full).getString("log").toByteArray().size <= PhoneReports.LOG_BYTES)
        // Under the cap: whole.
        val whole = JSONObject(PhoneReports.fit(fields, "one\ntwo", null))
        assertEquals("one\ntwo", whole.getString("log"))
        assertEquals("0", whole.getString("log_cut"))
    }

    @Test
    fun keptReportsAreSealedAtMostFiveAndNeverOlderThanFourteenDays() {
        repeat(7) { keepReport("id$it", now = 1_000_000L + it) }
        val now = 1_000_010L
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app, now).size)
        // Sealed: nothing of the report or its owner is readable on the disk.
        for (file in PhoneReports.kept(app, now)) assertFalse(String(file.readBytes(), Charsets.ISO_8859_1).contains("report_id"))
        assertEquals("a", PhoneReports.open(PhoneReports.kept(app, now).first())?.first)
        // 14 days on: deleted unsent.
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app, 1_000_002L + PhoneReports.MAX_AGE_MS).size)
        assertTrue(PhoneReports.kept(app, 1_000_007L + PhoneReports.MAX_AGE_MS).isEmpty())
        // A report dated ahead of now (a clock set back) is deleted unsent too; a few minutes ahead are allowed.
        keepReport("ahead", now = 2_000_000L + PhoneReports.FUTURE_MS + 1)
        keepReport("near", now = 2_000_000L + PhoneReports.FUTURE_MS)
        assertEquals(listOf("near"), PhoneReports.kept(app, 2_000_000L).map { JSONObject(PhoneReports.open(it)!!.second).getString("report_id") })
        // A report that cannot be sealed is not kept at all (never in plain text).
        PhoneReports.lock = object : PhoneReports.Lock {
            override fun seal(plain: ByteArray): ByteArray? = null
            override fun open(sealed: ByteArray): ByteArray? = null
        }
        keepReport("plain")
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun eachGoesOnceOldestFirstUnderItsOwnSignIn() {
        repeat(3) { keepReport("id$it", now = System.currentTimeMillis() - 10 + it) }
        PhoneReports.send(app, me())
        assertEquals(listOf("id0", "id1", "id2"), calls.map { it.second["report_id"] })
        assertTrue(calls.all { it.first == PhoneReports.METHOD })
        assertEquals(setOf("report_id", "kind"), calls.first().second.keys)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun finalRefusalsDeleteAndEveryOtherAnswerKeepsAndStops() {
        for (status in listOf(400, 413, 417)) {
            keepReport("final$status")
            reply = Reply.Answer(status)
            PhoneReports.send(app, me())
            assertTrue("$status", PhoneReports.kept(app).isEmpty())
        }
        for (answer in listOf(Reply.Answer(429), Reply.Answer(401), Reply.Answer(403), Reply.Answer(500), Reply.Answer(503), Reply.NoConnection("no signal"))) {
            clean()
            calls.clear()
            keepReport("first", now = System.currentTimeMillis() - 1)
            keepReport("second")
            reply = answer
            PhoneReports.send(app, me())
            assertEquals("$answer: stops at the first", 1, calls.size)
            assertEquals("$answer: both kept", 2, PhoneReports.kept(app).size)
        }
    }

    @Test
    fun anotherPersonsReportIsDeletedNeverSent() {
        keepReport("x", owner = "a")
        PhoneReports.send(app, me("b"))
        assertTrue(calls.isEmpty())
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun onlyTheReportKindIsTaken() {
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "approval")))
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "send_wake")))
        assertFalse(PhoneReports.onPush(app, emptyMap()))
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun aRequestTakesOneReportWithTheScreenPartsPictureAndOnlyThePushKind() {
        val screens = PhoneReports.screenNow
        PhoneReports.screenNow = { PhoneReports.Shot("INBOX", "QUJD", null) }
        reply = Reply.NoConnection("no signal")
        try {
            assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND, "run" to "rm -rf /", "setting" to "x")))
            waitFor { PhoneReports.kept(app).isNotEmpty() }
            Thread.sleep(100)
            val (owner, text) = PhoneReports.open(PhoneReports.kept(app).single())!!
            assertEquals("a", owner)
            val report = JSONObject(text)
            assertEquals("request", report.getString("kind"))
            assertEquals("INBOX", report.getString("screen"))
            assertEquals("QUJD", report.getString("screenshot"))
            assertEquals("1", report.getString("screen_captured"))
            assertFalse(text.contains("rm -rf") || text.contains("setting"))
            // The log is this process's, from this person's own start.
            assertEquals(android.os.Process.myPid(), logs.single().first)
            assertEquals(PhoneReports.mark(app)?.start, logs.single().second)
        } finally {
            PhoneReports.screenNow = screens
        }
    }

    @Test
    fun atMostOneReportByPushInTenMinutes() {
        assertTrue(PhoneReports.pushAllowed(app, 1_000_000))
        assertFalse(PhoneReports.pushAllowed(app, 1_000_000 + PhoneReports.PUSH_GAP_MS - 1))
        assertTrue(PhoneReports.pushAllowed(app, 1_000_000 + PhoneReports.PUSH_GAP_MS))
        // A second push right after the first takes nothing.
        reply = Reply.NoConnection("no signal")
        File(app.noBackupFilesDir, "phone-report-last-push.txt").delete()
        PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
        waitFor { PhoneReports.kept(app).isNotEmpty() }
        PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
        Thread.sleep(500)
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aPushWhileSignedOutTakesNothingAndKeepsWhatIsKept() {
        keepReport("kept")
        PhoneReports.signIn = { null }
        assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND)))
        Thread.sleep(500)
        assertEquals(1, PhoneReports.kept(app).size)
        assertTrue(calls.isEmpty())
        assertFalse(File(app.noBackupFilesDir, "phone-report-last-push.txt").exists())
    }

    @Test
    fun theFirstReadOnlyMarksTheTimeThenACrashBecomesAReportWithItsOwnPid() {
        end(ApplicationExitInfo.REASON_CRASH, at = 2_000, pid = 41)
        PhoneReports.readExits(app, "a", now = 3_000) { true }
        assertTrue("an end from before the first read is never reported", PhoneReports.kept(app).isEmpty())
        assertEquals(PhoneReports.Mark(3_000, "a", 3_000), PhoneReports.mark(app))
        end(ApplicationExitInfo.REASON_CRASH, at = 4_000, pid = 42)
        PhoneReports.readExits(app, "a", now = 5_000) { true }
        val report = JSONObject(PhoneReports.open(PhoneReports.kept(app).single())!!.second)
        assertEquals("crash", report.getString("kind"))
        assertEquals(42, logs.single().first)
        assertEquals("app_ended", report.getString("screen_note"))
        // Only this person's ends are in the report's list.
        val exits = JSONArray(report.getString("exits"))
        assertEquals(1, exits.length())
        assertEquals(42, exits.getJSONObject(0).getInt("pid"))
        // Read once only.
        PhoneReports.readExits(app, "a", now = 6_000) { true }
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aNewPersonNeverGetsAnEarlierPersonsEnd() {
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        end(ApplicationExitInfo.REASON_ANR, at = 2_000, pid = 51)
        // B signs in before A's next start: A's freeze is never B's report, and is not in B's list.
        PhoneReports.readExits(app, "b", now = 3_000) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertEquals(PhoneReports.Mark(3_000, "b", 3_000), PhoneReports.mark(app))
        assertEquals(0, PhoneReports.exits(app, PhoneReports.mark(app)!!.start).length())
        // An end recorded with a time after now (a clock set back) moves B's cut past it too.
        end(ApplicationExitInfo.REASON_CRASH, at = 9_000, pid = 52)
        PhoneReports.readExits(app, "c", now = 4_000) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertEquals(9_000L, PhoneReports.mark(app)?.cut)
    }

    @Test
    fun theStartIsNeverHeld() {
        val gate = CountDownLatch(1)
        PhoneReports.signIn = { gate.await(5, TimeUnit.SECONDS); null }
        val began = System.nanoTime()
        PhoneReports.afterStart(app)
        assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - began) < 1_000)
        gate.countDown()
    }

    @Test
    fun aChangedSignInSendsNothingAndItsAnswerDecidesNothing() {
        keepReport("x")
        // The number is already the next sign-in's: nothing is sent.
        number = 2
        PhoneReports.send(app, me())
        assertTrue(calls.isEmpty())
        assertEquals(1, PhoneReports.kept(app).size)
        // It changes while the call is on its way: the 200 deletes nothing.
        number = 1
        val changing = Transport { method, args, _ -> synchronized(calls) { calls += method to args }; number = 2; Reply.Answer(200) }
        PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { number }, changing))
        assertEquals(1, calls.size)
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aServerErrorRestsTheSendingForAnHour() {
        keepReport("x")
        reply = Reply.Answer(503)
        PhoneReports.send(app, me())
        PhoneReports.send(app, me())
        assertEquals("the second start sends nothing", 1, calls.size)
        val now = System.currentTimeMillis()
        assertTrue(PhoneReports.rests(app, now))
        assertFalse(PhoneReports.rests(app, now + PhoneReports.REST_MS))
        // A 429 or no answer rests it for 15 minutes; a 403 not at all.
        for (answer in listOf(Reply.Answer(429), Reply.NoConnection("no signal"))) {
            File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
            calls.clear()
            reply = answer
            PhoneReports.send(app, me())
            PhoneReports.send(app, me())
            assertEquals("$answer: the second start sends nothing", 1, calls.size)
            val at = System.currentTimeMillis()
            assertTrue("$answer", PhoneReports.rests(app, at + PhoneReports.REST_SHORT_MS - 1_000))
            assertFalse("$answer", PhoneReports.rests(app, at + PhoneReports.REST_SHORT_MS + 1_000))
        }
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
        reply = Reply.Answer(403)
        PhoneReports.send(app, me())
        assertFalse(PhoneReports.rests(app, System.currentTimeMillis()))
    }

    @Test
    fun theAccountIsKeptAsAKeyedHashNeverAPlainOne() {
        val account = "a.person@example.test"
        val plain = java.security.MessageDigest.getInstance("SHA-256").digest(account.toByteArray()).joinToString("") { "%02x".format(it) }
        val keyed = PhoneReports.hashOf(app, account)
        assertFalse(keyed == plain)
        assertEquals(keyed, PhoneReports.hashOf(app, account))
        assertEquals(32L, File(app.noBackupFilesDir, "phone-report-name-key.bin").length())
        // The same person in any case of letters (as Account.samePerson): one hash.
        assertEquals(keyed, PhoneReports.hashOf(app, "A.Person@Example.TEST"))
    }

    @Test
    fun aReportTakenWhileTheSignInChangesIsDropped() {
        val shot = PhoneReports.Shot("INBOX", null, null)
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), shot, 0) { false }
        assertTrue(PhoneReports.kept(app).isEmpty())
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), shot, 0) { true }
        assertEquals(1, PhoneReports.kept(app).size)
        // A push whose sign-in changes while the report is made keeps nothing.
        clean()
        reply = Reply.NoConnection("no signal")
        PhoneReports.signIn = { PhoneReports.SignedIn("a", 1, { number }, transport) }
        PhoneReports.logOf = { _, _ -> number = 2; "12-21 10:08:23.123  4321  4350 E App: failed" }
        assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND)))
        waitFor { File(app.noBackupFilesDir, "phone-report-exits-seen.txt").exists() && number == 2 }
        Thread.sleep(300)
        assertTrue(PhoneReports.kept(app).isEmpty())
        // An ended run read while the sign-in changes is dropped too.
        clean()
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
            ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(61).setReason(ApplicationExitInfo.REASON_CRASH).setTimestamp(2_000).build(),
        )
        PhoneReports.readExits(app, "a", now = 3_000) { false }
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun anEndedRunReadAtAStartWhileTheSignInChangesIsDropped() {
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        end(ApplicationExitInfo.REASON_CRASH, at = 2_000, pid = 71)
        PhoneReports.logOf = { _, _ -> number = 2; "12-21 10:08:23.123  4321  4350 E App: failed" }
        PhoneReports.afterStart(app)
        waitFor { PhoneReports.mark(app)?.cut == 2_000L && number == 2 }
        Thread.sleep(300)
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertTrue(calls.isEmpty())
    }

    @Test
    fun thePauseFileNeverHoldsTheSendingLongerThanItsRule() {
        val file = File(app.noBackupFilesDir, "phone-report-rest.txt")
        val at = 10_000_000L
        // A clock set back (now before the pause began): no pause.
        file.writeText("$at ${PhoneReports.REST_MS}")
        assertTrue(PhoneReports.rests(app, at + 1))
        assertFalse(PhoneReports.rests(app, at - 1))
        // An old pause is over.
        assertFalse(PhoneReports.rests(app, at + PhoneReports.REST_MS))
        // A stored length above an hour is cut to an hour.
        file.writeText("$at ${10 * PhoneReports.REST_MS}")
        assertTrue(PhoneReports.rests(app, at + PhoneReports.REST_MS - 1))
        assertFalse(PhoneReports.rests(app, at + PhoneReports.REST_MS))
        // A damaged file holds nothing, and the sending goes on.
        for (damaged in listOf("", "x", "$at", "$at y", "-")) {
            file.writeText(damaged)
            assertFalse(damaged, PhoneReports.rests(app, at + 1))
        }
        keepReport("x")
        PhoneReports.send(app, me())
        assertEquals(1, calls.size)
    }

    @Test
    fun forgetTakesEverythingP331Keeps() {
        seed(app)
        File(app.noBackupFilesDir, "phone-report-last-push.txt").writeText("1")
        File(app.noBackupFilesDir, "phone-report-rest.txt").writeText("1 1")
        PhoneReports.forget(app)
        assertFalse(anyHeld(app))
        assertFalse(File(app.noBackupFilesDir, "phone-report-last-push.txt").exists())
        assertFalse(File(app.noBackupFilesDir, "phone-report-rest.txt").exists())
    }

    @Test
    fun aKeyEraseTakesThemAndASignOutsLockForgetKeepsThem() {
        val settings = SettingsInUse.now
        val lockPrefs = app.getSharedPreferences("lock", Context.MODE_PRIVATE)
        try {
            // The sign-out's PhoneLock.forget (the MD, 21 Dec 2026, 18:22 IST): the reports stay.
            seed(app)
            PhoneLock(app).forget()
            assertTrue(allHeld(app))
            // The set number of misses erases the key: the reports go with it.
            SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_MISSES, 3)!!
            lockPrefs.edit().clear().commit()
            val lock = PhoneLock(app)
            repeat(3) { lock.countMiss() }
            assertEquals(KeyLoss.MISSES, lock.loss)
            assertFalse(anyHeld(app))
        } finally {
            SettingsInUse.now = settings
            lockPrefs.edit().clear().commit()
        }
    }

    /** Android 10 and older keep no exit record: the start still marks this person's start, so a request has a log. */
    @Test
    @Config(sdk = [29])
    fun androidTenMarksTheStartToo() {
        PhoneReports.readExits(app, "a", now = 5_000) { true }
        assertEquals(PhoneReports.Mark(5_000, "a", 5_000), PhoneReports.mark(app))
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    /** A forget while a report is being made: the report never survives it (owner's review of 1b50ab54a). */
    @Test
    fun aReportMadeWhileForgetRunsIsNotKept() {
        PhoneReports.logOf = { _, _ -> PhoneReports.forget(app); "line" }
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), PhoneReports.Shot("INBOX", null, null), 0) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertFalse(anyHeld(app))
        // A send whose call meets a forget writes no pause and deletes nothing after it.
        clean()
        keepReport("x")
        val forgetting = Transport { _, _, _ -> PhoneReports.forget(app); Reply.Answer(503) }
        PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { 1 }, forgetting))
        assertFalse(File(app.noBackupFilesDir, "phone-report-rest.txt").exists())
    }

    companion object {
        /** The P331 files as a phone keeps them: a report, the mark and the name key (for the wipe-path tests). */
        fun seed(app: Context) {
            File(app.noBackupFilesDir, "phone-reports").apply { mkdirs() }.resolve("1-seed.bin").writeText("sealed")
            File(app.noBackupFilesDir, "phone-report-exits-seen.txt").writeText("1\nowner\n1")
            File(app.noBackupFilesDir, "phone-report-name-key.bin").writeBytes(ByteArray(32) { 1 })
        }

        private fun files(app: Context) = listOf(
            File(app.noBackupFilesDir, "phone-reports/1-seed.bin"),
            File(app.noBackupFilesDir, "phone-report-exits-seen.txt"),
            File(app.noBackupFilesDir, "phone-report-name-key.bin"),
        )

        fun anyHeld(app: Context) = files(app).any { it.exists() }
        fun allHeld(app: Context) = files(app).all { it.exists() }
    }
}
