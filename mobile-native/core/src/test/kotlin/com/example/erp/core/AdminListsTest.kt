package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in AdminLists.kt, named by the row; rows shaped as sir's `admin_tools` makes them. */
class AdminListsTest {
    private fun phoneRow(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "FFP-1", "user" to "sup@example.com", "full_name" to "Supervisor One", "state" to "Active", "face_granted" to true,
        "attested_at" to "2026-12-01 09:00:00.123456", "last_contact" to "2026-12-08 10:42:00", "revoked_at" to null, "revoked_by" to null,
        "revoked_reason" to null, "revoked_kind" to null, "lifted" to false, "lifted_by" to null, "lifted_at" to null, "lift_reason" to null,
    ) + more

    private fun phone(vararg more: Pair<String, Any?>) = AdminLists.phones(listOf(phoneRow(*more)))!!.single()

    private fun receiverRow(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "NCR-1", "user" to "rec@example.com", "full_name" to "Receiver One", "number" to "+919876504321", "enabled" to true,
        "state" to "Confirmed", "battery_pct" to 45, "charging" to true, "last_heard" to "2026-12-08 10:40:00", "last_used_at" to null,
    ) + more

    private fun receiver(vararg more: Pair<String, Any?>) = AdminLists.receivers(listOf(receiverRow(*more)), "5")!!.items.single()

    @Test
    fun al1ThePhonesList() {
        val read = phone()
        assertEquals("FFP-1", read.name)
        assertEquals("Supervisor One", read.person)
        assertEquals(LocalDateTime.of(2026, 12, 8, 10, 42), read.lastContact)
        assertEquals(LocalDateTime.of(2026, 12, 1, 9, 0), read.attestedAt)
        assertTrue(read.faceGranted)
        assertEquals("Name not known", phone("full_name" to null).person)
        assertEquals(emptyList<FacePhoneRow>(), AdminLists.phones(emptyList<Any>()))
        for (key in listOf("name", "state")) assertNull(key, AdminLists.phones(listOf(phoneRow() - key)))
        assertNull(AdminLists.phones(listOf(phoneRow("face_granted" to 1))))
        assertNull(AdminLists.phones(listOf(phoneRow("lifted" to null))))
        assertNull(AdminLists.phones(listOf(phoneRow("last_contact" to "yesterday"))))
        assertNull(AdminLists.phones(listOf(phoneRow("revoked_reason" to 7))))
        assertNull(AdminLists.phones("not a list"))
        assertNull(AdminLists.phones(listOf("not a row")))
    }

    @Test
    fun al2APhonesState() {
        assertEquals(FacePhoneState.ACTIVE, phone().state)
        assertEquals(FacePhoneState.REFUSED, phone("state" to "Refused").state)
        assertEquals(FacePhoneState.REVOKED, phone("state" to "Revoked").state)
        assertEquals(FacePhoneState.LIFTED, phone("state" to "Revoked", "lifted" to true).state)
        assertEquals(FacePhoneState.UNKNOWN, phone("state" to "Pending").state)
        assertEquals("State not known. Open it on a computer.", FacePhoneState.UNKNOWN.word)
        assertEquals("Removed by HR or the admin", AdminLists.kindWords("manual"))
        assertEquals("Removed by itself: the phone failed its security check", AdminLists.kindWords("attestation"))
        assertNull(AdminLists.kindWords(null))
    }

    @Test
    fun al3PhoneButtons() {
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone()))
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone("state" to "Refused")))
        assertEquals(listOf(PhoneStep.LIFT), AdminLists.steps(phone("state" to "Revoked")))
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone("state" to "Revoked", "lifted" to true)))
        assertEquals(emptyList<PhoneStep>(), AdminLists.steps(phone("state" to "Pending")))
    }

    @Test
    fun al4TheReason() {
        assertNull(AdminLists.reasonProblem(PhoneStep.REMOVE, "  abc  "))
        assertEquals("Give a reason of at least three characters.", AdminLists.reasonProblem(PhoneStep.REMOVE, "ab"))
        assertEquals("Give a reason of at least three characters.", AdminLists.reasonProblem(PhoneStep.REMOVE, "     "))
        assertNull(AdminLists.reasonProblem(PhoneStep.LIFT, "Found again"))
        assertEquals("Give a reason of at least ten characters.", AdminLists.reasonProblem(PhoneStep.LIFT, "Found it"))
        assertNull(AdminLists.reasonProblem(PhoneStep.LIFT, "a".repeat(300)))
        assertEquals("At most 300 characters.", AdminLists.reasonProblem(PhoneStep.LIFT, "a".repeat(301)))
        // An emoji is one character, as the server counts it.
        assertNull(AdminLists.reasonProblem(PhoneStep.REMOVE, "📱".repeat(300)))
        assertEquals(301, AdminLists.limit("📱".repeat(400)).let { it.codePointCount(0, it.length) })
    }

    @Test
    fun al5WhatIsSent() {
        assertEquals(mapOf("name" to "FFP-1", "reason" to "Phone lost", "request_id" to "R-1"), AdminLists.args(phone(), PhoneStep.REMOVE, "  Phone lost ", "R-1"))
        assertNull("Lift on a phone that is not removed", AdminLists.args(phone(), PhoneStep.LIFT, "Found it again", "R-1"))
        assertNull("too short", AdminLists.args(phone(), PhoneStep.REMOVE, "ab", "R-1"))
        assertEquals(AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone lost"), AdminLists.idKey(phone(), PhoneStep.REMOVE, " Phone lost "))
        assertFalse(AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone lost") == AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone stolen"))
    }

    @Test
    fun al6PhoneRefusals() {
        assertEquals("Only HR or the admin can do this.", AdminLists.refusal(PhoneStep.REMOVE, "not_allowed"))
        assertEquals("The reason was not taken. Write 3 to 300 characters.", AdminLists.refusal(PhoneStep.REMOVE, "refused"))
        assertEquals("This phone's face part is not removed now. Read the list again.", AdminLists.refusal(PhoneStep.LIFT, "refused"))
        assertEquals("Give a reason of at least ten characters.", AdminLists.refusal(PhoneStep.LIFT, "lift_reason"))
        for (code in listOf("phone_only", "no_check_in", "away_today", "key_suspended", "not_found")) assertNotNull(code, AdminLists.refusal(PhoneStep.LIFT, code))
        assertEquals(Requests.sentence("request_id_used"), AdminLists.refusal(PhoneStep.REMOVE, "request_id_used"))
        assertEquals(Requests.sentence("in_progress"), AdminLists.refusal(PhoneStep.LIFT, "in_progress"))
        assertNull(AdminLists.refusal(PhoneStep.REMOVE, "something_new"))
        assertTrue(AdminLists.stale(PhoneStep.LIFT, "refused"))
        assertFalse(AdminLists.stale(PhoneStep.REMOVE, "refused"))
        assertTrue(AdminLists.stale(PhoneStep.REMOVE, "not_found"))
    }

    @Test
    fun al7TheReceiversList() {
        val read = AdminLists.receivers(listOf(receiverRow(), receiverRow("name" to "NCR-2", "battery_pct" to null, "charging" to null)), "5")!!
        assertEquals(5, read.limit)
        assertEquals(2, read.items.size)
        assertEquals(45, read.items[0].batteryPct)
        assertEquals("Battery 45 %, charging", AdminLists.batteryWords(read.items[0]))
        assertNull(AdminLists.batteryWords(read.items[1]))
        assertEquals("Battery 45 %, not charging", AdminLists.batteryWords(receiver("charging" to false)))
        assertEquals(LocalDateTime.of(2026, 12, 8, 10, 40), read.items[0].lastHeard)
        assertNull(AdminLists.receivers(listOf(receiverRow()), null))
        for (key in listOf("name", "enabled")) assertNull(key, AdminLists.receivers(listOf(receiverRow() - key), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("battery_pct" to 101)), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("battery_pct" to "45")), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("charging" to 1)), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("last_heard" to "soon")), "5"))
        assertNull(AdminLists.receivers("[]", "5"))
    }

    @Test
    fun al8AReceiversState() {
        assertEquals(ReceiverState.TESTING, AdminLists.receiverState("Waiting for its test message"))
        assertEquals(ReceiverState.TESTING, AdminLists.receiverState("testing"))
        assertEquals(ReceiverState.CONFIRMED, AdminLists.receiverState("Confirmed"))
        assertEquals(ReceiverState.CONFIRMED, AdminLists.receiverState("confirmed"))
        assertEquals(ReceiverState.UNKNOWN, AdminLists.receiverState("Silent"))
        assertEquals(Tone.GOOD to "In use", AdminLists.stateWords(receiver()))
        assertEquals(Tone.WAITING to "Testing: send the test message", AdminLists.stateWords(receiver("state" to "Waiting for its test message")))
        assertEquals(Tone.PLAIN to "Switched off", AdminLists.stateWords(receiver("enabled" to false)))
        assertEquals(Tone.CARE to "State not known. Open it on a computer.", AdminLists.stateWords(receiver("state" to null)))
    }

    @Test
    fun al9TheNumber() {
        assertEquals("Number ending 4321", AdminLists.numberEnding("+919876504321"))
        assertEquals("No number", AdminLists.numberEnding("+91"))
        assertEquals("No number", AdminLists.numberEnding(null))
        assertFalse(AdminLists.numberEnding("+919876504321").contains("98765"))
    }

    @Test
    fun al10TheTestButton() {
        assertTrue(AdminLists.canTest(receiver("state" to "Waiting for its test message")))
        assertFalse(AdminLists.canTest(receiver()))
        assertFalse(AdminLists.canTest(receiver("state" to "Waiting for its test message", "enabled" to false)))
        assertFalse(AdminLists.canTest(receiver("state" to "Silent")))
    }

    @Test
    fun al11TheHeader() {
        val two = AdminLists.receivers(listOf(receiverRow(), receiverRow("name" to "NCR-2"), receiverRow("name" to "NCR-3", "enabled" to false)), "5")!!
        assertEquals("2 of 5 receiver phones are in use.", AdminLists.header(two))
        assertEquals("1 of 5 receiver phone is in use.", AdminLists.header(AdminLists.receivers(listOf(receiverRow()), "5")!!))
        assertEquals("1 receiver phone is in use.", AdminLists.header(AdminLists.receivers(listOf(receiverRow()), "0")!!))
        assertEquals(AdminLists.NOBODY_CAN_VERIFY, AdminLists.header(AdminLists.receivers(listOf(receiverRow("state" to "testing")), "5")!!))
        assertEquals(AdminLists.NOBODY_CAN_VERIFY, AdminLists.header(AdminLists.receivers(emptyList<Any>(), "5")!!))
    }

    @Test
    fun al12TheTestMessage() {
        assertEquals(TestMessage("+919876504321", "VERIFY ab12 cd34"), AdminLists.testMessage(mapOf("to" to "+919876504321", "text" to "VERIFY ab12 cd34")))
        assertNull(AdminLists.testMessage(mapOf("text" to "VERIFY X")))
        assertNull(AdminLists.testMessage(mapOf("to" to "+91 98765 04321", "text" to "VERIFY X")))
        assertNull(AdminLists.testMessage(mapOf("to" to "+919876504321", "text" to " ")))
    }

    @Test
    fun al13ListRefusals() {
        fun refused(status: Int, code: String?) = AdminLists.listProblem(Reply.Answer(status, fields = mapOf("code" to code)))
        assertEquals("Number checks are not switched on.", refused(417, "not_available"))
        assertEquals("Open this on your key phone.", refused(417, "phone_only"))
        assertEquals("Only the admin sees this list.", refused(403, "not_allowed"))
        assertEquals(Why.SIGNED_OUT.sentence, refused(401, null))
        assertEquals(Why.NO_CONNECTION.sentence, AdminLists.listProblem(Reply.NoConnection("offline")))
        assertEquals(Why.SERVER_FAILED.sentence, refused(500, null))
        assertNull(AdminLists.listProblem(Reply.Answer(200)))
    }

    @Test
    fun al14ReceiverRefusals() {
        assertEquals("Only the admin sets up receivers.", AdminLists.testRefusal("not_allowed"))
        assertEquals("This receiver is gone or switched off. Read the list again.", AdminLists.testRefusal("not_found"))
        assertEquals("This receiver is already in use. Read the list again.", AdminLists.testRefusal("receiver_confirmed"))
        assertNull(AdminLists.testRefusal("something_new"))
    }
}
