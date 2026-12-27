package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Installed.kt (IN rows). */
class InstalledTest {
    private val head: Map<String, Any?> = mapOf(
        "role" to "department_head", "user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X", "by" to "anita@example.com", "by_name" to "Anita",
        "at" to "2026-12-27T10:15:00", "enabled" to true, "owner" to false, "unknown" to false, "both_roles" to null, "until_handover" to false, "same_name" to false, "was_hr_head" to false,
    )
    private val hr = head + mapOf("role" to "hr_head", "user" to "meena@example.com", "full_name" to "Meena", "department" to null)
    private val admin = head + mapOf("role" to "administrator", "user" to "ravi@example.com", "full_name" to "Ravi", "department" to null)

    private val priya: Map<String, Any?> = mapOf("user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X", "sign_in_name" to "priya")
    private val asha: Map<String, Any?> = mapOf("user" to "asha@example.com", "full_name" to "Asha", "department" to null, "sign_in_name" to null)
    private val accounts = mapOf("name" to "Accounts - X", "label" to "Accounts")
    private val stores = mapOf("name" to "Stores - X", "label" to "Stores")

    private fun read(
        items: Any? = listOf(admin, hr, head), ended: Any? = emptyList<Any>(), people: Any? = listOf(asha, priya), departments: Any? = listOf(accounts, stores), vararg fields: Pair<String, String?>,
    ) = Installed.read(mapOf("code" to "done", "mark" to "m1", "to_confirm" to "true", "no_hr_head" to "false", *fields), items, ended, people, departments)

    private fun row(fields: Map<String, Any?>) = read(items = listOf(fields))!!.rows.single()

    /** Without the places where a long name may go on in the next line. */
    private fun String.plain() = replace("\u200B", "")

    @Test
    fun in1_theListIsReadStrictlyAndADamagedOneIsNeverConfirmed() {
        val all = read()!!
        assertEquals(listOf(InstalledRole.ADMINISTRATOR, InstalledRole.HR_HEAD, InstalledRole.HEAD), all.rows.map { it.role })
        assertTrue(all.confirmable)
        for (bad in listOf(
            "role" to "owner", "role" to null, "user" to null, "user" to " ", "full_name" to "", "department" to null, "at" to "yesterday", "enabled" to null, "enabled" to "true",
            "owner" to 1, "unknown" to null, "until_handover" to null, "same_name" to null, "was_hr_head" to "no",
        )) {
            val list = read(items = listOf(admin, head + bad))!!
            assertEquals("$bad: left out", listOf("Ravi"), list.rows.map { it.name })
            assertTrue("$bad: said", list.unread)
            assertFalse("$bad: the owner did not see everybody", list.confirmable)
        }
        assertTrue("a department belongs to a head only", read(items = listOf(admin + ("department" to "Accounts - X")))!!.unread)
        assertTrue(read(items = listOf("x", null))!!.unread)
        assertTrue(read(ended = listOf(mapOf("full_name" to "Ravi")))!!.unread)
        for (none in listOf(null, "", " ")) assertFalse("no mark, nothing to confirm", read(fields = arrayOf("mark" to none))!!.confirmable)
        for (no in listOf("false", null, "yes")) assertFalse("$no", read(fields = arrayOf("to_confirm" to no))!!.confirmable)
        assertNull(read(items = null))
        assertNull(read(people = null))
        assertNull(read(departments = "x"))
        assertEquals("an older answer without it", emptyList<InstalledEnd>(), read(ended = null)!!.ended)
        assertNull(read()!!.setupLine)
        assertEquals("shown as it was sent", "During set-up, 3 mailboxes were opened.", read(fields = arrayOf("setup_line" to "During set-up, 3 mailboxes were opened."))!!.setupLine)
    }

    @Test
    fun in2_whomToChooseAndWhatTellsThemApart() {
        val lists = read()!!
        val (first, second) = lists.people
        assertEquals("Has not signed in yet.", Installed.personText(lists, first))
        assertEquals("Accounts\nSign-in name: priya", Installed.personText(lists, second))
        assertTrue(lists.people.all { Installed.offered(lists, it) })
        // Two of one name: told apart by the sign-in name; where nothing does it, neither is offered.
        val other = priya + mapOf("user" to "priya2@example.com", "sign_in_name" to "priya.k")
        read(people = listOf(priya, other))!!.let { two -> assertEquals(listOf(true, true), two.people.map { Installed.offered(two, it) }) }
        val new = priya + mapOf("user" to "priya3@example.com", "sign_in_name" to null)
        read(people = listOf(priya, new))!!.let { two -> assertEquals(listOf(true, true), two.people.map { Installed.offered(two, it) }) }
        read(people = listOf(new, new + mapOf("user" to "priya4@example.com", "full_name" to "PRIYA")))!!.let { two -> assertEquals(listOf(false, false), two.people.map { Installed.offered(two, it) }) }
        for (bad in listOf("user" to null, "full_name" to " ")) read(people = listOf(asha, priya + bad))!!.let { assertTrue("$bad", it.choicesUnread && it.people.size == 1 && it.confirmable) }
        for (bad in listOf("name" to null, "label" to "")) assertTrue("$bad", read(departments = listOf(accounts + bad))!!.choicesUnread)
        for ((typed, found) in listOf(" pri " to "Priya", "accou" to "Priya", "ASHA" to "Asha")) assertEquals(typed, listOf(found), Installed.findPerson(lists, typed).map { it.name })
        assertEquals("nothing typed: all", 2, Installed.findPerson(lists, " ").size)
        assertEquals(listOf("Stores"), Installed.findDepartment(lists, "sto").map { it.label })
    }

    @Test
    fun in3_aDepartmentByItsLabelWhereItNamesOneOnly() {
        assertEquals("Accounts", Installed.department(read()!!, "Accounts - X"))
        val two = read(departments = listOf(accounts, mapOf("name" to "Accounts - Y", "label" to "Accounts")))!!
        assertEquals("Accounts - X", Installed.department(two, "Accounts - X"))
        assertEquals("Accounts - Y", Installed.department(two, "Accounts - Y"))
        assertEquals("not in the list any more", "Old - X", Installed.department(two, "Old - X"))
    }

    @Test
    fun in4_byWhomAndWhen() {
        assertEquals(LocalDateTime.of(2026, 12, 27, 10, 15), row(head).at)
        assertEquals(LocalDateTime.of(2026, 12, 27, 10, 15), row(head + ("at" to "2026-12-27 10:15:00")).at)
        assertEquals("Chosen by Anita on 27-Dec-26.", Installed.chosen(row(head)))
        assertEquals("by the server itself", "Chosen on 27-Dec-26.", Installed.chosen(row(head + ("by_name" to null))))
        assertEquals("Chosen before this list began.", Installed.chosen(row(head + mapOf("by_name" to null, "at" to null))))
        assertEquals("Was not chosen in the app. Choose this person again or take them off.", Installed.chosen(row(head + ("unknown" to true))))
    }

    @Test
    fun in5_theMarksOfARow() {
        assertEquals(emptyList<String>(), Installed.marks(row(admin)))
        assertEquals(listOf("Cannot sign in at the moment."), Installed.marks(row(admin + ("enabled" to false))))
        val both = admin + mapOf("both_roles" to "ravi@example.com", "same_name" to true)
        assertEquals(listOf("The same person is administrator and HR Head. Take one off."), Installed.marks(row(both)))
        assertEquals("allowed while the site is set up", listOf("Until the handover only."), Installed.marks(row(both + ("until_handover" to true))))
        assertEquals(listOf("Another person on this list has the same name."), Installed.marks(row(admin + ("same_name" to true))))
        assertEquals(listOf("Was the HR Head before. One person cannot be both."), Installed.marks(row(admin + ("was_hr_head" to true))))
        val lists = read(ended = listOf(mapOf("user" to "ravi@example.com", "full_name" to "Ravi", "department" to "Stores - X", "at" to "2026-12-27T10:15:00")))!!
        assertEquals("Ravi is no longer the head of Stores. It ended at the handover.", Installed.endedLine(lists, lists.ended.single()))
        // The account in the other role is never said, nor any other account.
        val words = lists.rows.flatMap { listOf(Installed.rowTitle(lists, it), Installed.chosen(it), Installed.takeQuestion(lists, it)) } + Installed.marks(row(both))
        assertFalse("$words", words.any { '@' in it })
    }

    @Test
    fun in6_theQuestionBeforeTheFingerprint() {
        val lists = read(fields = arrayOf("both_until_handover" to "Asha@example.com"))!!
        val (self, who) = lists.people
        assertEquals("What should Priya be?", Installed.whatShouldBe(who))
        assertEquals("Which department does Priya head?", Installed.whichDepartment(who))
        assertEquals("Priya will be the head of Accounts.", Installed.question(lists, who, InstalledRole.HEAD, "Accounts - X"))
        assertEquals("Priya will be the HR Head. This person sees everybody's pay and personal records.", Installed.question(lists, who, InstalledRole.HR_HEAD, null))
        for (role in InstalledRole.entries) assertNull("nobody but the caller", Installed.untilHandover(lists, who, role))
        assertEquals("Until the handover only.", Installed.untilHandover(lists, self, InstalledRole.HR_HEAD))
        assertEquals("Until the handover only.", Installed.untilHandover(lists, self, InstalledRole.HEAD))
        assertNull(Installed.untilHandover(lists, self, InstalledRole.ADMINISTRATOR))
        assertNull("after the handover", Installed.untilHandover(read()!!, self, InstalledRole.HR_HEAD))
        // The fingerprint's line says all that the page says.
        assertEquals("Priya will be the head of Accounts. Sign-in name: priya", Installed.signs(lists, who, InstalledRole.HEAD, "Accounts - X"))
        assertEquals(
            "Asha will be the HR Head. This person sees everybody's pay and personal records. Until the handover only. Has not signed in yet.", Installed.signs(lists, self, InstalledRole.HR_HEAD, null),
        )
        assertEquals("Take Priya off as head of Accounts?", Installed.takeQuestion(lists, row(head)))
        assertEquals("Take Priya off as head of Accounts? Sign-in name: priya", Installed.takeSigns(lists, row(head)))
        assertEquals("Take Meena off as HR Head?", Installed.takeSigns(lists, row(hr)))
        assertEquals("a name that would hide the line", "Priya Rao will be an administrator.", Installed.question(lists, who.copy(name = "Priya\n\u202E\u0007Rao"), InstalledRole.ADMINISTRATOR, null).substringBefore(" This"))
    }

    @Test
    fun in7_whatIsSent() {
        val give = Installed.args("priya@example.com", InstalledRole.HEAD, "Accounts - X")
        assertEquals(mapOf("user" to "priya@example.com", "role" to "department_head", "department" to "Accounts - X"), give)
        assertEquals("never a department beside another role", mapOf("user" to "priya@example.com", "role" to "hr_head"), Installed.args("priya@example.com", InstalledRole.HR_HEAD, "Accounts - X"))
        assertEquals("administrator", Installed.args("a", InstalledRole.ADMINISTRATOR, null)["role"])
        assertEquals(mapOf("mark" to "m1"), Installed.confirmArgs(read()!!))
        val keys = listOf(
            give, Installed.args("asha@example.com", InstalledRole.HEAD, "Accounts - X"), Installed.args("priya@example.com", InstalledRole.HEAD, "Stores - X"), Installed.args("priya@example.com", InstalledRole.HR_HEAD, null),
        ).map { Installed.key(Installed.GIVE, it) } + Installed.key(Installed.TAKE, give)
        assertEquals("one request ID for one decision", 5, keys.toSet().size)
    }

    @Test
    fun in8_everyRefusalIsAPlainSentence() {
        for (code in Installed.SAID) {
            assertEquals("$code: the agreed sentence", "This is agreed. Nothing was changed.", Installed.refusal(code, "This is agreed. Nothing was changed."))
            for (bare in listOf(code, null)) Installed.refusal(code, bare).let { assertTrue("$code: $it", ' ' in it && '_' !in it) }
        }
        assertEquals("One person cannot be administrator and HR Head. Choose another person. Nothing was changed.", Installed.refusal("two_roles", "two_roles"))
        assertEquals("This could not be done. Nothing was changed.", Installed.refusal("person_inactive", null))
        // A sentence of the system itself may hold a name: it is not shown.
        for (code in listOf("account_rule", "strange_code", null)) assertEquals("$code", Installed.NOT_DONE, Installed.refusal(code, "User priya@example.com is not allowed"))
        for (code in listOf("no_check_in", "away_today", "key_suspended", "signin_service_error", "signature_invalid", "request_id_used")) Installed.refusal(code, code).let { assertTrue("$code: $it", ' ' in it && '_' !in it) }
        for (code in listOf("decision_too_old", "stale_decision", "signature_expired")) assertEquals("an earlier try may stand", Installed.TOO_LATE, Installed.refusal(code, "Nothing was decided. Late."))
        assertFalse("Nothing" in Installed.TOO_LATE)
        assertEquals(listOf("signin_service_error"), (Installed.SAID + "signin_service_error" + "strange_code").filter(Installed::stays))
        // The list itself.
        assertEquals("Only the owner can do this. Nothing was changed.", Installed.listRefusal("owner_only", "Only the owner can do this. Nothing was changed."))
        assertEquals(Installed.NOT_DONE, Installed.listRefusal("admin_paused", "admin_paused"))
        assertEquals("Open this on your key phone.", Installed.listRefusal("phone_only", null))
        for (code in listOf(null, "strange_code")) assertNull(Installed.listRefusal(code, "Some words"))
    }

    @Test
    fun in8_theAnswers() {
        val lists = read()!!
        val who = lists.people[1]
        val done = mapOf<String, String?>("code" to "done")
        assertEquals(true to "Priya is now the head of Accounts.", Installed.given(lists, who, InstalledRole.HEAD, "Accounts - X", done))
        assertEquals(true to "Priya is now the HR Head.", Installed.given(lists, who, InstalledRole.HR_HEAD, null, done))
        assertEquals(true to "Priya is now an administrator.", Installed.given(lists, who, InstalledRole.ADMINISTRATOR, null, done))
        assertEquals(true to "Priya is no longer the head of Accounts.", Installed.taken(lists, row(head), done))
        assertEquals(true to "Ravi is no longer an administrator.", Installed.taken(lists, row(admin), done + ("owner_is_administrator" to "false")))
        assertEquals(
            true to "Ravi is no longer an administrator. You are now the administrator, because the last one left.", Installed.taken(lists, row(admin), done + ("owner_is_administrator" to "true")),
        )
        assertEquals(true to "The list is confirmed.", Installed.confirmed(done))
        for (answer in listOf(Installed.given(lists, who, InstalledRole.HR_HEAD, null, emptyMap()), Installed.taken(lists, row(hr), emptyMap()), Installed.confirmed(emptyMap()))) assertFalse(answer.first)
    }

    @Test
    fun in9_theSecondLook() {
        val was = read(fields = arrayOf("both_until_handover" to "priya@example.com"))!!
        val who = was.people[1]
        fun give(now: InstalledLists, role: InstalledRole = InstalledRole.HEAD) = Installed.giveMoved(was, now, who, role, "Accounts - X".takeIf { role == InstalledRole.HEAD })
        fun same(items: Any? = listOf(admin, hr, head), people: Any? = listOf(asha, priya), departments: Any? = listOf(accounts, stores)) =
            read(items = items, people = people, departments = departments, fields = arrayOf("both_until_handover" to "priya@example.com"))!!
        assertNull(give(same()))
        assertNull(give(same(), InstalledRole.HR_HEAD))
        assertEquals("cannot be chosen any more", Installed.CHANGED, give(same(people = listOf(asha))))
        assertEquals("another name", Installed.CHANGED, give(same(people = listOf(priya + ("full_name" to "Priya K")))))
        assertEquals("the department is gone", Installed.CHANGED, give(same(departments = listOf(stores))))
        assertEquals("the department has another label", Installed.CHANGED, give(same(departments = listOf(accounts + ("label" to "Finance")))))
        assertEquals("the handover came meanwhile", Installed.CHANGED, give(read()!!, InstalledRole.HR_HEAD))
        val row = was.rows[2]
        assertNull(Installed.takeMoved(was, same(items = listOf(head)), row))
        assertEquals("taken off by somebody else", Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(admin)), row))
        assertEquals(Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(head + ("enabled" to false))), row))
        assertNull(Installed.confirmMoved(was, same()))
        assertEquals("somebody came", Installed.CHANGED, Installed.confirmMoved(was, read(fields = arrayOf("mark" to "m2"))!!))
        assertEquals("a row could not be read this time", Installed.CHANGED, Installed.confirmMoved(was, same(items = listOf(admin, hr, head, "x"))))
        assertEquals("confirmed already", Installed.CHANGED, Installed.confirmMoved(was, read(fields = arrayOf("to_confirm" to "false"))!!))
    }

    @Test
    fun in10_signedAndNeverKept() {
        val steps = listOf(Installed.GIVE, Installed.TAKE, Installed.CONFIRM)
        for (method in steps) {
            assertTrue(method, SignedDecision.signs(method))
            assertFalse("$method: only its open page sends it again", SignedDecision.resends(method))
        }
        assertEquals(listOf("C77", "C78", "C79"), Outbox.ROUTES.filter { it.method in steps }.map { it.row })
        for (method in listOf(Installed.LIST, Installed.CHOICES)) assertFalse("$method only reads", SignedDecision.signs(method))
        for (method in steps + Installed.LIST + Installed.CHOICES) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }

    /** A long account name used as the name (the server sends it for an account without one) goes on in the next line, and is the same text. */
    @Test
    fun aLongNameIsWhole() = assertEquals("What should priya.kumar@site.example.com be?", Installed.whatShouldBe(read(people = listOf(priya + ("full_name" to "priya.kumar@site.example.com")))!!.people.single()).plain())
}
