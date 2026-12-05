package com.example.erp.core

import java.time.LocalDateTime
import java.time.LocalTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TodayTest {
    private val now = LocalDateTime.of(2026, 11, 27, 9, 15)

    private fun kinds(facts: TodayFacts) = Today.cards(facts, now).map { it.kind }

    @Test
    fun onlyWhatAppliesIsShown() {
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts()))
        assertEquals(listOf(CardKind.MY_ATTENDANCE), kinds(TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), chatUnread = 0, mailUnread = 0)))
        // Zero of something is no card, and a person without a mailbox has no Mail card.
        val nothing = TodayFacts(returned = 0, toVerify = Waiting(0), toApprove = Waiting(0), sites = SitesDay(), mailUnread = null)
        assertEquals(emptyList<CardKind>(), kinds(nothing))
    }

    @Test
    fun aDeadlineTodayComesFirstThenMyOwnWorkThenWhatWaitsThenWhatIShouldKnow() {
        val engineer = TodayFacts(
            attendance = OwnAttendance(AttendanceState.IN, LocalTime.of(8, 57)),
            toVerify = Waiting(12, sites = 2, deadline = now.withHour(10).withMinute(0)),
            sites = SitesDay(notSent = 1, sent = 1),
            chatUnread = 3,
            mailUnread = 5,
        )
        assertEquals(listOf(CardKind.TO_VERIFY, CardKind.MY_ATTENDANCE, CardKind.MY_SITES, CardKind.CHAT, CardKind.MAIL), kinds(engineer))
        val first = Today.cards(engineer, now).first()
        assertEquals("12 entries at 2 sites. Due today, 10:00.", first.line)
        assertEquals(Lead.INBOX, first.lead)
        // Two deadlines: the nearer one first. A missed one says so.
        val both = TodayFacts(toVerify = Waiting(2, deadline = now.withHour(10).withMinute(0)), toApprove = Waiting(4, deadline = now.withHour(9).withMinute(0)))
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.TO_VERIFY), kinds(both))
        assertEquals("4 waiting. Was due today, 09:00.", Today.cards(both, now).first().line)
        // A deadline on a later day does not jump the queue: my own work for today stays first.
        val later = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), toVerify = Waiting(2, deadline = now.plusDays(4)))
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.TO_VERIFY), kinds(later))
        // A deadline on another day never says "today", and no site count is invented.
        assertEquals("2 entries. Due 28 Nov, 10:00.", Today.cards(TodayFacts(toVerify = Waiting(2, sites = 0, deadline = now.plusDays(1).withHour(10).withMinute(0))), now).single().line)
    }

    @Test
    fun theSupervisorSeesTheTeamAndWhatCameBack() {
        val facts = TodayFacts(
            attendance = OwnAttendance(AttendanceState.NOT_IN, outsideSite = true),
            team = TeamDay(18, 24, TeamState.NOT_SENT),
            returned = 2,
            waitingToSend = 1,
            facesMissing = 6,
        )
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.MY_TEAM, CardKind.RETURNED, CardKind.WAITING_TO_SEND, CardKind.FACES_MISSING), cards.map { it.kind })
        assertEquals("Not checked in yet. You are outside the site.", cards[0].line)
        assertEquals("Marked 18 of 24. Not sent yet.", cards[1].line)
        assertEquals("2 entries were rejected.", cards[2].line)
        assertEquals("1 thing is saved on this phone and not sent yet.", cards[3].line)
        // A check-in without a time says no time; a team the app cannot describe gets no card.
        assertEquals("Checked in.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.IN)), now).single().line)
        assertEquals("Checked out.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.OUT)), now).single().line)
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(0, 0, TeamState.NOT_SENT))))
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(30, 24, TeamState.NOT_SENT))))
        // Walk F5: every card opens its place; a card whose screen is not built leads nowhere.
        assertEquals(listOf(Lead.MY_ATTENDANCE, Lead.MY_TEAM, Lead.TEAM_RECORDS, null, Lead.FACES), cards.map { it.lead })
    }

    @Test
    fun theProjectManagerSeesWhatWaitsAndHowTheSitesStand() {
        val facts = TodayFacts(
            toApprove = Waiting(8, oldestSince = now.minusHours(2)),
            sites = SitesDay(notSent = 1, verified = 1, approved = 1),
        )
        // No face queue or access request card until their own lists exist: Inbox holds neither (walk F5).
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.MY_SITES), cards.map { it.kind })
        assertEquals("8 waiting, the oldest for 2 h.", cards[0].line)
        assertEquals("3 sites: 1 approved, 1 verified, 1 not sent yet.", cards[1].line)
        assertEquals("All approved", Today.cards(TodayFacts(sites = SitesDay(approved = 2)), now).single().word)
    }

    @Test
    fun countsOnlyNeverAnAmountOrAName() {
        val full = TodayFacts(
            attendance = OwnAttendance(AttendanceState.OUT, LocalTime.of(17, 32)), team = TeamDay(24, 24, TeamState.APPROVED), returned = 1, waitingToSend = 3,
            toVerify = Waiting(1), toApprove = Waiting(1), sites = SitesDay(sent = 1), facesMissing = 1,
            myRequest = MyRequest(RequestKind.LEAVE, RequestState.WAITING), chatUnread = 1, mailUnread = 1,
        )
        val cards = Today.cards(full, now)
        assertEquals(CardKind.entries.toSet(), cards.map { it.kind }.toSet())
        for (card in cards) {
            assertFalse(card.line, Regex("\\d[\\d,]*\\.\\d\\d|₹|Rs").containsMatchIn(card.line)) // nothing that looks like money
        }
        // My own request is said in the app's fixed words, and its word is a state, never an action like "Open".
        val request = cards.single { it.kind == CardKind.MY_REQUESTS }
        assertEquals("Leave: waiting for approval." to "Waiting", request.line to request.word)
        assertEquals("Advance: rejected.", Today.cards(TodayFacts(myRequest = MyRequest(RequestKind.ADVANCE, RequestState.RETURNED)), now).single().line)
    }

    @Test
    fun aHolidayANewPersonAndAFailedCheckAreSaidPlainly() {
        val holiday = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), team = TeamDay(0, 24, TeamState.NOT_SENT), holiday = true)
        assertEquals(emptyList<CardKind>(), kinds(holiday))
        assertEquals("Today is a holiday for your site. Nothing is waiting for you.", Today.emptyLine(holiday))
        assertEquals("You are set up. Your site and your team appear here when the project manager adds you.", Today.emptyLine(TodayFacts(setUp = false)))
        assertEquals("Nothing is waiting for you today.", Today.emptyLine(TodayFacts()))
        // "Nothing is waiting" is never said when something could not be checked.
        val failed = TodayFacts(failed = listOf(Source.PURCHASES, Source.LEAVE))
        assertNull(Today.emptyLine(failed))
        assertEquals("Could not check: purchases, leave. What is shown may be incomplete.", Today.failedLine(failed))
        assertNull(Today.failedLine(TodayFacts()))
        // Nor without a connection: the app cannot know, so it claims nothing. Also when nothing was ever fetched.
        assertNull(Today.emptyLine(TodayFacts(online = false, asOf = now.minusHours(3))))
        assertNull(Today.emptyLine(TodayFacts(online = false)))
        assertNull(Today.emptyLine(TodayFacts(online = false, holiday = true)))
    }

    @Test
    fun theStatusLineAndTheWarnings() {
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(), now))
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(clockOffMinutes = 4), now))
        // Walk F14: a check that failed is never "Up to date".
        assertEquals(Tone.CARE to "Some numbers could not be checked.", Today.status(TodayFacts(failed = listOf(Source.LEAVE)), now))
        assertEquals(Tone.CARE to "Your phone's clock is 12 minutes behind. Attendance uses the server's time.", Today.status(TodayFacts(clockOffMinutes = -12), now))
        val offline = TodayFacts(online = false, waitingToSend = 3, asOf = now.minusMinutes(18), offlineHoursLeft = 3)
        assertEquals(Tone.PLAIN to "No connection: 3 things wait to be sent. The numbers are as of today, 08:57.", Today.status(offline, now))
        assertEquals(listOf("Without a connection the app opens for 3 more hours."), Today.warnings(offline))
        assertEquals(emptyList<String>(), Today.warnings(TodayFacts(offlineHoursLeft = 8)))
        assertEquals(listOf("Without a connection the app will not open again. Connect before you close it."), Today.warnings(TodayFacts(online = false, offlineHoursLeft = 0)))
    }

    /** Walk R3: a signed-in Cockpit has only the attendance cards, with the numbers the real screens show. */
    @Test
    fun signedInCockpitReadsTheServersAttendanceOnly() {
        val day = java.time.LocalDate.of(2026, 12, 1)
        val shift = SiteShift("NIGHT", "Night", "19:00", "07:00", day)
        val own = OwnFacts("ME", listOf(CheckInSite("S1", "Mobile Attendance QA", Fence(null, null, null, null), listOf(shift), "NIGHT", false)), emptyList())
        fun w(n: Int, state: String = Attendance.NOT_RECORDED) = TeamWorker("W$n", "fake-staff$n", state = state)
        val site = TeamSite("S1", "Mobile Attendance QA", supervisor = true, approver = false, verifier = false, shifts = listOf(shift), shiftNow = "NIGHT", assets = emptyList())
        val sheet = TeamSheet((1..10).map { w(it) }, 10, false, day, 10)
        fun record(name: String, employee: String, state: String) = SentRecord(name, employee, employee, "S1", "NIGHT", day.minusDays(3), state)
        val team = TeamFacts("ME", listOf(site), mapOf("S1" to sheet), listOf(record("A", "W3", "Rejected"), record("B", "ME", "Rejected"), record("C", "W1", "Approved")))
        val facts = Today.fromServer(own, team)
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.MY_TEAM, CardKind.RETURNED), cards.map { it.kind })
        assertEquals("Not checked in yet.", cards[0].line)
        assertEquals("Marked 0 of 10. Not sent yet.", cards[1].line)
        // The person's own rejected check-in is in My attendance, not in the team's records.
        assertEquals("1 entry was rejected.", cards[2].line)
        assertEquals(Tone.GOOD to "Up to date.", Today.status(facts, now))
        // Nothing made up: no chat, mail, faces or approvals card.
        assertEquals(0, facts.chatUnread)
        assertEquals(0, facts.facesMissing)
        // Every entry sent, not all approved: "Sent for approval." (wherever the server sent them).
        val sent = TeamSheet(listOf(w(1, "Submitted"), w(2, "Approved")), 2, false, day, 0)
        assertEquals("Marked 2 of 2. Sent for approval.", Today.cards(Today.fromServer(own, team.copy(teams = mapOf("S1" to sent))), now)[1].line)
        // A part that could not be read is said, never a zero.
        val failed = Today.fromServer(own.copy(days = null), team.copy(records = null))
        assertEquals(listOf(Source.ATTENDANCE), failed.failed)
        assertEquals(listOf(CardKind.MY_TEAM), Today.cards(failed, now).map { it.kind })
        // Every entry sent and one rejected: said as such, not "Sent for approval." (review of e1bcfd5).
        val rejected = TeamSheet(listOf(w(1, "Rejected"), w(2, "Approved")), 2, false, day, 0)
        assertEquals("Marked 2 of 2. Sent. Some entries were rejected.", Today.cards(Today.fromServer(own, team.copy(teams = mapOf("S1" to rejected))), now)[1].line)
        // A site with no shift running now has no sheet to read: no team card, and nothing failed.
        val noShift = Today.fromServer(own, team.copy(sites = listOf(site.copy(shiftNow = null)), teams = mapOf("S1" to null)))
        assertEquals(emptyList<Source>(), noShift.failed)
        assertNull(noShift.team)
        // A shift running and its sheet unreadable: failed.
        assertEquals(listOf(Source.ATTENDANCE), Today.fromServer(own, team.copy(teams = mapOf("S1" to null))).failed)
        // A project manager (approver only) has no team card.
        assertNull(Today.fromServer(own, team.copy(sites = listOf(site.copy(supervisor = false, approver = true)), marks = false)).team)
        // No connection: said as such.
        assertFalse(Today.fromServer(own.copy(online = false), team).online)
    }

    /** Design stage 2: the vault card says counts and urgency only, and claims nothing it does not know. */
    @Test
    fun theVaultCardInEveryState() {
        val waits = Today.vault(TodayFacts(toVerify = Waiting(12, sites = 2, deadline = now.withHour(23).withMinute(30), urgent = 12), toApprove = Waiting(8, oldestSince = now.minusHours(2))), now)
        assertEquals("20 waiting", waits.figure)
        assertEquals(listOf("To verify: 12 entries at 2 sites. Due today, 23:30.", "To decide: 8 waiting, the oldest for 2 h."), waits.lines)
        assertEquals(12, waits.urgent)
        assertTrue(waits.open)
        // A holiday hides the day's own cards, never what waits for a decision.
        assertEquals("8 waiting", Today.vault(TodayFacts(toApprove = Waiting(8), holiday = true), now).figure)
        for (nothing in listOf(TodayFacts(), TodayFacts(toVerify = Waiting(0), toApprove = Waiting(0)))) {
            assertEquals(Vault("Waiting for fingerprint", "Nothing waiting", listOf("Nothing waits for your decision."), 0, false), Today.vault(nothing, now))
        }
        // Not read, or no connection: no number, no all-clear, no button; also when an older count is at hand.
        val failed = Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.APPROVALS)), now)
        assertEquals("Could not be read" to listOf("What waits for you could not be read just now."), failed.figure to failed.lines)
        val offline = Today.vault(TodayFacts(toApprove = Waiting(3, urgent = 3), online = false), now)
        assertEquals("Not known" to listOf("No connection. The number shows when the phone is connected again."), offline.figure to offline.lines)
        for (unknown in listOf(failed, offline)) assertTrue(!unknown.open && unknown.urgent == 0)
        // Another source that failed does not hide the count.
        assertEquals("3 waiting", Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.LEAVE)), now).figure)
        // Never an amount, a rupee sign or "sign" on the card, whatever the state.
        for (card in listOf(waits, failed, offline)) assertTrue((card.lines + card.figure).none { "₹" in it || "sign" in it.lowercase() })
    }

    @Test
    fun theServersInboxListBecomesCountsTheOldestWaitAndWhatIsUrgent() {
        fun item(reason: String, since: LocalDateTime? = null, deadline: LocalDateTime? = null) = WaitingItem("m", reason, null, "Doc", "private-name-1", since, deadline)
        val facts = Today.withInbox(
            TodayFacts(),
            listOf(
                item("verify", deadline = now.minusDays(1)), item("verify", deadline = now.plusDays(2)), item("approval", since = now.minusHours(5)),
                item("hr_confirm", since = now.minusHours(1), deadline = now.withHour(23).withMinute(0)), item("returned"),
            ),
            now,
        )
        assertEquals(Waiting(2, sites = 0, deadline = now.minusDays(1), urgent = 1), facts.toVerify)
        assertEquals(Waiting(3, sites = 0, oldestSince = now.minusHours(5), deadline = now.withHour(23).withMinute(0), urgent = 1), facts.toApprove)
        val card = Today.vault(facts, now)
        assertEquals("5 waiting", card.figure)
        assertEquals(2, card.urgent)
        // Nothing of an item but its reason, its wait and its deadline reaches the card.
        assertTrue(card.lines.none { "private-name-1" in it || "Doc" in it })
        // An empty list is "nothing", a list that could not be read is named and never zero.
        assertEquals("Nothing waiting", Today.vault(Today.withInbox(TodayFacts(), emptyList(), now), now).figure)
        val unread = Today.withInbox(TodayFacts(), null, now)
        assertEquals(listOf(Source.APPROVALS), unread.failed)
        assertEquals("Could not be read", Today.vault(unread, now).figure)
        assertEquals(null, Today.emptyLine(unread))
    }

    @Test
    fun theTasksCardCountsByKindAsTheBarDoes() {
        val none = TaskLists(emptyList(), emptyList(), emptyList(), null)
        assertEquals(TasksDay(0, 0, 0), Today.withTasks(TodayFacts(), none, now, listOf("overdue", "today", "to_confirm")).tasks)
        // A part the setting leaves out of the bar's number is not counted here either (B51).
        assertEquals(TasksDay(overdue = 0), Today.withTasks(TodayFacts(), none, now, listOf("overdue")).tasks)
        val unread = Today.withTasks(TodayFacts(), null, now, listOf("overdue"))
        assertEquals(null to listOf(Source.TASKS), unread.tasks to unread.failed)
        assertEquals("Could not check: tasks. What is shown may be incomplete.", Today.failedLine(unread))
        val day = TasksDay(overdue = 2, dueToday = 1, toConfirm = 3)
        assertEquals(6, day.count)
        assertEquals(
            listOf(
                TaskRow("Overdue", "2 tasks are past the due date.", Tone.WRONG, "2 late"),
                TaskRow("Due today", "1 task to finish today.", Tone.CARE, "1 today"),
                TaskRow("To confirm", "3 tasks wait for your confirmation.", Tone.WAITING, "3"),
            ),
            Today.taskRows(day),
        )
        assertEquals(emptyList<TaskRow>(), Today.taskRows(TasksDay(overdue = 0, dueToday = null)))
    }
}
