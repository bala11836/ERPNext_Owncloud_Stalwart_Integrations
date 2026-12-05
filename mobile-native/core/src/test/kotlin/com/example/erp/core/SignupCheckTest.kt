package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in SignupCheck.kt (SC rows), items shaped from API.md "Phone sign-up" (91d5286). */
class SignupCheckTest {
    private fun row(vararg change: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "name" to "PSR-0001", "state" to "Pending identity", "kind" to null, "employee" to "EMP-1", "employee_name" to "Ravi Kumar",
        "person_name" to "Ravi Kumar", "first_name" to "Ravi", "surname" to "Kumar", "email" to "name@example.com", "mobile" to "+91 90000 00000",
        "requested_at" to "2026-12-02 10:00:00", "expires_at" to "2026-12-05 10:00:00", "checker_role" to "project_manager", "identity_by" to null,
        "version" to "2026-12-02 10:00:00.123456", "actions" to listOf("confirm_identity", "refuse"), "photo" to "data:image/jpeg;base64,AAAA",
    ) + change

    private val item = SignupChecks.item(row())!!
    private val waiting = WaitingItem("m-1", "verify", null, "Phone Sign-up Request", "PSR-0001", null, null)

    @Test
    fun sc1_aSignupRowOpensItsOwnPageWithItsHeading() {
        assertTrue(SignupChecks.isSignup(waiting))
        assertFalse(SignupChecks.isSignup(waiting.copy(doctype = "Field Attendance Entry")))
        assertEquals("Phone sign-up to check", Approvals.heading(waiting))
    }

    @Test
    fun sc2_theDetailIsReadStrictly() {
        assertEquals("Ravi Kumar", item.personName)
        assertEquals(setOf("confirm_identity", "refuse"), item.actions)
        assertEquals("data:image/jpeg;base64,AAAA", item.photo)
        assertNull("a photo that is not a picture's data URL is not shown", SignupChecks.item(row("photo" to "data:text/html;base64,AAAA"))!!.photo)
        for (bad in listOf("name" to null, "state" to "", "version" to null, "actions" to "confirm_identity", "actions" to listOf(1))) {
            assertNull(bad.toString(), SignupChecks.item(row(bad)))
        }
        assertEquals("the name from its parts", "Ravi Kumar", SignupChecks.item(row("person_name" to null))!!.personName)
        assertFalse("never printed", item.toString().contains("Ravi"))
    }

    @Test
    fun sc3_theButtonsAreExactlyTheServersActions() {
        assertEquals(listOf(SignupDecision.CONFIRM, SignupDecision.REFUSE), SignupChecks.choices(item))
        assertEquals(listOf(SignupDecision.APPROVE), SignupChecks.choices(item.copy(actions = setOf("approve", "something_new"))))
        assertEquals(emptyList<SignupDecision>(), SignupChecks.choices(item.copy(actions = emptySet())))
    }

    @Test
    fun sc4_theConfirmationNeedsTheCodeTheDocumentAndTheList() {
        assertNull(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Aadhaar", true, ""))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "04251", "Aadhaar", true, "")!!.contains("6 digits"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "04251a", "Aadhaar", true, "")!!.contains("6 digits"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Ration card", true, "")!!.contains("document"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", null, true, "")!!.contains("document"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Passport", false, "")!!.contains("tick"))
        assertEquals(listOf("Aadhaar", "PAN card", "Driving licence", "Voter ID", "Passport", "Company ID card"), SignupChecks.DOCUMENTS)
    }

    @Test
    fun sc5_eachCallSendsExactlyApiMdsFields() {
        assertEquals(
            linkedMapOf("name" to "PSR-0001", "check_code" to "042517", "id_document" to "PAN card", "phone_list_seen" to "1", "version" to item.version, "request_id" to "r-0123456789abcdef"),
            SignupChecks.args(SignupDecision.CONFIRM, item, " 042517 ", "PAN card", "", "r-0123456789abcdef"),
        )
        assertEquals(linkedMapOf("name" to "PSR-0001", "version" to item.version, "request_id" to "r-0123456789abcdef"), SignupChecks.args(SignupDecision.APPROVE, item, "", null, "", "r-0123456789abcdef"))
        assertEquals(linkedMapOf("name" to "PSR-0001", "reason" to "Not our employee", "version" to item.version, "request_id" to "r-0123456789abcdef"),
            SignupChecks.args(SignupDecision.REFUSE, item, "", null, " Not our employee ", "r-0123456789abcdef"))
        // The same content is the same request; another code is another.
        assertEquals(SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517", "PAN card", ""), SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517 ", "PAN card", ""))
        assertTrue(SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517", "PAN card", "") != SignupChecks.idKey(SignupDecision.CONFIRM, item, "042518", "PAN card", ""))
    }

    @Test
    fun sc6_theFingerprintQuestionNamesThePersonAndTheDecision() {
        assertTrue(SignupChecks.question(SignupDecision.CONFIRM, item, "Passport").contains("Ravi Kumar") && SignupChecks.question(SignupDecision.CONFIRM, item, "Passport").contains("Passport"))
        assertTrue(SignupChecks.question(SignupDecision.APPROVE, item, null).startsWith("Approve"))
        assertTrue(SignupChecks.question(SignupDecision.REFUSE, item, null).startsWith("Refuse"))
    }

    @Test
    fun sc7_doneSaysTheDecisionAndReadsTheListAgain() {
        for (decision in SignupDecision.entries) {
            val said = SignupChecks.said(decision, Outcome.SAVED, "done", "Saved.")
            assertTrue(said.done && said.reread && !said.keepId)
        }
        assertTrue(SignupChecks.said(SignupDecision.CONFIRM, Outcome.SAVED, "done", "x").sentence.startsWith("Identity confirmed"))
    }

    @Test
    fun sc8_aWrongCodeIsTypedAgain() {
        val said = SignupChecks.said(SignupDecision.CONFIRM, Outcome.REFUSED, "check_code_wrong", "x")
        assertFalse(said.done || said.keepId)
        assertTrue(said.sentence.contains("not the code"))
    }

    @Test
    fun sc9_theLastWrongCodeRefusesTheRequest() {
        val said = SignupChecks.said(SignupDecision.CONFIRM, Outcome.SAVED, "check_code_wrong", "x")
        assertTrue(said.done && said.reread)
        assertTrue(said.sentence.contains("refused"))
    }

    @Test
    fun sc10_busyAndNoAnswerAreTriedAgainWithTheSameId() {
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "busy", "x").keepId)
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "in_progress", "x").keepId)
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.NO_CONNECTION, null, "No answer").keepId)
        assertEquals("No answer", SignupChecks.said(SignupDecision.APPROVE, Outcome.NO_CONNECTION, null, "No answer").sentence)
        assertFalse(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "request_id_mismatch", "x").keepId)
    }

    @Test
    fun sc11_decidedChangedAndExpiredReadItAgain() {
        for (code in listOf("decided", "changed", "expired")) assertTrue(code, SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, code, "x").reread)
    }

    @Test
    fun sc12_everyOtherRefusalCodeHasItsSentence() {
        val generic = SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "something_new", "x").sentence
        for (code in listOf("person_inactive", "own_request", "not_allowed", "not_found", "id_document_needed", "phone_list_needed", "reason_needed", "version_needed",
            "second_approver_needed", "no_erp_user", "account_changed", "no_signin_account", "signin_admin_account", "signin_service_not_configured", "signin_service_error",
            "not_available", "request_id_needed", "request_id_mismatch")) {
            val sentence = SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, code, "x").sentence
            assertTrue(code, sentence != generic && !sentence.contains(code))
        }
    }

    @Test
    fun sc13_aRefusalNeedsAReasonOfAtMost280Letters() {
        assertTrue(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "  ")!!.contains("why"))
        assertTrue(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "a".repeat(281))!!.contains("280"))
        assertNull(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "Not our employee"))
        assertNull(SignupChecks.problem(SignupDecision.APPROVE, "", null, false, ""))
    }
}
