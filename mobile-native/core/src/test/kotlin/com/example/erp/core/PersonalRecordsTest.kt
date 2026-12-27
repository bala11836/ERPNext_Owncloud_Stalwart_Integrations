package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in PersonalRecords.kt (OR rows). */
class PersonalRecordsTest {
    private val asked: Map<String, Any?> = mapOf(
        "name" to "PDC-1", "kind" to "record", "state" to "Waiting", "administrator" to "admin@example.com", "administrator_name" to "Meena",
        "reason" to "Bank asks for the slip", "record_type" to "Salary Slip", "record_name" to "SAL-0001", "whose" to "Ravi", "creation" to "2026-12-27 10:42:07.123456",
    )
    private val running = asked + mapOf("name" to "PDC-2", "state" to "Open", "ends_at" to "2026-12-27 11:30:00")

    private fun read(vararg rows: Map<String, Any?>, minutes: String? = null) = PersonalRecords.read(rows.toList(), emptyList<Any>(), minutes)!!
    private fun one(vararg change: Pair<String, Any?>) = read(asked + change).waiting.single()
    private val trace = Tracer().start("one-record-request-1", "a")
    private fun answer(outcome: Outcome, vararg fields: Pair<String, String?>) = SaveResult(outcome, "The app's words.", trace, mapOf(*fields))

    @Test
    fun or1_onlyRecordsAndNothingGuessed() {
        val all = PersonalRecords.read(listOf(asked), listOf(running, running + mapOf("name" to "PDC-3", "kind" to "window")), null)!!
        assertEquals(listOf("PDC-1"), all.waiting.map { it.name })
        assertEquals("a window stays on the computer", listOf("PDC-2"), all.open.map { it.name })
        for (bad in listOf("name" to null, "name" to " ", "kind" to "window", "kind" to null, "state" to "Open", "state" to "Later", "state" to null, "record_type" to null, "record_name" to "", "reason" to " ", "reason" to null)) {
            assertEquals("$bad", emptyList<RecordRequest>(), read(asked + bad).waiting)
        }
        assertEquals("a row that is no row", emptyList<RecordRequest>(), PersonalRecords.read(listOf("x", null), emptyList<Any>(), null)!!.waiting)
        assertEquals("an open one can be ended without its reason", 1, PersonalRecords.read(emptyList<Any>(), listOf(running - "reason"), null)!!.open.size)
        assertNull(PersonalRecords.read(null, emptyList<Any>(), null))
        assertNull(PersonalRecords.read(emptyList<Any>(), "x", null))
    }

    @Test
    fun or2_whoseRecordIsSaidOrThatItIsNotShown() {
        assertEquals("This record is about Ravi.", PersonalRecords.about(one()))
        assertEquals("About Ravi. Asked on 27-Dec-26 at 10:42.", PersonalRecords.rowText(one()))
        assertEquals("Let Meena read Salary Slip SAL-0001, about Ravi. Reason: Bank asks for the slip", PersonalRecords.signs(one(), yes = true))
        assertEquals("Do not let Meena read Salary Slip SAL-0001, about Ravi", PersonalRecords.signs(one(), yes = false))
        val without = listOf(read(asked - "whose").waiting.single()) + listOf(null, " ", 7, "ravi@example.com", "\u202E\u200B").map { one("whose" to it) }
        for (row in without) {
            assertNull(row.whose)
            assertEquals("This record is about several people, or the name is not shown.", PersonalRecords.about(row))
            assertEquals("Asked on 27-Dec-26 at 10:42.", PersonalRecords.rowText(row))
            assertEquals("Let Meena read Salary Slip SAL-0001, name not shown. Reason: Bank asks for the slip", PersonalRecords.signs(row, yes = true))
            assertEquals("Do not let Meena read Salary Slip SAL-0001, name not shown", PersonalRecords.signs(row, yes = false))
        }
        assertEquals("cleaned as other names", "Ravi Kumar", one("whose" to "Ravi\n\u202E\u0007Kumar").whose)
    }

    @Test
    fun or3_theSignInNameIsNeverShown() {
        assertEquals("Meena asks. Salary Slip SAL-0001", PersonalRecords.rowTitle(one()))
        for (row in listOf(one("administrator_name" to "admin@example.com"), one("administrator_name" to null), one("administrator_name" to 7))) {
            val said = listOf(
                PersonalRecords.rowTitle(row), PersonalRecords.question(row), PersonalRecords.yes(row), PersonalRecords.signs(row, true), PersonalRecords.signs(row, false),
                PersonalRecords.openText(row), PersonalRecords.endQuestion(row),
            )
            for (words in said) assertTrue(words, "admin" in words && "@" !in words)
            assertEquals("Yes, let an admin read it", PersonalRecords.yes(row))
            assertEquals("Do not let an admin read Salary Slip SAL-0001, about Ravi", PersonalRecords.signs(row, false))
        }
    }

    @Test
    fun or4_timesWithABlankOrAT() {
        val at = LocalDateTime.of(2026, 12, 27, 11, 30, 5)
        for (text in listOf("2026-12-27 11:30:05", "2026-12-27T11:30:05", "2026-12-27T11:30:05.123456", " 2026-12-27 11:30:05.1 ")) assertEquals(text, at, PersonalRecords.time(text))
        for (text in listOf(null, "", " ", "later", "2026-12-27")) assertNull("$text", PersonalRecords.time(text))
        val open = PersonalRecords.read(emptyList<Any>(), listOf(running, running - "ends_at"), null)!!.open
        assertEquals("Meena can read it until 11:30.", PersonalRecords.openText(open[0]))
        assertEquals("Meena can read it now.", PersonalRecords.openText(open[1]))
        assertEquals("About Ravi.", PersonalRecords.rowText(one("creation" to null)))
    }

    @Test
    fun or5_theMinutesOnlyWhenTheyAreSane() {
        assertEquals("Read only, and only this one record. It ends by itself after 60 minutes.", PersonalRecords.limits(read(asked, minutes = "60").minutes))
        assertEquals(5, read(asked, minutes = "5").minutes)
        for (bad in listOf(null, "", "4", "61", "-60", "0", "30.5", "soon")) {
            assertNull("$bad", read(asked, minutes = bad).minutes)
            assertEquals("Read only, and only this one record. It ends by itself.", PersonalRecords.limits(read(asked, minutes = bad).minutes))
        }
    }

    @Test
    fun or6_theArgumentsAndNoHoldBack() {
        assertEquals(mapOf("case" to "PDC-1", "approve" to "1"), PersonalRecords.args(one(), yes = true))
        assertEquals(mapOf("case" to "PDC-1", "approve" to "0"), PersonalRecords.args(one(), yes = false))
        assertEquals(mapOf("case" to "PDC-1"), PersonalRecords.endArgs(one()))
        assertEquals("each answer its own request ID", 3, setOf(PersonalRecords.key(one(), true), PersonalRecords.key(one(), false), PersonalRecords.endKey(one())).size)
    }

    @Test
    fun or7_aRefusalInWordsNeverACode() {
        val bare = mapOf(
            "hr_head_only" to "Only the HR Head can answer this. Nothing was changed.",
            "own_request" to "You cannot answer your own request. Nothing was changed.",
            "owner_only" to "Only the owner can do this. Nothing was changed.",
            "no_hr_head" to "There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.",
            "phone_only" to "Do this in the phone app, with your fingerprint. Nothing was changed.",
            "phone_not_confirmed" to "Your phone is not set up for this yet. Nothing was changed.",
            "case_closed" to "This request has already ended. Nothing was changed.",
            "case_unknown" to "This request is not there any more. Nothing was changed.",
            "record_not_found" to "This request is not there any more. Nothing was changed.",
            "administrator_unknown" to "The person who asked can no longer sign in. Nothing was changed.",
            "administrator_no_approval" to "An admin cannot answer this. Nothing was changed.",
            "hold_not_ready" to "This could not be done. Nothing was changed.",
            "server_only" to "This could not be done. Nothing was changed.",
            "a_new_code" to "This could not be done. Nothing was changed.",
            "no_check_in" to "Check in for today first, then do this.",
        )
        for ((code, words) in bare) assertEquals(code, words, PersonalRecords.refusal(code, code))
        for (code in bare.keys + setOf("signature_needed", "signature_invalid", "signature_mismatch", "signature_expired", "decision_too_old", "stale_decision", "away_today", "key_suspended", "signin_service_error", "request_id_used")) {
            for (said in listOf(null, code, " $code ")) PersonalRecords.refusal(code, said).let { assertTrue("$code: $it", '_' !in it && ' ' in it && "null" !in it) }
        }
        // An agreed text comes from the server, so its words count.
        for (code in listOf("hr_head_only", "own_request", "owner_only", "phone_only", "signature_expired", "server_only")) assertEquals(code, "The server's own words.", PersonalRecords.refusal(code, "The server's own words."))
        assertEquals("a code nobody knows: never the server's text for it", PersonalRecords.NOT_DONE, PersonalRecords.refusal("a_new_code", "Something else."))
        assertEquals("no code: the words there are", "You are signed out.", PersonalRecords.refusal(null, "You are signed out."))
        assertEquals(PersonalRecords.NOT_DONE, PersonalRecords.refusal(null, "case_closed"))
        for (code in listOf("hr_head_only", "own_request", "owner_only", "case_closed", "case_unknown", "decision_too_old")) assertTrue(code, PersonalRecords.leaves(code))
        for (code in listOf(null, "no_check_in", "signature_invalid", "phone_only")) assertFalse("$code", PersonalRecords.leaves(code))
    }

    @Test
    fun or8_theAnswer() {
        fun said(vararg fields: Pair<String, String?>) = PersonalRecords.result(one(), mapOf(*fields))
        assertEquals(true to "Done. Meena can read this record until 11:30.", said("code" to "done", "state" to "Open", "until" to "2026-12-27T11:30:00.123456"))
        assertEquals(true to "Done. Meena cannot read this record.", said("code" to "done", "state" to "Refused"))
        for (bad in listOf(said("code" to "done", "state" to "Open"), said("code" to "done"), said("state" to "Refused"), said())) assertEquals(false to "The answer could not be read. Read the list again.", bad)
    }

    @Test
    fun or9_theEnd() {
        assertEquals(NotMeSaid(true, "Ended. Meena can no longer read this record."), PersonalRecords.ended(one(), answer(Outcome.SAVED, "code" to "done", "state" to "Ended"), null))
        val again = NotMeSaid(false, "No answer yet. The app asks again by itself.", again = true)
        assertEquals(again, PersonalRecords.ended(one(), answer(Outcome.NO_CONNECTION), null))
        assertEquals("still open", again, PersonalRecords.ended(one(), answer(Outcome.SAVED, "code" to "done", "state" to "Open"), null))
        assertEquals(NotMeSaid(false, PersonalRecords.GONE), PersonalRecords.ended(one(), answer(Outcome.NOT_ALLOWED), "case_unknown"))
        assertEquals(NotMeSaid(false, "The app's words."), PersonalRecords.ended(one(), answer(Outcome.NOT_SIGNED_IN), null))
    }

    @Test
    fun or10_signedAndNeverKept() {
        assertTrue(SignedDecision.signs(PersonalRecords.DECIDE))
        assertFalse("only its open page sends it again", SignedDecision.resends(PersonalRecords.DECIDE))
        for (method in listOf(PersonalRecords.LIST, PersonalRecords.END)) assertFalse("$method only reads, or only takes away", SignedDecision.signs(method))
        assertEquals(listOf("C71", "C72"), Outbox.ROUTES.filter { it.method in setOf(PersonalRecords.DECIDE, PersonalRecords.END) }.map { it.row })
        for (method in listOf(PersonalRecords.LIST, PersonalRecords.DECIDE, PersonalRecords.END)) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }
}
