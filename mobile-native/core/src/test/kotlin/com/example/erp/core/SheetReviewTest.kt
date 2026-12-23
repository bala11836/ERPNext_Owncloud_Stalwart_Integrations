package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in [SheetReview] (b72), with made-up data. */
class SheetReviewTest {
    /** Every warning field present and plain: the row's warnings are known and none shows. */
    private val plain = SheetReview.WARNING_FIELDS.associateWith { null as Any? }

    private fun row(name: String, mine: Any? = true, revision: Any? = 2, extra: Map<String, Any?> = emptyMap(), warnings: Map<String, Any?> = plain) = mapOf(
        "name" to name, "employee_name" to "Worker $name", "site" to "SITE-A", "attendance_date" to "2026-12-01", "shift" to "SHIFT-DAY",
        "attendance_status" to "Present", "state" to "Submitted", "revision" to revision, "can_review" to mine,
    ) + warnings + extra

    private val rows = SheetReview.rows(listOf(row("A"), row("B", revision = "5"), row("C", mine = false), row("D", revision = null)))!!
    private fun trace() = Trace("", "", 0, emptyList())

    @Test
    fun s1_rowsAreReadAsTheEntryPageAndADamagedRowMakesTheSheetUnreadable() {
        assertEquals(listOf("A", "B", "C", "D"), rows.map { it.name })
        assertEquals(5, rows[1].revision)
        assertEquals("Worker A", rows[0].page.employeeName)
        assertNull(SheetReview.rows(listOf(row("A"), mapOf("name" to "B"))))
        assertNull(SheetReview.rows(listOf("not a row")))
        assertNull(SheetReview.rows(null))
        assertEquals(emptyList<SheetReview.Row>(), SheetReview.rows(emptyList<Any>()))
    }

    @Test
    fun s2_rowsIMayNotDecideOrWithoutARevisionAreNeverCountedOrSent() {
        assertEquals(listOf("A", "B"), SheetReview.mine(rows).map { it.name })
        assertEquals(listOf("A", "B"), SheetReview.mine(rows + rows.first()).map { it.name })
        assertEquals(SheetReview.MOST, SheetReview.mine(List(250) { rows[0].copy(page = rows[0].page.copy(name = "N$it")) }).size)
        assertEquals("Approve 2 attendance entries: Site A", SheetReview.question(2, "Site A"))
        assertEquals("Approve 1 attendance entry: Site A", SheetReview.question(1, "Site A"))
    }

    @Test
    fun s3_theCallNamesEachEntryWithItsRevision() {
        val args = SheetReview.args(SheetReview.mine(rows), "req-0000000000000001")
        assertEquals("""[{"name":"A","revision":2},{"name":"B","revision":5}]""", args["names"])
        assertTrue("SD11: the revision shown is in the signed body", "\\\"revision\\\":2" in SignedDecision.body(args))
        assertEquals("Approve", args["decision"])
        assertEquals("req-0000000000000001", args["request_id"])
        assertFalse("remarks" in args)
    }

    @Test
    fun s4_theSameSheetHasTheSameKeyAndAnyChangeAnother() {
        val mine = SheetReview.mine(rows)
        assertEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.reversed()))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", listOf(mine[0], mine[1].copy(page = mine[1].page.copy(revision = 6)))))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.take(1)))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-B", mine))
    }

    @Test
    fun s5_allDone() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done"), mapOf("name" to "B", "ok" to true, "code" to "done")), listOf("A", "B"))
        assertTrue(SheetReview.allDone(got))
        assertEquals("2 approved.", SheetReview.summary(got))
    }

    @Test
    fun s6_partial() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done"), mapOf("name" to "B", "ok" to false, "code" to "refused", "rule" to "not_ready")), listOf("A", "B"))
        assertEquals(listOf(true, false), got.map { it.done })
        assertFalse(SheetReview.allDone(got))
        assertEquals("1 approved. 1 not approved: see why below.", SheetReview.summary(got))
        assertEquals("This is not ready for a decision yet. Nothing was decided.", got[1].sentence)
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
            ("refused" to "return_off") to "The company system does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "decision_unknown") to "The company system does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "something_new") to "The server's own sentence.",
            ("refused" to "refused") to "The server's own sentence.",
            ("refused" to null) to "The server's own sentence.",
        )
        for ((codes, sentence) in words) assertEquals("$codes", sentence, SheetReview.entrySentence(codes.first, codes.second, "The server's own sentence."))
        assertEquals("The company system did not accept this one, and gave no reason.", SheetReview.entrySentence("refused", null, null))
        // `ok` and `code` decide; the sentence never does.
        val odd = SheetReview.results(listOf(mapOf("name" to "A", "ok" to false, "code" to "done", "error" to "Approved."), mapOf("name" to "B", "ok" to true, "code" to "refused", "error" to "Approved.")), listOf("A", "B"))
        assertEquals(listOf(false, false), odd.map { it.done })
        assertEquals(listOf(true, true), odd.map { it.told })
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
    fun s13_anEntryOutsideEveryZoneIsLeftForItsOwnPage() {
        // P215 (S8): `review_many` answers such an entry `skipped: true`, code `review_one_by_one` (the rule the same).
        val skipped = mapOf("name" to "A", "ok" to false, "error" to "Outside every zone", "code" to "review_one_by_one", "rule" to "review_one_by_one", "skipped" to true)
        val got = SheetReview.results(listOf(skipped, mapOf("name" to "B", "ok" to true, "code" to "done")), listOf("A", "B"))
        // P332: no `warnings` named (an older server): the plain words.
        assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true), got[0])
        assertTrue(got[1].done)
        assertFalse(SheetReview.allDone(got))
        assertEquals("1 approved. 1 to approve on its own: open it below.", SheetReview.summary(got))
        // By the server's fields: `skipped` alone, or the code alone.
        assertTrue(SheetReview.results(listOf(skipped - "skipped"), listOf("A")).single().onItsOwn)
        // A bare `skipped` gets the plain words too.
        assertEquals(
            SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true),
            SheetReview.results(listOf(skipped + ("code" to "refused")), listOf("A")).single(),
        )
        assertEquals(SheetReview.ON_ITS_OWN_PLAIN, SheetReview.results(listOf(skipped - "skipped"), listOf("A")).single().sentence)
        val two = SheetReview.results(listOf(skipped, skipped + ("name" to "B")), listOf("A", "B"))
        assertEquals("2 to approve on their own: open each below.", SheetReview.summary(two))
        assertTrue("an older server never sends the field: warnings not known", "outside_zones" in SheetReview.WARNING_FIELDS)
    }

    @Test
    fun s13_theZoneWordsOnlyWhenTheServerNamesOutsideEveryZoneAlone() {
        // P332: the server keeps an entry out for any warning and names them in `warnings`; an older server sends none.
        val skipped = mapOf("name" to "A", "ok" to false, "error" to "x", "code" to "review_one_by_one", "rule" to "review_one_by_one", "skipped" to true)
        fun said(vararg warnings: String) = SheetReview.results(listOf(skipped + ("warnings" to warnings.toList())), listOf("A")).single()
        for (w in listOf(arrayOf("hand_photo_check"), arrayOf("outside_fence"), arrayOf("outside_fence", "outside_zones", "location_missing"), arrayOf("checkout_outside_fence"))) {
            assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true), said(*w))
        }
        // Outside every zone alone (the server sends `outside_fence` with it): today's zone words.
        assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN, onItsOwn = true), said("outside_fence", "outside_zones"))
        assertEquals(SheetReview.ON_ITS_OWN, said("outside_zones").sentence)
        assertEquals("an older server names none: the plain words", SheetReview.ON_ITS_OWN_PLAIN, SheetReview.results(listOf(skipped), listOf("A")).single().sentence)
    }

    @Test
    fun s14_aKnownServerWithoutZonesNeverSendsOutsideZones() {
        val row = SheetReview.WARNING_FIELDS.associateWith { null as Any? }.minus("outside_zones") +
            mapOf("name" to "A", "employee_name" to "Worker A", "site" to "SITE-A", "attendance_date" to "2026-12-11", "state" to "Pending")
        // Without S8 (a known older contract): Approve all keeps working.
        assertTrue(SheetReview.rows(listOf(row), zones = Zones.zonesServer("ca5cbfaaff58"))!!.single().warningsKnown)
        // A zones server, or an unknown one: the missing field is not known.
        assertFalse(SheetReview.rows(listOf(row), zones = Zones.zonesServer("5e492f859333"))!!.single().warningsKnown)
        assertFalse(SheetReview.rows(listOf(row), zones = Zones.zonesServer(null))!!.single().warningsKnown)
        assertFalse(SheetReview.rows(listOf(row))!!.single().warningsKnown)
        assertTrue(SheetReview.rows(listOf(row + ("outside_zones" to false)))!!.single().warningsKnown)
        val ok = Reply.Answer(200)
        assertTrue(SheetReview.read(ok, listOf(row), zones = false).rows!!.single().warningsKnown)
        assertFalse(SheetReview.read(ok, listOf(row)).rows!!.single().warningsKnown)
    }

    @Test
    fun s9_everySentEntryWithoutAResultCannotBeToldAndAnEmptyListIsNeverOk() {
        for (answer in listOf(null, "[]", emptyList<Any>(), listOf("x"), listOf(mapOf("name" to "A")))) {
            val got = SheetReview.results(answer, listOf("A", "B"))
            assertEquals("$answer", listOf(false, false), got.map { it.told })
            assertTrue(got.all { !it.done && it.sentence == SheetReview.NOT_TOLD })
            assertFalse(SheetReview.allDone(got))
            assertEquals("2 with no answer: the app cannot tell whether they were approved. Read the sheet again.", SheetReview.summary(got))
        }
        val some = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done"), mapOf("name" to "Z", "ok" to true, "code" to "done")), listOf("A", "B"))
        assertEquals(listOf("A", "B"), some.map { it.name })
        assertEquals("1 approved. 1 with no answer: the app cannot tell whether it was approved. Read the sheet again.", SheetReview.summary(some))
        assertFalse(SheetReview.allDone(emptyList()))
        assertEquals("Nothing was approved.", SheetReview.summary(emptyList()))
    }

    @Test
    fun s10_theWarningsAreTheEntryPagesOwnAndAMissingFieldIsNotKnown() {
        val odd = mapOf<String, Any?>("verification_flagged" to 1, "verification_remarks" to "Wrong helmet", "location_missing" to true,
            "face_chosen_by" to "by_hand", "hand_photo_check" to "Does not match", "other_team_mark" to "1", "outside_fence" to 1)
        val warned = SheetReview.rows(listOf(row("E", extra = odd)))!!.single()
        assertTrue(warned.warningsKnown)
        // b77: the exact list, in the entry page's order (this compared the code with itself before, so it could not fail).
        assertEquals(
            listOf("Flagged by the engineer: Wrong helmet", "No location was recorded.", "Marked by hand, not by face.", "The photo does not match the registered face.",
                Attendance.OTHER_TEAM, "Checked in outside the site."),
            SheetReview.warnings(warned, emptyList()),
        )
        assertTrue("Flagged by the engineer: Wrong helmet" in SheetReview.warnings(warned, emptyList()))
        assertTrue("No location was recorded." in SheetReview.warnings(warned, emptyList()))
        assertTrue("The photo does not match the registered face." in SheetReview.warnings(warned, emptyList()))
        assertTrue("Checked in outside the site." in SheetReview.warnings(warned, emptyList()))
        assertEquals(emptyList<String>(), SheetReview.warnings(rows[0], emptyList()))
        // What this repo's `approvals` sends today: several of the fields are missing, so the warnings are not known.
        val today = SheetReview.rows(listOf(row("F", warnings = mapOf("location_missing" to 0, "face_chosen_by" to null))))!!.single()
        assertFalse(today.warningsKnown)
        assertEquals(listOf(SheetReview.WARNINGS_NOT_KNOWN), SheetReview.warnings(today, emptyList()))
    }

    /** b77: every field in WARNING_FIELDS gives the entry page's warning by itself, and the list names no other field. */
    @Test
    fun s10_eachWarningFieldGivesItsOwnWarning() {
        val one = mapOf<String, Pair<Any, String>>(
            "verification_flagged" to (1 to "Flagged by the engineer: no remark."),
            "location_missing" to (1 to "No location was recorded."),
            "face_chosen_by" to ("picked" to "The name was picked after the face was not recognised."),
            "hand_photo_check" to ("Does not match" to "The photo does not match the registered face."),
            "captured_by_removed" to (1 to "Marked by someone who no longer marks here."),
            "other_team_mark" to (1 to Attendance.OTHER_TEAM),
            "outside_fence" to (1 to "Checked in outside the site."),
            "checkout_outside_fence" to (1 to "Checked out outside the site."),
            "outside_zones" to (1 to Attendance.OUTSIDE_ZONES),
        )
        assertEquals(one.keys, SheetReview.WARNING_FIELDS.toSet())
        assertEquals(one.size, SheetReview.WARNING_FIELDS.size)
        for ((field, value) in one) {
            val got = SheetReview.rows(listOf(row("E", extra = mapOf(field to value.first))))!!.single()
            assertTrue(field, got.warningsKnown)
            assertEquals(field, listOf(value.second), SheetReview.warnings(got, emptyList()))
            assertEquals(field, emptyList<SheetReview.Row>(), SheetReview.clean(listOf(got), emptyList()))
        }
    }

    @Test
    fun s11_eachReasonTheSheetWasNotReadHasItsOwnWords() {
        assertEquals(listOf("A"), SheetReview.read(Reply.Answer(200), listOf(row("A"))).rows?.map { it.name })
        assertEquals(SheetReview.Read(null, SheetReview.NO_CONNECTION, again = true), SheetReview.read(Reply.NoConnection("x"), null))
        assertEquals(SheetReview.Read(null, SheetReview.NO_CONNECTION, again = true), SheetReview.read(Reply.Answer(502), null))
        assertEquals(SheetReview.Read(null, SheetReview.NOT_ALLOWED), SheetReview.read(Reply.Answer(403), null))
        assertEquals(SheetReview.Read(null, SheetReview.NOT_GIVEN), SheetReview.read(Reply.Answer(417), null))
        assertEquals(SheetReview.Read(null, SheetReview.DAMAGED), SheetReview.read(Reply.Answer(200), listOf(mapOf("name" to "B"))))
        assertEquals(SheetReview.Read(null, SheetReview.DAMAGED), SheetReview.read(Reply.Answer(200), "not a list"))
        assertEquals(SheetReview.Read(null, UNSAFE), SheetReview.read(Reply.Unsafe("tls"), null))
    }

    @Test
    fun s12_warnedEntriesAreNeverInApproveAllAndAreDecidedOneByOne() {
        val forty = SheetReview.rows(List(40) { i ->
            when (i) {
                3 -> row("W$i", extra = mapOf("verification_flagged" to 1))
                17 -> row("W$i", extra = mapOf("location_missing" to 1))
                29 -> row("W$i", warnings = mapOf("location_missing" to 0)) // warnings not known
                else -> row("W$i")
            }
        })!!
        val clean = SheetReview.clean(forty, emptyList())
        assertEquals(37, clean.size)
        assertEquals(listOf("W3", "W17", "W29"), SheetReview.oneByOne(forty, emptyList()).map { it.name })
        assertTrue(clean.none { it.name in setOf("W3", "W17", "W29") })
        assertEquals(37, SheetReview.args(clean, "req-0000000000000001")["names"]!!.count { it == '{' })
        // Not mine: neither in the step nor one by one.
        assertEquals(emptyList<SheetReview.Row>(), SheetReview.oneByOne(rows.filter { it.name == "C" }, emptyList()))
        val allWarned = SheetReview.rows(listOf(row("X", warnings = emptyMap()), row("Y", extra = mapOf("other_team_mark" to 1))))!!
        assertEquals(emptyList<SheetReview.Row>(), SheetReview.clean(allWarned, emptyList()))
        assertEquals(2, SheetReview.oneByOne(allWarned, emptyList()).size)
    }

    /** S15 (R14): a full answer may not be the whole sheet: said in plain words, never a web pointer. */
    @Test
    fun s15_aFullAnswerSaysMoreMayWait() {
        assertTrue(SheetReview.mayHaveMore(SheetReview.rows(List(SheetReview.MOST) { row("E$it") })!!))
        assertFalse(SheetReview.mayHaveMore(SheetReview.rows(List(SheetReview.MOST - 1) { row("E$it") })!!))
        assertFalse(Regex("web|computer").containsMatchIn(SheetReview.MORE_WAIT))
    }

    /** P319 (Opus): the server answers a sheet 200 also when it left entries out: the outbox says how many were not changed (P315, the owner's words). */
    @Test
    fun s16_aKeptSheetIsToldByItsResultPerEntry() {
        val names = listOf("A", "B", "C").map { mapOf("name" to it, "revision" to 2) }
        fun done(name: String) = mapOf("name" to name, "ok" to true, "code" to "done")
        val skipped = mapOf("name" to "B", "ok" to false, "code" to "review_one_by_one", "skipped" to true)
        val refused = mapOf("name" to "C", "ok" to false, "code" to "changed")
        assertEquals(Told("r", "Approval sent.", ok = true), SheetReview.told("r", names, listOf(done("A"), done("B"), done("C"))))
        assertEquals(
            Told("r", "Sent. 2 workers were not changed. Read the sheet again.", ok = false),
            SheetReview.told("r", names, listOf(done("A"), skipped, refused)),
        )
        assertEquals(
            "Sent. 1 worker was not changed. Read the sheet again.",
            SheetReview.told("r", names.take(2), listOf(done("A"), skipped)).sentence,
        )
        // All refused: never "Approval sent.".
        assertEquals(
            Told("r", "Sent. 2 workers were not changed. Read the sheet again.", ok = false),
            SheetReview.told("r", names.drop(1), listOf(skipped, refused)),
        )
        // An entry with no result, no readable answer, or names that cannot be read: never said to be approved.
        for (answer in listOf(listOf(done("A"), done("B")), listOf(done("A"), skipped), emptyList<Any?>(), "not a list", null)) assertEquals(Told("r", SheetReview.SENT_NOT_KNOWN, ok = false), SheetReview.told("r", names, answer))
        assertEquals(SheetReview.SENT_NOT_KNOWN, SheetReview.told("r", null, listOf(done("A"))).sentence)
    }

    /** P319 (Opus): `request_status` keeps a sheet's first answer as the bare list. */
    @Test
    fun s17_theFirstAnswerOfALostSheetIsRead() {
        val results = listOf(mapOf("name" to "A", "ok" to true, "code" to "done"))
        fun found(answer: Any?, method: String = "review_many") = listOf(mapOf("what" to "record", "entry" to "A"), mapOf("what" to "call", "method" to method, "answer" to answer))
        assertEquals(results, SheetReview.firstAnswer(found(results)))
        assertEquals("under `results`, as the call answers", results, SheetReview.firstAnswer(found(mapOf("results" to results))))
        assertNull("another call", SheetReview.firstAnswer(found(results, "review")))
        assertNull("no answer yet", SheetReview.firstAnswer(found(null)))
        assertNull(SheetReview.firstAnswer("[]"))
        assertNull(SheetReview.firstAnswer(null))
    }
}
