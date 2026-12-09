package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in [SheetReview] (b72), with made-up data. */
class SheetReviewTest {
    private fun row(name: String, mine: Any? = true, revision: Any? = 2, extra: Map<String, Any?> = emptyMap()) = mapOf(
        "name" to name, "employee_name" to "Worker $name", "attendance_date" to "2026-12-01", "shift" to "SHIFT-DAY",
        "attendance_status" to "Present", "revision" to revision, "can_review" to mine,
    ) + extra

    private val rows = SheetReview.rows(listOf(row("A"), row("B", revision = "5"), row("C", mine = false), row("D", revision = null)))!!
    private fun trace() = Trace("", "", 0, emptyList())

    @Test
    fun s1_rowsAreReadAndADamagedRowMakesTheSheetUnreadable() {
        assertEquals(listOf("A", "B", "C", "D"), rows.map { it.name })
        assertEquals(5, rows[1].revision)
        val odd = SheetReview.rows(listOf(row("E", extra = mapOf("verification_flagged" to 1, "face_chosen_by" to "by_hand", "captured_by_removed" to true, "other_team_mark" to "1"))))!!
        assertEquals(listOf("Flagged by the engineer.", "Marked by hand, not by face.", "Marked by someone who no longer marks here.", Attendance.OTHER_TEAM), odd.single().cautions)
        assertNull(SheetReview.rows(listOf(row("A"), mapOf("name" to "B"))))
        assertNull(SheetReview.rows(listOf("not a row")))
        assertNull(SheetReview.rows(null))
        assertEquals(emptyList<SheetReview.Row>(), SheetReview.rows(emptyList<Any>()))
    }

    @Test
    fun s2_rowsIMayNotDecideOrWithoutARevisionAreNeverCountedOrSent() {
        assertEquals(listOf("A", "B"), SheetReview.mine(rows).map { it.name })
        assertEquals(listOf("A", "B"), SheetReview.mine(rows + rows.first()).map { it.name })
        assertEquals(SheetReview.MOST, SheetReview.mine(List(250) { rows[0].copy(name = "N$it") }).size)
        assertEquals("Approve 2 attendance entries: Site A", SheetReview.question(2, "Site A"))
        assertEquals("Approve 1 attendance entry: Site A", SheetReview.question(1, "Site A"))
    }

    @Test
    fun s3_theCallNamesEachEntryWithItsRevision() {
        val args = SheetReview.args(SheetReview.mine(rows), "req-0000000000000001")
        assertEquals("""[{"name":"A","revision":2},{"name":"B","revision":5}]""", args["names"])
        assertEquals("Approve", args["decision"])
        assertEquals("req-0000000000000001", args["request_id"])
        assertFalse("remarks" in args)
    }

    @Test
    fun s4_theSameSheetHasTheSameKeyAndAnyChangeAnother() {
        val mine = SheetReview.mine(rows)
        assertEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.reversed()))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", listOf(mine[0], mine[1].copy(revision = 6))))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.take(1)))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-B", mine))
    }

    @Test
    fun s5_allDone() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done"), mapOf("name" to "B", "ok" to true, "code" to "done")))!!
        assertTrue(got.all { it.done })
        assertEquals("2 approved.", SheetReview.summary(got))
    }

    @Test
    fun s6_partial() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done"), mapOf("name" to "B", "ok" to false, "code" to "refused", "rule" to "not_ready")))!!
        assertEquals(listOf(true, false), got.map { it.done })
        assertEquals("1 approved. 1 not approved: see why below.", SheetReview.summary(got))
        assertEquals("This is not ready for a decision yet. Nothing was decided.", got[1].sentence)
        assertEquals("Nothing was approved.", SheetReview.summary(emptyList()))
    }

    @Test
    fun s7_everyRefusalCodeAndRuleHasItsOwnWordsAndTheSentenceDecidesNothing() {
        val words = mapOf(
            ("changed" to "changed") to "This changed after you opened it. Nothing was decided. Look at it again.",
            ("changed" to null) to "This changed after you opened it. Nothing was decided. Look at it again.",
            ("not_allowed" to null) to "You may not decide this one. Nothing was decided.",
            ("not_allowed" to "not_approver") to "You are not an approver of this site. Nothing was decided.",
            ("not_allowed" to "own_record") to "You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.",
            ("refused" to "own_record") to "You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.",
            ("refused" to "not_ready") to "This is not ready for a decision yet. Nothing was decided.",
            ("refused" to "attendance_exists") to "HR attendance for this worker, day and shift already exists. Nothing was decided or overwritten. Ask HR.",
            ("refused" to "not_found") to "This could not be found. It may be gone. Nothing was decided.",
            ("refused" to "employee_inactive") to "This worker is no longer active. Nothing was decided.",
            ("refused" to "remarks_too_long") to "The remark is too long: at most 2,000 characters.",
            ("refused" to "return_off") to "The server does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "decision_unknown") to "The server does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "something_new") to "The server's own sentence.",
            ("refused" to "refused") to "The server's own sentence.",
            ("refused" to null) to "The server's own sentence.",
        )
        for ((codes, sentence) in words) assertEquals("$codes", sentence, SheetReview.entrySentence(codes.first, codes.second, "The server's own sentence."))
        assertEquals("The server did not accept this one, and gave no reason.", SheetReview.entrySentence("refused", null, null))
        // `ok` and `code` decide; the sentence never does.
        val odd = SheetReview.results(listOf(mapOf("name" to "A", "ok" to false, "code" to "done", "error" to "Approved."), mapOf("name" to "B", "ok" to true, "code" to "refused", "error" to "Approved.")))!!
        assertEquals(listOf(false, false), odd.map { it.done })
        assertNull(SheetReview.results(listOf(mapOf("name" to "A"))))
    }

    @Test
    fun s8_noConnectionALostAnswerAndARefusalAtTheTopClaimNothing() {
        val none = SheetReview.whole(SaveResult(Outcome.NO_CONNECTION, "No connection. Nothing was sent. Try again when you have signal.", trace()), null)
        assertFalse(none.done)
        assertEquals("No connection. Nothing was sent. Try again when you have signal.", none.sentence)
        val lost = SheetReview.whole(SaveResult(Outcome.SERVER_FAILED, NO_ANSWER, trace()), null)
        assertTrue(lost.keepId)
        assertTrue(SheetReview.whole(SaveResult(Outcome.REFUSED, "x", trace()), "in_progress").keepId)
        val top = SheetReview.whole(SaveResult(Outcome.REFUSED, "Select between 1 and 200 records.", trace()), "selection_size")
        assertFalse(top.done || top.keepId)
        assertEquals(OtherApprovals.CHECK_IN_FIRST, SheetReview.whole(SaveResult(Outcome.REFUSED, "x", trace()), "no_check_in").sentence)
    }

    @Test
    fun s9_aListThatCannotBeReadClaimsNothing() {
        assertNull(SheetReview.results(null))
        assertNull(SheetReview.results("[]"))
        assertNull(SheetReview.results(listOf("x")))
        assertTrue(SheetReview.UNREADABLE.contains("cannot tell"))
    }
}
