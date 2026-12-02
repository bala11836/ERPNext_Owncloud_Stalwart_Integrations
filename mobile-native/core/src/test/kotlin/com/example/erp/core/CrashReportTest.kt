package com.example.erp.core

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in CrashReport.kt (C rows; C9 and C10 are the phone's, in AccountTest). */
class CrashReportTest {
    private fun frame(cls: String, method: String = "run", file: String? = "Screen.kt", line: Int = 12) = StackTraceElement(cls, method, file, line)

    /** A crash as the phone would see it: the platform, a library and the app's own code, with a message about a person. */
    private fun crash(): Throwable {
        val cause = IllegalArgumentException("worker a@example.com, +91 98765 43210, Site A").apply {
            stackTrace = arrayOf(frame("java.util.Objects", "requireNonNull", "Objects.java", 209), frame("com.example.erp.core.Attendance", "teamSheet", "Attendance.kt", 401))
        }
        return IllegalStateException("could not mark Worker A at 17.385, 78.486", cause).apply {
            stackTrace = arrayOf(
                frame("androidx.compose.runtime.Recomposer", "run", "Recomposer.kt", 77),
                frame("com.example.erp.app.TeamScreen", "saveMark", "TeamScreen.kt", 212),
                frame("com.example.erp.app.TeamScreenKt\$TeamScreen\$1", "invoke", null, -1),
                StackTraceElement("com.example.erp.face.Native", "run", null, -2),
                frame("android.os.Handler", "dispatchMessage", "Handler.java", 958),
            )
        }
    }

    @Test
    fun c1_onlyTheClassNeverTheMessage() {
        val stack = CrashReport.stack(crash())
        assertTrue(stack, stack.startsWith("java.lang.IllegalStateException\n"))
        for (personal in listOf("Worker A", "17.385", "a@example.com", "98765", "Site A", "could not")) assertFalse(personal, personal in stack)
    }

    @Test
    fun c2_onlyTheAppsOwnFramesAtMost20() {
        assertEquals(
            listOf(
                "java.lang.IllegalStateException",
                "\tat com.example.erp.app.TeamScreen.saveMark(TeamScreen.kt:212)",
                "\tat com.example.erp.app.TeamScreenKt\$TeamScreen\$1.invoke(Unknown Source)",
                "\tat com.example.erp.face.Native.run(Native Method)",
                "Caused by: java.lang.IllegalArgumentException",
                "\tat com.example.erp.core.Attendance.teamSheet(Attendance.kt:401)",
            ),
            CrashReport.stack(crash()).split("\n"),
        )
        val deep = RuntimeException().apply { stackTrace = Array(50) { frame("com.example.erp.app.Deep", "step$it") } }
        assertEquals(1 + CrashReport.MOST_FRAMES, CrashReport.stack(deep).split("\n").size)
    }

    @Test
    fun c3_causesOnceEachAtMostFour() {
        // Made here, so without frames: this test's own class is in the app's package and would count as its code.
        fun bare(t: Throwable) = t.apply { stackTrace = emptyArray() }
        val a = bare(RuntimeException("a"))
        val b = bare(RuntimeException("b", a))
        a.initCause(b) // a cycle
        assertEquals(listOf("java.lang.RuntimeException", "Caused by: java.lang.RuntimeException"), CrashReport.stack(b).split("\n"))
        var chain: Throwable = bare(Error("last"))
        repeat(9) { chain = bare(RuntimeException("x", chain)) }
        assertEquals(1 + CrashReport.MOST_CAUSES, CrashReport.stack(chain).split("\n").size)
    }

    @Test
    fun c4_exactlyTheServersFieldsNumbersAsNumbersTheTimeInUtc() {
        val id = "0b6f7a3e-9c1d-4e2f-8a5b-6c7d8e9f0a1b"
        val report = CrashReport.report(id, crash(), "0.1.0", 1, 35, "samsung SM-E225F", Instant.parse("2026-12-01T10:15:42.123456789Z"))
        assertEquals(
            "{\"report_id\":\"$id\",\"kind\":\"crash\",\"app_version\":\"0.1.0\",\"app_build\":1,\"android_sdk\":35,\"device\":\"samsung SM-E225F\"," +
                "\"occurred_at\":\"2026-12-01T10:15:42Z\",\"stack\":\"java.lang.IllegalStateException\\n\\u0009at com.example.erp.app.TeamScreen.saveMark(TeamScreen.kt:212)\\n" +
                "\\u0009at com.example.erp.app.TeamScreenKt\$TeamScreen\$1.invoke(Unknown Source)\\n\\u0009at com.example.erp.face.Native.run(Native Method)\\n" +
                "Caused by: java.lang.IllegalArgumentException\\n\\u0009at com.example.erp.core.Attendance.teamSheet(Attendance.kt:401)\"}",
            report,
        )
        // The tab of each frame line is written 	 (the rules' JSON writer); the server reads it as a tab.
        // No device: the field is left out, never sent empty.
        assertFalse("device" in CrashReport.report(id, crash(), "0.1.0", 1, 35, null, Instant.EPOCH))
        assertEquals(mapOf("report" to report), CrashReport.args(report))
        assertEquals("erpnext_drive_integrations.phone_app.api.report_crash", CrashReport.METHOD)
    }

    @Test
    fun c5_theMakerAndModelOrNothing() {
        assertEquals("samsung SM-E225F", CrashReport.device("samsung", "SM-E225F"))
        assertEquals("OPPO CPH2525", CrashReport.device(" OPPO ", "CPH2525"))
        assertEquals("Google Pixel 8 (GKWS6)", CrashReport.device("Google", "Pixel 8 (GKWS6)"))
        assertNull("a character the server refuses", CrashReport.device("Maker", "Model™"))
        assertNull("too long", CrashReport.device("M", "x".repeat(60)))
        assertNull(CrashReport.device(null, " "))
    }

    @Test
    fun c6_acceptedOrARepeatLetsTheReportGo() {
        assertFalse(CrashReport.keepAfter(Outcome.SAVED, null))
        assertFalse(CrashReport.keepAfter(Outcome.STORED_DIFFERENTLY, null))
    }

    @Test
    fun c7_whatMaySucceedLaterIsKept() {
        for (outcome in listOf(Outcome.NO_CONNECTION, Outcome.SERVER_FAILED, Outcome.NOT_SIGNED_IN)) assertTrue(outcome.name, CrashReport.keepAfter(outcome, null))
        for (code in listOf("in_progress", "crash_rate_limited", "not_available", "not_signed_in")) assertTrue(code, CrashReport.keepAfter(Outcome.REFUSED, code))
    }

    @Test
    fun c8_whatWouldBeRefusedAgainGoes() {
        for (code in listOf("crash_invalid", "crash_field_not_allowed", "crash_too_large", "request_id_mismatch", null)) assertFalse("$code", CrashReport.keepAfter(Outcome.REFUSED, code))
        assertFalse(CrashReport.keepAfter(Outcome.NOT_ALLOWED, "not_allowed"))
    }
}
