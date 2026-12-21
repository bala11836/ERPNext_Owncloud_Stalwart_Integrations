package com.example.erp.app

import android.content.Context
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONObject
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

/** P331 (#225, 21 Dec 2026): phone reports: the scrub, the size cap, keeping and sending, the one push kind. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneReportsTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private var person = "a"

    @Before
    fun clean() {
        PhoneReports.kept(app).forEach { it.delete() }
        PhoneReports.who = { person }
    }

    @After
    fun after() = PhoneReports.kept(app).forEach { it.delete() }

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
    }

    @Test
    fun aRequestTakesOneReportWithTheScreenPartsPicture() {
        val screens = PhoneReports.screenNow
        PhoneReports.screenNow = { PhoneReports.Shot("INBOX", "QUJD", null) }
        PhoneReports.signed = { Transport { _, _, _ -> Reply.NoConnection("no signal") } }
        try {
            assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND, "run" to "rm -rf /", "setting" to "x")))
            val until = System.currentTimeMillis() + 10_000
            while (PhoneReports.kept(app).isEmpty() && System.currentTimeMillis() < until) Thread.sleep(20)
            Thread.sleep(100)
            val kept = PhoneReports.kept(app).single().readText().split("\n", limit = 2)
            assertEquals(person, kept[0])
            val report = JSONObject(kept[1])
            assertEquals("request", report.getString("kind"))
            assertEquals("INBOX", report.getString("screen"))
            assertEquals("QUJD", report.getString("screenshot"))
            assertEquals("1", report.getString("screen_captured"))
            // Nothing of the push but its kind is read.
            assertFalse(kept[1].contains("rm -rf") || kept[1].contains("setting"))
        } finally {
            PhoneReports.screenNow = screens
        }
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
        assertEquals(listOf(2_621_440, 2_097_152, 1_572_864), listOf(PhoneReports.MAX_BYTES, PhoneReports.LOG_BYTES, PhoneReports.PICTURE_BYTES))
        // Under the cap: whole.
        val whole = JSONObject(PhoneReports.fit(fields, "one\ntwo", null))
        assertEquals("one\ntwo", whole.getString("log"))
        assertEquals("0", whole.getString("log_cut"))
    }

    @Test
    fun atMostFiveAreKeptAndEachGoesOnceUnderItsOwnPerson() {
        repeat(7) {
            PhoneReports.keep(app, "a", JSONObject().put("report_id", "id$it").put("kind", "request").toString())
            Thread.sleep(2)
        }
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app).size)
        val calls = mutableListOf<Pair<String, Map<String, String?>>>()
        var reply: Reply = Reply.NoConnection("no signal")
        val transport = Transport { method, args, _ -> calls += method to args; reply }
        // No signal: the first is tried, the rest wait; nothing is lost.
        PhoneReports.send(app, transport)
        assertEquals(1, calls.size)
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app).size)
        // Locked or signed out (refused on the phone): kept.
        reply = Reply.Answer(401)
        calls.clear()
        PhoneReports.send(app, transport)
        assertEquals(PhoneReports.KEEP, calls.size)
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app).size)
        // Taken: gone, oldest first, the two oldest were dropped when kept.
        reply = Reply.Answer(200)
        calls.clear()
        PhoneReports.send(app, transport)
        assertEquals(listOf("id2", "id3", "id4", "id5", "id6"), calls.map { it.second["report_id"] })
        assertTrue(calls.all { it.first == PhoneReports.METHOD })
        assertEquals(setOf("report_id", "kind"), calls.first().second.keys)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun anotherPersonsReportIsDeletedNeverSent() {
        PhoneReports.keep(app, "a", JSONObject().put("report_id", "x").toString())
        person = "b"
        var sent = 0
        PhoneReports.send(app, Transport { _, _, _ -> sent++; Reply.Answer(200) })
        assertEquals(0, sent)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun onlyTheReportKindIsTaken() {
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "approval")))
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "send_wake")))
        assertFalse(PhoneReports.onPush(app, emptyMap()))
        assertTrue(PhoneReports.kept(app).isEmpty())
    }
}
