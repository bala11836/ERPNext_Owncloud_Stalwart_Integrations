package com.example.erp.core

import java.math.BigDecimal
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in ApprovalDocument.kt (D rows). Answers shaped like P238's `approval_document`. */
class ApprovalDocumentTest {
    private fun field(field: String, label: String, type: String, value: Any?) = mapOf("field" to field, "label" to label, "type" to type, "value" to value)

    private fun doc(vararg changes: Pair<String, Any?>): Map<String, Any?> = linkedMapOf<String, Any?>(
        "doctype" to "Purchase Order", "name" to "PUR-ORD-0001", "title" to "Cement", "state" to "Pending", "docstatus" to 1,
        "version" to "2026-12-01 09:00:00.000001", "amount" to "150000.00", "currency" to "INR", "money" to true, "amended_from" to null,
        "fields" to listOf(
            field("supplier", "Supplier", "Link", "Supplier A"), field("grand_total", "Grand Total", "Currency", "150000.00"),
            field("base_grand_total", "Grand Total (Company Currency)", "Currency", "150000.00"), field("total_qty", "Total Quantity", "Float", "100.000"),
            field("bill_no", "Bill No", "Data", "00123"), field("is_return", "Is Return", "Check", false), field("pages", "Pages", "Int", 3),
        ),
        "tables" to listOf(
            mapOf(
                "field" to "items", "label" to "Items", "type" to "Table", "more" to false,
                "columns" to listOf(mapOf("field" to "item_code", "label" to "Item Code", "type" to "Link"), mapOf("field" to "item_name", "label" to "Item Name", "type" to "Data"),
                    mapOf("field" to "qty", "label" to "Quantity", "type" to "Float"), mapOf("field" to "rate", "label" to "Rate", "type" to "Currency"),
                    mapOf("field" to "amount", "label" to "Amount", "type" to "Currency")),
                "rows" to listOf(mapOf("item_code" to "CEM-01", "item_name" to "Cement 50 kg", "qty" to "100.000", "rate" to "1500.50", "amount" to "150050.00"), mapOf("qty" to "1.000")),
            ),
            mapOf(
                "field" to "taxes", "label" to "Taxes", "type" to "Table", "more" to true,
                "columns" to listOf(mapOf("field" to "account_head", "label" to "Account Head", "type" to "Link"), mapOf("field" to "rate", "label" to "Rate", "type" to "Percent"),
                    mapOf("field" to "tax_amount", "label" to "Tax Amount", "type" to "Currency")),
                "rows" to listOf(mapOf("account_head" to "GST - A", "rate" to "18.00", "tax_amount" to "27009.00")),
            ),
        ),
        "attachments" to listOf(
            mapOf("name" to "f1", "file_name" to "bill.pdf", "file_url" to "/private/files/bill.pdf", "size" to 840000, "private" to true),
            mapOf("name" to "f2", "file_name" to "photo.JPG", "file_url" to "/files/photo.JPG", "size" to 2400000, "private" to false),
            mapOf("name" to "f3", "file_name" to "nofile.pdf", "file_url" to null, "size" to 10, "private" to false),
            mapOf("name" to "f4", "file_name" to "link.pdf", "file_url" to "x.pdf", "size" to 10, "private" to false),
            mapOf("name" to "f5", "file_name" to "rates.xlsx", "file_url" to "/files/rates.xlsx", "size" to 10, "private" to false),
        ),
    ).apply { putAll(changes) }

    private fun read(vararg changes: Pair<String, Any?>) = ApprovalDocument.document(doc(*changes), "Purchase Order", "PUR-ORD-0001")!!

    private fun result(outcome: Outcome, sentence: String = "x", vararg fields: Pair<String, String?>) = SaveResult(outcome, sentence, Trace("t", "a", 0L, emptyList()), mapOf(*fields))

    @Test
    fun d1_eachFieldInTheServersOrderByItsLabel() {
        val lines = read().lines.map { "${it.label}: ${it.value}" }
        assertEquals(
            listOf("Supplier: Supplier A", "Grand Total: 1,50,000.00", "Grand Total (Company Currency): 1,50,000.00", "Total Quantity: 100.000", "Bill No: 00123", "Is Return: No", "Pages: 3"),
            lines,
        )
    }

    @Test
    fun d2_eachTableLineByLineEachRowNamed() {
        val (items, taxes) = read().tables
        assertEquals("Items", items.label)
        assertFalse(items.more)
        assertEquals("Cement 50 kg", items.rows[0].name)
        assertEquals(listOf("Item Code: CEM-01", "Quantity: 100.000", "Rate: 1,500.50", "Amount: 1,50,050.00"), items.rows[0].lines.map { "${it.label}: ${it.value}" })
        assertEquals("Line 2", items.rows[1].name)
        assertEquals("GST - A", taxes.rows[0].name)
        assertEquals(listOf("Rate: 18.00%", "Tax Amount: 27,009.00"), taxes.rows[0].lines.map { "${it.label}: ${it.value}" })
        assertTrue("more than 500 lines: said", taxes.more)
    }

    @Test
    fun d3_numbersExactlyByTheirTypeNeverRounded() {
        fun one(type: String, value: Any?) = read("fields" to listOf(field("x", "X", type, value))).lines.singleOrNull()?.value
        assertEquals("12,34,56,789.123456789", one("Currency", "123456789.123456789"))
        assertEquals("-500.00", one("Currency", "-500.00"))
        assertEquals("0.00", one("Currency", "0.00"))
        assertEquals("1,500", one("Currency", "1500"))
        assertEquals("83.2500", one("Float", "83.2500"))
        assertEquals("12.5%", one("Percent", "12.5"))
        assertEquals("Yes", one("Check", true))
        // A number that is not exact decimal text, a float where text belongs: the whole document is unreadable.
        for ((type, bad) in listOf("Currency" to 1500.5, "Currency" to "1,500", "Currency" to "1e5", "Check" to "maybe", "Int" to "3.5")) {
            assertNull("$type $bad", ApprovalDocument.document(doc("fields" to listOf(field("x", "X", type, bad))), "Purchase Order", "PUR-ORD-0001"))
        }
    }

    @Test
    fun d4_theHeaderItsAmountAndStage() {
        val d = read()
        assertEquals("₹1,50,000.00", ApprovalDocument.amountLine(d))
        assertEquals("Submitted · Pending", ApprovalDocument.stage(d))
        assertEquals("USD 1,250.505", ApprovalDocument.amountLine(read("amount" to "1250.505", "currency" to "USD")))
        assertEquals("Cancelled", ApprovalDocument.stage(read("docstatus" to 2, "state" to null)))
        assertEquals("PUR-ORD-0001", read("amended_from" to "PUR-ORD-0001").amendedFrom)
        // A money document whose amount did not come: the last guard's words, never 0.
        assertEquals(ApprovalDocument.AMOUNT_MISSING, ApprovalDocument.amountLine(read("amount" to null)))
        assertNull(ApprovalDocument.amountLine(read("amount" to null, "money" to false)))
        assertEquals(BigDecimal("150000.00"), d.amount)
    }

    @Test
    fun d5_markupAndHiddenCharactersGoLongTextIsCut() {
        assertEquals("Deliver to Site A & B", ApprovalDocument.text("<div><b>Deliver</b> to&nbsp;Site A &amp; B</div>"))
        assertEquals("invoice fdp.exe", ApprovalDocument.text("invoice‮fdp.exe"))
        val long = ApprovalDocument.text("word ".repeat(400))!!
        assertEquals(ApprovalDocument.VALUE_MAX + 1, long.length)
        assertTrue(long.endsWith("…"))
        assertNull(ApprovalDocument.text("<p> </p>"))
        assertNull(ApprovalDocument.text(5))
        assertEquals(DocLine("Supplier", "Supplier A"), read("fields" to listOf(field("s", "<b>Supplier</b>", "Data", "Supplier\u200BA"))).lines.single())
    }

    @Test
    fun d6_anotherDocumentOrADamagedPartIsUnreadable() {
        fun none(vararg changes: Pair<String, Any?>) = assertNull(changes.joinToString(), ApprovalDocument.document(doc(*changes), "Purchase Order", "PUR-ORD-0001"))
        none("name" to "PUR-ORD-0002")
        none("doctype" to "Payment Entry")
        none("version" to null)
        none("docstatus" to 5)
        none("amount" to "12x")
        none("fields" to "x")
        none("tables" to listOf(mapOf("label" to "Items", "columns" to listOf("x"), "rows" to emptyList<Any>())))
        none("attachments" to listOf(mapOf("file_name" to "a.pdf", "size" to "big")))
        assertNull(ApprovalDocument.document(emptyMap(), "Purchase Order", "PUR-ORD-0001"))
    }

    @Test
    fun d7_attachmentsByNameAndSize() {
        val files = read().files
        assertEquals(listOf("bill.pdf · 840 KB", "photo.JPG · 2.4 MB", "nofile.pdf · 1 KB", "link.pdf · 1 KB", "rates.xlsx · 1 KB"), files.map(ApprovalDocument::fileLine))
        assertNull(ApprovalDocument.notOpened(files[0]))
        assertNull(ApprovalDocument.notOpened(files[1]))
        assertEquals(ApprovalDocument.NO_ADDRESS, ApprovalDocument.notOpened(files[2]))
        // Only a path on the company system: never an address elsewhere.
        assertEquals(ApprovalDocument.NO_ADDRESS, ApprovalDocument.notOpened(files[3]))
        assertEquals(mapOf("file_url" to "/private/files/bill.pdf"), ApprovalDocument.fetchArgs(files[0]))
        assertEquals(emptyList<DocFile>(), read("attachments" to emptyList<Any>()).files)
    }

    @Test
    fun d8_picturesAndPdfOpenOtherKindsAreNamed() {
        assertEquals(DriveView.PDF, ApprovalDocument.view("a.PDF"))
        assertEquals(DriveView.PICTURE, ApprovalDocument.view("a.webp"))
        assertEquals(ApprovalDocument.NOT_SHOWN, ApprovalDocument.notOpened(read().files[4]))
        assertEquals(ApprovalDocument.NOT_SHOWN, ApprovalDocument.notOpened(DocFile("setup.apk", "/files/setup.apk", 10, ApprovalDocument.view("setup.apk"))))
    }

    @Test
    fun d9_aCorrectedCopyOnlyOfACancelledDocumentWithAReason() {
        assertFalse(ApprovalDocument.amendable(read()))
        assertFalse(ApprovalDocument.amendable(read("docstatus" to 0)))
        val cancelled = read("docstatus" to 2)
        assertTrue(ApprovalDocument.amendable(cancelled))
        assertFalse("a money document without its amount", ApprovalDocument.amendable(read("docstatus" to 2, "amount" to null)))
        assertEquals(ApprovalDocument.REASON_SHORT, ApprovalDocument.reasonProblem("  ab  c "))
        assertNull(ApprovalDocument.reasonProblem("wrong rate"))
        val a = ApprovalDocument.amendment(cancelled, "  wrong rate  ")
        assertEquals(Amendment("Purchase Order", "PUR-ORD-0001", "2026-12-01 09:00:00.000001", "wrong rate"), a)
        assertEquals(500, ApprovalDocument.amendment(cancelled, "x".repeat(900)).reason.length)
        assertEquals(mapOf("doctype" to "Purchase Order", "name" to "PUR-ORD-0001", "version" to a.version, "reason" to "wrong rate", "request_id" to "r1"), ApprovalDocument.amendArgs(a, "r1"))
        assertEquals("Make a corrected copy of PUR-ORD-0001: Cement. Reason: wrong rate", ApprovalDocument.question(cancelled, "wrong\nrate"))
        assertTrue(ApprovalDocument.AMEND in SignedDecision.METHODS)
        assertEquals(SendClass.NEVER, Outbox.classOf(ApprovalDocument.AMEND))
        assertTrue("b584ec7f6d4e" in SignIn.KNOWN_CONTRACTS)
    }

    @Test
    fun d10_everyAnswerInPlainWords() {
        val done = ApprovalDocument.said(result(Outcome.SAVED, "ok", "code" to "done", "name" to "PUR-ORD-0001-1", "amended_from" to "PUR-ORD-0001"), null, null)
        assertTrue(done.done)
        assertEquals("Done: the corrected copy PUR-ORD-0001-1 is made as a draft. The sender checks it and sends it for approval again.", done.sentence)
        assertTrue(ApprovalDocument.said(result(Outcome.STORED_DIFFERENTLY, "ok", "code" to "done", "name" to "PUR-ORD-0001-1", "repeated" to "true"), null, null).done)
        // A 200 that cannot be read: it may have been made; the same request again.
        assertTrue(ApprovalDocument.said(result(Outcome.SAVED, "ok"), null, null).keepId)
        assertEquals("A corrected copy was made already: PUR-ORD-0001-1. Nothing new was made.", ApprovalDocument.said(result(Outcome.REFUSED), "already_amended", "PUR-ORD-0001-1").sentence)
        assertTrue(ApprovalDocument.said(result(Outcome.REFUSED), "changed", null).lookAgain)
        assertTrue(ApprovalDocument.said(result(Outcome.REFUSED), "busy", null).keepId)
        for (code in listOf("not_cancelled", "amend_off", "not_allowed", "reason_needed", "version_needed", "request_id_needed", "request_id_mismatch", "no_workflow", "own_screen", "not_found", "phone_only", "no_check_in", "away_today", "key_suspended")) {
            val words = ApprovalDocument.said(result(Outcome.REFUSED, "x"), code, null)
            assertFalse(code, words.done || words.keepId)
            assertTrue(code, words.sentence.contains("Nothing") || words.sentence.contains("nothing"))
            assertFalse(code, words.sentence.contains("web"))
            assertFalse(code, words.sentence.contains("decided"))
        }
        assertEquals("ERPNext says no. Nothing was made.", ApprovalDocument.said(result(Outcome.REFUSED, "ERPNext says no."), "refused", null).sentence)
        assertTrue(ApprovalDocument.said(result(Outcome.NO_CONNECTION, "No connection."), null, null).keepId)
        assertFalse(ApprovalDocument.said(result(Outcome.NOT_SIGNED_IN, "x"), null, null).keepId)
        val kept = ApprovalDocument.said(SaveResult(Outcome.NO_CONNECTION, "Kept; it sends by itself.", Trace("t", "a", 0L, emptyList()), kept = true), null, null)
        assertTrue(kept.kept)
    }
}
