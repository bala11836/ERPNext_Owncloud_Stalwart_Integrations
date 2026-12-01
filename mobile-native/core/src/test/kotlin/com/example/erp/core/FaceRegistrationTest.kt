package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FaceRegistration.kt (R rows). */
class FaceRegistrationTest {
    @Test
    fun r1_theRegistrationCarriesTheConsentTheLiveStepAndTheRequestId() {
        val args = FaceRegistration.enrolArgs("EMP-1", "data:image/jpeg;base64,AA==", "v2", "req-000000000000001", listOf("blink", "turn_left"), passed = true)
        assertEquals("EMP-1", args["employee"])
        assertEquals("[\"data:image/jpeg;base64,AA==\"]", args["photos"])
        assertEquals("{\"accepted\":true,\"identity_checked\":true,\"agreement_version\":\"v2\",\"language\":\"English\"}", args["consent"])
        assertEquals("{\"challenge\":[\"blink\",\"turn_left\"],\"passed\":true}", args["live_step"])
        assertEquals("req-000000000000001", args["request_id"])
        // No move asked: no live step is sent.
        assertFalse("live_step" in FaceRegistration.enrolArgs("EMP-1", "data:x", "v2", "req-000000000000001", emptyList(), passed = true))
    }

    @Test
    fun r2_theServerTookIt() =
        assertEquals(Enrolled.Waiting("first"), FaceRegistration.enrolled(Reply.Answer(200, fields = mapOf("awaiting_confirmation" to "true", "kind" to "first"))))

    @Test
    fun r3_aRefusalSaysWhy() {
        assertEquals(Enrolled.Refused("hr_identity_check_needed", FaceRegistration.AFTER_DELETION),
            FaceRegistration.enrolled(Reply.Answer(417, "x", mapOf("code" to "hr_identity_check_needed"))))
        assertEquals(Enrolled.Refused("not_live", "Not live."), FaceRegistration.enrolled(Reply.Answer(417, "Not live.", mapOf("code" to "not_live"))))
        assertEquals("You may not register this face. Ask HR.", FaceRegistration.refusal("not_allowed", "x"))
    }

    @Test
    fun r4_noConnection() {
        assertEquals(Enrolled.NoConnection, FaceRegistration.enrolled(Reply.NoConnection("x")))
        assertEquals("Registration needs the server. Try again with signal.", FaceRegistration.NEEDS_SERVER)
    }

    @Test
    fun r5_eachWorkersFaceFromFacePeople() {
        val workers = listOf(
            mapOf("employee" to "W1", "face_state" to "registered"),
            mapOf("employee" to "W2", "face_state" to "waiting"),
            mapOf("employee" to "W3", "face_state" to "none"),
        )
        assertEquals(mapOf("W1" to WorkerFace.REGISTERED, "W2" to WorkerFace.WAITING_FOR_PM, "W3" to WorkerFace.NOT_REGISTERED), FaceRegistration.people(workers))
        assertNull("not readable", FaceRegistration.people("[]"))
        assertEquals("v3", FaceRegistration.agreementVersion(Reply.Answer(200, fields = mapOf("version" to " v3 "))))
        assertNull(FaceRegistration.agreementVersion(Reply.Answer(200, fields = mapOf("version" to ""))))
    }

    @Test
    fun r6_withoutAnEmployeeRecordNobodyIsRegistered() {
        assertEquals(FaceRegistration.NO_RECORD, FaceRegistration.blocked(null, "W1", deletedBefore = false, hrOrAdmin = true))
        assertEquals(FaceRegistration.NO_RECORD, FaceRegistration.blocked(" ", "W1", deletedBefore = false, hrOrAdmin = true))
        assertNull(FaceRegistration.blocked("SUP", "W1", deletedBefore = false, hrOrAdmin = false))
    }

    @Test
    fun r7_neverOnesOwnFace_hrAndTheAdminIncluded() {
        assertEquals("You cannot register your own face. HR registers it.", FaceRegistration.blocked("EMP-HR", "emp-hr", deletedBefore = false, hrOrAdmin = true))
    }

    @Test
    fun r8_afterADelete_onlyHrOrTheAdminRegisterAgain() {
        assertEquals(FaceRegistration.AFTER_DELETION, FaceRegistration.blocked("SUP", "W1", deletedBefore = true, hrOrAdmin = false))
        assertNull(FaceRegistration.blocked("EMP-HR", "W1", deletedBefore = true, hrOrAdmin = true))
    }

    @Test
    fun r9_theProjectManagersCalls() {
        val waiting = FaceRegistration.pending(listOf(mapOf("employee" to "W1", "employee_name" to "Worker One", "site" to "S1", "registered_by" to "sup@example.com", "version" to 3, "may_decide" to true)))
        assertEquals(listOf(WaitingRegistration("W1", "Worker One", "S1", "sup@example.com", "3", true)), waiting)
        assertEquals(mapOf("employee" to "W1", "decision" to "Confirm", "version" to "3", "request_id" to "req-000000000000001"), FaceRegistration.decideArgs("W1", true, "ignored", "3", "req-000000000000001"))
        assertEquals("Not the same person", FaceRegistration.decideArgs("W1", false, " Not the same person ", null, "req-000000000000001")["reason"])
        assertTrue(FaceRegistration.decideArgs("W1", false, "x".repeat(600), null, "r")["reason"]!!.length == 500)
    }
}
