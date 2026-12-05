package com.example.erp.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of the path table in Presence.kt, named by the row; rows shaped as `presence.incidents` makes them. */
class PresenceTest {
    private fun row(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "PI-1", "user" to "worker@example.com", "employee" to "EMP-W", "site" to "Site A", "day" to "2026-12-02",
        "why" to "absent", "state" to "Open", "suspended" to 0, "actions" to 3, "decided_by" to null, "decided_at" to null,
        "decision_reason" to null, "version" to "2026-12-02 10:00:00.123456",
    ) + more

    private fun one(vararg more: Pair<String, Any?>) = Presence.incidents(listOf(row(*more)))!!.single()

    @Test
    fun pi1TheList() {
        val read = one()
        assertEquals("PI-1", read.name)
        assertEquals(LocalDate.of(2026, 12, 2), read.day)
        assertEquals(IncidentState.OPEN, read.state)
        assertEquals("Absent today", Presence.whyWords(read.why))
        assertEquals("On leave today", Presence.whyWords("on_leave"))
        assertEquals(IncidentState.UNKNOWN, one("state" to "Pending").state)
        assertEquals(emptyList<Incident>(), Presence.incidents(emptyList<Any>()))
        for (key in listOf("name", "user", "state", "version")) assertNull(key, Presence.incidents(listOf(row() - key)))
        assertNull(Presence.incidents(listOf(row("day" to "today"))))
        assertNull(Presence.incidents("[]"))
        assertNull(Presence.incidents(listOf("PI-1")))
    }

    @Test
    fun pi2WhoMayDecide() {
        assertEquals(listOf(IncidentDecision.SUSPEND, IncidentDecision.CLEAR), Presence.decisions(one(), "hr@example.com"))
        // Never the person it concerns, and never nobody.
        assertEquals(emptyList<IncidentDecision>(), Presence.decisions(one(), "worker@example.com"))
        assertEquals(emptyList<IncidentDecision>(), Presence.decisions(one(), null))
        assertNull(Presence.args(one(), IncidentDecision.CLEAR, "Worked from home, agreed by phone.", "worker@example.com", "r".repeat(20)))
    }

    @Test
    fun pi3WhichDecision() {
        assertEquals(listOf(IncidentDecision.LIFT), Presence.decisions(one("state" to "Suspended"), "hr@example.com"))
        for (state in listOf("Cleared", "Lifted", "Pending")) assertEquals(state, emptyList<IncidentDecision>(), Presence.decisions(one("state" to state), "hr@example.com"))
    }

    @Test
    fun pi4TheReason() {
        assertNull(Presence.reasonProblem("Fine."))
        assertNull(Presence.reasonProblem("x".repeat(1000)))
        assertNotNull(Presence.reasonProblem("Fine"))
        assertNotNull(Presence.reasonProblem("   ok   "))
        assertNotNull(Presence.reasonProblem("x".repeat(1001)))
    }

    @Test
    fun pi5WhatIsSent() {
        val id = "0123456789abcdef0123"
        assertEquals(
            mapOf("name" to "PI-1", "decision" to "Suspend", "reason" to "Signed in while absent.", "version" to "2026-12-02 10:00:00.123456", "request_id" to id),
            Presence.args(one(), IncidentDecision.SUSPEND, "  Signed in while absent. ", "hr@example.com", id),
        )
        assertNull(Presence.args(one(), IncidentDecision.LIFT, "Signed in while absent.", "hr@example.com", id))
        assertNull(Presence.args(one(), IncidentDecision.CLEAR, "ok", "hr@example.com", id))
        assertEquals(Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed. "), Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed."))
    }

    @Test
    fun pi6Refusals() {
        for (code in listOf("decision_invalid", "reason_needed", "not_found", "not_allowed", "changed", "decided", "signin_service_error", "phone_only", "no_check_in", "away_today", "key_suspended", "apple_pay_limit")) {
            assertNotNull(code, Presence.refusal(code))
        }
        assertEquals(Requests.sentence("request_id_used"), Presence.refusal("request_id_used"))
    }
}
