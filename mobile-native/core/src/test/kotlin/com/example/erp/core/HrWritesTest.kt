package com.example.erp.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in HrWrites.kt, named by the row; answers shaped as the owner's `hr_writes.py` makes them. */
class HrWritesTest {
    private val today = LocalDate.of(2026, 12, 14)
    private val form = LeaveForm(type = "Casual Leave", from = LocalDate.of(2026, 12, 20), to = LocalDate.of(2026, 12, 22), reason = " fever ")
    private val reason = "  Asked by phone, no app  "

    private fun leaveRow(docstatus: Int, status: String) = DocLists.page(
        DocLists.leave("HR-EMP-1"),
        listOf(mapOf("name" to "LA-1", "employee" to "HR-EMP-1", "leave_type" to "Casual Leave", "from_date" to "2026-12-01", "to_date" to "2026-12-02", "status" to status, "docstatus" to docstatus, "modified" to "2026-12-10 10:00:00.123456")),
    )!!.rows.single()

    private val day = DocLists.page(
        DocLists.attendance("HR-EMP-1"),
        listOf(mapOf("name" to "ATT-1", "employee" to "HR-EMP-1", "attendance_date" to "2026-12-01", "status" to "Present", "modified" to "2026-12-01 18:00:00")),
    )!!.rows.single()

    private fun contactAnswer(vararg more: Pair<String, Any?>) = mapOf<String, Any?>(
        "employee" to "HR-EMP-1", "employee_name" to "Worker One", "modified" to "2026-12-10 10:00:00", "own" to false,
        "person_to_be_contacted" to "Parent One", "emergency_phone_number" to "", "relation" to "Mother", "current_address" to "Street 1", "permanent_address" to "",
    ) + more

    private val contact = HrWrites.contact(contactAnswer())!!

    @Test
    fun hw1TheServerHasThem() {
        assertTrue(HrWrites.server("75e736c8345b"))
        assertFalse("never merged: unknown, so tried", "56a8fce8a43e" in SignIn.KNOWN_CONTRACTS || "664b93eadcd8" in SignIn.KNOWN_CONTRACTS)
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(HrWrites.CONTRACTS))
        assertTrue("newer: tried, the server decides", HrWrites.server("ffffffffffff"))
        assertFalse(HrWrites.server("fa6ff30a58d0"))
        assertFalse(HrWrites.server(null))
        assertFalse("the owner's main before #383", HrWrites.server("215c6c8cbc7d"))
        // #383's server carries all of the owner's main: leave, seq, zones and the admin's jobs.
        val pr383 = "75e736c8345b"
        assertTrue(BoundaryWalk.takesSeq(pr383) && pr383 in BoundaryWalk.SEQ_CONTRACTS)
        assertTrue(Zones.zonesServer(pr383) && pr383 in Zones.ZONE_CONTRACTS)
        assertTrue(LeaveSend.served(pr383) && pr383 in LeaveSend.CONTRACTS)
        assertTrue(AdminPhone.server(pr383) && pr383 in AdminPhone.ADMIN_CONTRACTS)
    }

    @Test
    fun hw2EveryWriteIsSigned() {
        for (method in HrWrites.CHANGES) {
            assertTrue(method, SignedDecision.signs(method) && SignedDecision.resends(method))
            assertEquals(method, SendClass.NEVER, Outbox.classOf(method))
        }
        assertFalse(SignedDecision.signs(HrWrites.CONTACT))
        assertEquals(listOf("C59", "C60", "C61", "C62", "C63"), Outbox.ROUTES.filter { it.method in HrWrites.CHANGES }.map { it.row })
    }

    @Test
    fun hw3LeaveForSomeone() {
        val args = HrWrites.leaveArgs("HR-EMP-1", form, reason)!!
        assertEquals("HR-EMP-1", args["employee"])
        assertEquals("Asked by phone, no app", args["reason"])
        assertEquals("""{"leave_type":"Casual Leave","from_date":"2026-12-20","to_date":"2026-12-22","half_day":0,"description":"fever"}""", args["payload"])
        val half = HrWrites.leaveArgs("HR-EMP-1", form.copy(halfDay = true, halfDayDate = LocalDate.of(2026, 12, 21)), reason)!!
        assertTrue(half["payload"]!!.contains(""""half_day":1,"half_day_date":"2026-12-21""""))
        assertEquals("Choose the kind of leave.", HrWrites.leaveProblem(form.copy(type = null), reason))
        assertEquals("Choose the first and the last day.", HrWrites.leaveProblem(form.copy(to = null), reason))
        assertEquals("The last day is before the first day.", HrWrites.leaveProblem(form.copy(to = LocalDate.of(2026, 12, 19)), reason))
        assertNotNull(HrWrites.leaveProblem(form.copy(halfDay = true, halfDayDate = LocalDate.of(2026, 12, 25)), reason))
        assertEquals(Presence.REASON_SHORT, HrWrites.leaveProblem(form, "ok"))
        assertNull(HrWrites.leaveArgs("HR-EMP-1", form, "ok"))
    }

    @Test
    fun hw4ALeaveRowsStep() {
        assertEquals(HrStep.WITHDRAW, HrWrites.leaveStep(leaveRow(0, "Open")))
        assertEquals(HrStep.CANCEL, HrWrites.leaveStep(leaveRow(1, "Approved")))
        assertEquals(HrStep.CANCEL, HrWrites.leaveStep(leaveRow(1, "Rejected")))
        assertNull(HrWrites.leaveStep(leaveRow(2, "Approved")))
        assertNull(HrWrites.leaveStep(leaveRow(0, "Approved")))
        assertNull(HrWrites.leaveStep(leaveRow(0, "Cancelled")))
    }

    @Test
    fun hw5WithdrawOrCancel() {
        assertEquals(
            mapOf("name" to "LA-1", "modified" to "2026-12-10 10:00:00.123456", "reason" to "Asked by phone, no app"),
            HrWrites.cancelArgs(leaveRow(1, "Approved"), reason),
        )
        assertNull(HrWrites.cancelArgs(leaveRow(2, "Approved"), reason))
        assertNull("no modified read", HrWrites.cancelArgs(ListRow("LA-1", "x", "y", mapOf("docstatus" to "1")), reason))
        assertNull(HrWrites.cancelArgs(leaveRow(1, "Approved"), "no"))
    }

    @Test
    fun hw6MarkADay() {
        assertEquals(
            mapOf("employee" to "HR-EMP-1", "attendance_date" to "2026-12-14", "status" to "Absent", "reason" to "Asked by phone, no app"),
            HrWrites.markArgs("HR-EMP-1", today, "Absent", reason, today),
        )
        assertEquals("A day in the future cannot be marked.", HrWrites.markProblem(today.plusDays(1), "Present", reason, today))
        assertNotNull(HrWrites.markProblem(today, "On Leave", reason, today))
        assertNull(HrWrites.markArgs("HR-EMP-1", today, null, reason, today))
    }

    @Test
    fun hw7CorrectADay() {
        assertEquals(listOf("Absent", "Half Day", "Work From Home"), HrWrites.corrections(day))
        assertEquals(
            mapOf("name" to "ATT-1", "status" to "Absent", "modified" to "2026-12-01 18:00:00", "reason" to "Asked by phone, no app"),
            HrWrites.correctArgs(day, "Absent", reason),
        )
        assertNull("the same status", HrWrites.correctArgs(day, "Present", reason))
        assertNull(HrWrites.correctArgs(day, "Absent", "no"))
    }

    @Test
    fun hw8ContactRead() {
        assertEquals("Worker One", contact.name)
        assertEquals("Mother", contact.values["relation"])
        assertEquals(HrWrites.CONTACT_FIELDS.keys, contact.values.keys)
        assertFalse(contact.own)
        for (bad in listOf(contactAnswer("modified" to null), contactAnswer("relation" to null), contactAnswer("relation" to 5), contactAnswer("own" to "maybe"), contactAnswer("employee" to ""))) {
            assertNull(bad.toString(), HrWrites.contact(bad))
        }
        for (field in listOf("cell_number", "personal_email", "bank_ac_no", "ctc", "user_id")) assertFalse(field, field in HrWrites.CONTACT_FIELDS)
    }

    @Test
    fun hw9ContactChange() {
        val typed = contact.values + mapOf("relation" to " Mother ", "current_address" to "Street 2", "emergency_phone_number" to "")
        val args = HrWrites.contactArgs(contact, typed, reason)!!
        assertEquals("""{"current_address":"Street 2"}""", args["values"])
        assertEquals("2026-12-10 10:00:00", args["modified"])
        assertEquals("Nothing was changed.", HrWrites.contactProblem(contact, contact.values, reason))
        assertEquals("One of the values is too long.", HrWrites.contactProblem(contact, mapOf("relation" to "x".repeat(141)), reason))
        assertNull(HrWrites.contactArgs(contact, typed, "no"))
    }

    @Test
    fun hw10Refusals() {
        assertEquals(HrWrites.OWN, HrWrites.refusal("own_record"))
        assertTrue(HrWrites.refusal("field_managed")!!.contains("Attendance exceptions"))
        assertNull("Frappe HR's own sentence", HrWrites.refusal("refused"))
        assertNull(HrWrites.refusal("not_allowed"))
        for (code in listOf("attendance_exists", "not_submitted", "nothing_to_do", "changed", "leave_decided", "leave_approver_invalid", "day_invalid", "status_unknown", "field_not_allowed", "too_long", "reason_needed", "reason_too_long", "hr_invalid", "not_found", "payroll_done", "status_changed")) {
            assertNotNull(code, HrWrites.refusal(code))
        }
        assertEquals(SignedDecision.sentence("signature_needed"), HrWrites.refusal("signature_needed"))
        assertEquals(Requests.sentence("in_progress"), HrWrites.refusal("in_progress"))
        assertNull(HrWrites.refusal("something_new"))
    }

    @Test
    fun hw11Answers() {
        assertEquals(true to "It was cancelled already. Nothing changed.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "true", "docstatus" to "2")))
        assertEquals(true to "Leave cancelled.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "2")))
        assertEquals(true to "Leave request withdrawn.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "0", "status" to "Cancelled")))
        assertFalse(HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "1")).first)
        assertEquals(true to "Day marked: Absent.", HrWrites.result(HrWrites.MARK, mapOf("name" to "ATT-2", "status" to "Absent")))
        assertEquals(true to "Day corrected to Absent.", HrWrites.result(HrWrites.CORRECT, mapOf("name" to "ATT-1-1", "status" to "Absent")))
        assertTrue(HrWrites.result(HrWrites.LEAVE_APPLY, mapOf("name" to "LA-9")).first)
        assertTrue(HrWrites.result(HrWrites.CONTACT_SAVE, mapOf("employee" to "HR-EMP-1")).first)
        assertFalse(HrWrites.result(HrWrites.MARK, emptyMap()).first)
    }

    @Test
    fun hw12OwnRecord() {
        val own = HrWrites.contact(contactAnswer("own" to true))!!
        assertTrue(own.own)
        assertNull(HrWrites.contactArgs(own, own.values + ("relation" to "Father"), reason))
    }

    @Test
    fun oneRequestIdPerAct() {
        val a = HrWrites.leaveArgs("HR-EMP-1", form, reason)!!
        assertEquals(HrWrites.key(HrWrites.LEAVE_APPLY, a), HrWrites.key(HrWrites.LEAVE_APPLY, a.entries.reversed().associate { it.toPair() }))
        assertFalse(HrWrites.key(HrWrites.LEAVE_APPLY, a) == HrWrites.key(HrWrites.LEAVE_APPLY, a + ("reason" to "Another reason")))
    }
}
