package com.example.erp.core

import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Areas.kt (AR rows). */
class AreasTest {
    private val kolkata = ZoneId.of("Asia/Kolkata")

    // 27 December 2026, 20:00 in UTC: the 28th at the site already.
    private val anil: Map<String, Any?> = mapOf("user" to "anil@example.com", "name" to "Anil", "by" to "Priya", "at" to 1_798_401_600L)
    private val ravi: Map<String, Any?> = mapOf("user" to "ravi@example.com", "name" to "Ravi")
    private val asha: Map<String, Any?> = mapOf("user" to "asha@example.com", "name" to "Asha")
    private val accounts: Map<String, Any?> = mapOf(
        "kind" to "department", "area" to "Accounts - X", "label" to "Accounts", "people" to listOf(anil), "waiting" to listOf(ravi), "placed" to emptyList<Any>(), "history" to emptyList<Any>(),
    )
    private val project = accounts + mapOf("kind" to "project", "area" to "PROJ-0001", "label" to "A")
    private val group = accounts + mapOf("kind" to "group", "area" to "management", "label" to "Management")

    private fun choice(person: Map<String, Any?>, ownerDecides: Any? = false): Map<String, Any?> = mapOf("user" to person["user"], "name" to person["name"], "owner_decides" to ownerDecides)
    private val everybody = listOf(choice(anil), choice(asha), choice(ravi))

    private fun read(vararg areas: Any?, people: Any? = everybody, on: String? = "true", me: String? = "priya@example.com", owner: Boolean = false) = Areas.read(on, areas.toList(), people, me, owner)
    private fun one(area: Map<String, Any?>, people: Any? = everybody, owner: Boolean = false, me: String? = "priya@example.com") = read(area, people = people, owner = owner, me = me)!!.let { it to it.areas.single() }

    private fun String.plain() = replace("\u200B", "")

    @Test
    fun ar1_theListIsReadStrictly() {
        val all = read(accounts, project, group)!!
        assertEquals(listOf(AreaKind.DEPARTMENT, AreaKind.PROJECT, AreaKind.GROUP), all.areas.map { it.kind })
        assertFalse(all.unread)
        for (no in listOf("false", null, "", "yes", "1")) read(accounts, on = no)!!.let { assertTrue("$no: nothing", it.areas.isEmpty() && it.people.isEmpty() && !it.unread) }
        assertNull(Areas.read("true", null, everybody, null, false))
        assertNull(Areas.read("true", listOf(accounts), "x", null, false))
        for (bad in listOf("area" to null, "label" to " ", "people" to null, "waiting" to "x")) read(accounts + bad, project)!!.let {
            assertEquals("$bad: left out", listOf(AreaKind.PROJECT), it.areas.map { area -> area.kind })
            assertTrue("$bad: said", it.unread)
        }
        assertTrue(read("x")!!.unread)
        for (bad in listOf("user" to null, "name" to "")) {
            assertTrue("$bad", read(accounts + ("people" to listOf(anil + bad)))!!.let { it.unread && it.areas.single().people.isEmpty() })
            assertTrue("$bad", read(accounts + ("waiting" to listOf(ravi + bad, asha)))!!.let { it.unread && it.areas.single().waiting.size == 1 })
        }
        for (bad in listOf(null, "true", 1)) assertTrue("$bad: who decides is not guessed", read(accounts, people = listOf(choice(asha, bad)))!!.let { it.unread && it.people.isEmpty() })
    }

    /** 8125456256: held, and 8124699969: no words. Nothing of them is drawn, not even that a part is missing. */
    @Test
    fun ar2_whatHasNoWordsIsNotThere() {
        for (area in listOf(accounts + ("kind" to "manager"), accounts + ("kind" to "level"), accounts + ("kind" to "region"), accounts + ("kind" to null), group + ("area" to "site:North"))) {
            read(area)!!.let { assertTrue("$area", it.areas.isEmpty() && !it.unread) }
        }
        val plain = read(accounts)!!
        val acts = listOf("in", "off", "no", "over", "own", "not", "something new").map { mapOf("act" to it, "name" to "Meena", "by" to "Priya", "at" to 1L) }
        for (more in listOf("placed" to listOf(asha), "placed" to "x", "history" to acts, "history" to null, "person_is" to "left")) assertEquals("$more", plain, read(accounts + more))
    }

    @Test
    fun ar3_theNameOfAnArea() {
        val all = read(accounts, project, group)!!
        assertEquals(listOf("Who can see Accounts", "Who can see project A", "Who can see Management"), all.areas.map { Areas.title(all, it) })
        val two = read(accounts, accounts + ("area" to "Accounts - Y"), project + ("label" to "Accounts"))!!
        assertEquals(listOf("Accounts - X", "Accounts - Y", "project Accounts"), two.areas.map { Areas.place(two, it) })
    }

    @Test
    fun ar4_byWhomAndOnWhichDayAtTheSite() {
        val guest = read(accounts)!!.areas.single().people.single()
        assertEquals("Anil. Let in by Priya on 28-Dec-26.", Areas.guest(guest, kolkata))
        assertEquals("Anil. Let in by Priya on 27-Dec-26.", Areas.guest(guest, ZoneId.of("UTC")))
        assertEquals("Anil. Let in by Priya.", Areas.guest(guest, null))
        assertEquals("Anil. Let in by Priya.", Areas.guest(guest.copy(at = null), kolkata))
        assertEquals("Anil.", Areas.guest(guest.copy(by = null), kolkata))
    }

    @Test
    fun ar5_whatTheyWillSeeAndNothingElse() {
        fun said(area: Map<String, Any?>) = one(area).let { (lists, it) -> Areas.question(lists, it, AreaPerson("asha@example.com", "Asha")) }
        assertEquals("Asha will see all tasks and chat rooms of Accounts, in every project.", said(accounts))
        assertEquals("Asha will see all tasks and chat rooms of project A.", said(project))
        assertEquals("Asha will be in the chat room Management and can read its earlier messages.", said(group))
        val (lists, area) = one(accounts)
        assertEquals("Take Anil out of Accounts?", Areas.takeQuestion(lists, area, area.people.single().who))
        assertEquals("These people could see Accounts until now. Who may stay?", Areas.firstDay(lists, area))
        assertEquals("People who belong to Accounts are not on this list.", Areas.ownPeople(lists, area))
        one(group).let { (all, it) -> assertNull(Areas.ownPeople(all, it)) }
        val words = listOf(accounts, project, group).map(::said)
        for (never in listOf("document", "approv", "amount", "pay")) assertFalse(never, words.any { never in it })
    }

    @Test
    fun ar6_nobodyLetsInThemselvesAndTheOwnerDecidesAboutHrHeads() {
        fun users(area: Map<String, Any?>, owner: Boolean, me: String? = "priya@example.com"): Triple<List<String>, List<Boolean>, List<String>> {
            val meena = mapOf("user" to "meena@example.com", "name" to "Meena")
            val people = listOf(choice(anil), choice(asha), choice(meena, true), choice(mapOf("user" to "Priya@example.com", "name" to "Priya")))
            val (lists, it) = one(area + mapOf("people" to listOf(anil, meena), "waiting" to listOf(ravi, meena, mapOf("user" to "priya@example.com", "name" to "Priya"))), people, owner, me)
            return Triple(Areas.offered(lists, it).map { who -> who.name }, it.people.map { row -> Areas.mayTakeOut(lists, it, row) }, Areas.asked(lists, it).map { who -> who.name })
        }
        assertEquals("a head decides about everybody but themselves; who is in already is not offered", Triple(listOf("Asha"), listOf(true, true), listOf("Ravi", "Meena")), users(accounts, owner = false))
        assertEquals("the HR Head: nobody who is one", Triple(listOf("Asha"), listOf(true, false), listOf("Ravi")), users(group, owner = false))
        assertEquals("the owner in a group: only the HR Heads", Triple(emptyList<String>(), listOf(false, true), listOf("Meena")), users(group, owner = true))
        assertEquals("the owner as the head of a department", Triple(listOf("Asha"), listOf(true, true), listOf("Ravi", "Meena")), users(accounts, owner = true))
        // Not in yet: the owner is offered the HR Head, and nobody else.
        one(group + ("people" to emptyList<Any>()), listOf(choice(asha), choice(ravi, true)), owner = true).let { (lists, it) -> assertEquals(listOf("Ravi"), Areas.offered(lists, it).map { who -> who.name }) }
        // More names than the server takes in one answer: the others are asked about after it.
        val many = (1..250).map { mapOf("user" to "p$it@example.com", "name" to "P$it") }
        one(accounts + ("waiting" to many)).let { (lists, it) -> assertEquals(200, Areas.asked(lists, it).size) }
    }

    /** 8124674113 no. 3, as on "Mailboxes": the account, and only where a name stands for two. */
    @Test
    fun ar7_twoOfOneName() {
        val other = mapOf("user" to "anil.k@example.com", "name" to "ANIL")
        val (lists, area) = one(accounts, people = everybody + choice(other))
        val who = lists.people.last().who
        assertEquals("anil.k@example.com", Areas.account(lists, area, who)!!.plain())
        assertEquals("anil@example.com", Areas.account(lists, area, area.people.single().who)!!.plain())
        assertNull(Areas.account(lists, area, AreaPerson("asha@example.com", "Asha")))
        assertEquals("ANIL will see all tasks and chat rooms of Accounts, in every project. anil.k@example.com", Areas.letSigns(lists, area, who))
        assertEquals("Take Anil out of Accounts? anil@example.com", Areas.takeSigns(lists, area, area.people.single().who))
        assertEquals("Take Anil out of Accounts?", one(accounts).let { (all, it) -> Areas.takeSigns(all, it, it.people.single().who) })
        assertEquals("found by what tells them apart", listOf("ANIL"), Areas.find(lists, area, "anil.k").map { it.name })
        assertEquals("another one's account is not searched", emptyList<AreaPerson>(), Areas.find(lists, area, "asha@"))
        assertEquals(listOf("Asha"), Areas.find(lists, area, " ash ").map { it.name })
        // Two who wait on the first day.
        val (two, first) = one(accounts + ("waiting" to listOf(ravi, ravi + ("user" to "ravi.k@example.com"))))
        assertEquals("Who can see Accounts. Keep: Ravi (ravi@example.com). Take out: Ravi (ravi.k@example.com).", Areas.answerSigns(two, first, first.waiting.take(1), first.waiting.drop(1)))
    }

    @Test
    fun ar8_whatIsSent() {
        val (lists, area) = one(accounts + ("waiting" to listOf(ravi, asha, mapOf("user" to "o\"hara@example.com", "name" to "Hara"))))
        val (r, a, h) = area.waiting
        assertEquals(mapOf("kind" to "department", "area" to "Accounts - X", "user" to "ravi@example.com"), Areas.args(area, r))
        val args = Areas.answerArgs(area, listOf(r, h), listOf(a))
        assertEquals(mapOf("kind" to "department", "area" to "Accounts - X", "yes" to """["ravi@example.com","o\"hara@example.com"]""", "no" to """["asha@example.com"]"""), args)
        assertEquals("nobody", "[]", Areas.answerArgs(area, listOf(r), emptyList())["no"])
        assertEquals("Who can see Accounts. Keep: Ravi, Hara. Take out: Asha.", Areas.answerSigns(lists, area, listOf(r, h), listOf(a)))
        assertEquals("Who can see Accounts. Take out: Asha.", Areas.answerSigns(lists, area, emptyList(), listOf(a)))
        val other = one(project).second
        val keys = listOf(Areas.args(area, r), Areas.args(area, a), Areas.args(other, r)).flatMap { listOf(Areas.key(Areas.LET, it), Areas.key(Areas.TAKE, it)) } +
            listOf(args, Areas.answerArgs(area, listOf(a), listOf(r, h))).map { Areas.key(Areas.ANSWER, it) }
        assertEquals("one request ID for one decision", 8, keys.toSet().size)
    }

    @Test
    fun ar9_everyRefusalIsAPlainSentence() {
        for (code in Areas.SAID + listOf("owner_only", "not_found", "person_inactive", "request_too_old", "server_only", "phone_only", "signature_needed")) {
            assertEquals("$code: the agreed sentence", "This is agreed. Nothing was changed.", Areas.refusal(code, "This is agreed. Nothing was changed."))
            for (bare in listOf(code, null)) Areas.refusal(code, bare).let { assertTrue("$code: $it", ' ' in it && '_' !in it) }
        }
        assertEquals("Only the head of Accounts can do this. Nothing was changed.", Areas.refusal("area_head_only", "Only the head of Accounts can do this. Nothing was changed."))
        // Not agreed: area_no_screen belongs to the settings; a sentence of the system itself may hold a name.
        for (code in listOf("area_no_screen", "strange_code", null)) assertEquals("$code", "This could not be done. Nothing was changed.", Areas.refusal(code, "User anil@example.com is not allowed"))
        for (code in listOf("decision_too_old", "signature_expired")) assertEquals("an earlier try may stand", Areas.TOO_LATE, Areas.refusal(code, "Late."))
        assertEquals(emptyList<String>(), Areas.SAID.filter(Areas::stays))
        assertEquals("Open this on your key phone.", Areas.listRefusal("phone_only", null))
        assertNull(Areas.listRefusal("strange_code", "Some words"))
    }

    @Test
    fun ar9_theAnswers() {
        val (lists, area) = one(project)
        val who = area.people.single().who
        val done = mapOf<String, String?>("code" to "done")
        assertEquals(true to "Anil can now see project A.", Areas.letIn(lists, area, who, done))
        assertEquals(true to "Anil was taken out of project A.", Areas.takenOut(lists, area, who, done))
        assertEquals(true to "Your answer is saved.", Areas.answered(done))
        for (answer in listOf(Areas.letIn(lists, area, who, emptyMap()), Areas.takenOut(lists, area, who, emptyMap()), Areas.answered(emptyMap()))) assertFalse(answer.first)
    }

    @Test
    fun ar10_theSecondLook() {
        val was = read(accounts, project)!!
        val area = was.areas[0]
        val who = Areas.offered(was, area).single { it.name == "Asha" }
        val row = area.people.single()
        val yes = area.waiting
        fun all(now: AreaLists) = listOf(Areas.letMoved(was, now, area, who), Areas.takeMoved(was, now, area, row), Areas.answerMoved(was, now, area, yes, emptyList()))
        assertEquals(listOf(null, null, null), all(read(accounts, project)!!))
        assertEquals("another area may change meanwhile", listOf(null, null, null), all(read(accounts, project + ("people" to emptyList<Any>()))!!))
        val moved = List(3) { Areas.CHANGED }
        assertEquals("no longer theirs", moved, all(read(project)!!))
        assertEquals("switched off", moved, all(read(accounts, on = "false")!!))
        assertEquals("another name of the area", moved, all(read(accounts + ("label" to "Finance"))!!))
        assertEquals("somebody came", moved, all(read(accounts + ("people" to listOf(anil, asha)))!!))
        assertEquals("somebody else answered", moved, all(read(accounts + ("waiting" to emptyList<Any>()))!!))
        assertEquals("cannot be chosen any more", Areas.CHANGED, Areas.letMoved(was, read(accounts, project, people = listOf(choice(ravi)))!!, area, who))
        val twin = choice(mapOf("user" to "asha.k@example.com", "name" to "Asha"))
        assertEquals("a second one of this name", Areas.CHANGED, Areas.letMoved(was, read(accounts, project, people = everybody + twin)!!, area, who))
        // An HR Head by now: the owner decides.
        val (hr, room) = one(group)
        val ravis = one(group, people = listOf(choice(anil), choice(asha, true), choice(ravi, true))).first
        assertEquals(Areas.CHANGED, Areas.letMoved(hr, ravis, room, who))
        assertEquals(Areas.CHANGED, Areas.answerMoved(hr, ravis, room, room.waiting, emptyList()))
    }

    @Test
    fun ar11_signedAndNeverKept() {
        val steps = listOf(Areas.LET, Areas.TAKE, Areas.ANSWER)
        for (method in steps) {
            assertTrue(method, SignedDecision.signs(method))
            assertFalse("$method: only its open page sends it again", SignedDecision.resends(method))
        }
        assertEquals(listOf("C80", "C81", "C82"), Outbox.ROUTES.filter { it.method in steps }.map { it.row })
        assertFalse("only reads", SignedDecision.signs(Areas.LIST))
        for (method in steps + Areas.LIST) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }

    @Test
    fun aLongNameIsWhole() {
        val (lists, area) = one(accounts + ("people" to listOf(anil + ("name" to "priya.kumar@site.example.com"))))
        assertEquals("Take priya.kumar@site.example.com out of Accounts?", Areas.takeQuestion(lists, area, area.people.single().who).plain())
    }
}
