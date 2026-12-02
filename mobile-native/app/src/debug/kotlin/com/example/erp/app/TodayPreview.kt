package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Attendance
import com.example.erp.core.AttendanceState
import com.example.erp.core.EntryState
import com.example.erp.core.Lead
import com.example.erp.core.MyRequest
import com.example.erp.core.OwnAttendance
import com.example.erp.core.RequestKind
import com.example.erp.core.RequestState
import com.example.erp.core.SitesDay
import com.example.erp.core.Source
import com.example.erp.core.TeamDay
import com.example.erp.core.TeamState
import com.example.erp.core.TodayFacts
import com.example.erp.core.Waiting
import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Test builds only: Today against a stand-in, because there is no sign-in and no server answer yet. Each choice
 * is one made-up day: the seven roles of the plan, and the situations every screen must handle. The numbers are
 * invented and nothing is asked from any server. Remove with the real Today (cleanup list).
 */
enum class Day(val label: String, val who: String) {
    SUPERVISOR("Site supervisor", "Site supervisor · Site A"),
    ENGINEER("Engineer", "Engineer · Site A, Site B"),
    PROJECT_MANAGER("Project manager", "Project manager · 3 sites"),
    HR("HR", "HR · Office"),
    ADMIN("Admin", "Admin · Office"),
    MANAGEMENT("Management", "Management"),
    STAFF("Staff", "Staff · Site A"),
    EVENING("Supervisor, evening", "Site supervisor · Site A"),
    NEW_PERSON("New person", "New here"),
    HOLIDAY("Holiday", "Site supervisor · Site A"),
    OFFLINE("No connection", "Site supervisor · Site A"),
    FAILED("A check failed", "Project manager · 3 sites"),
    QUIET("Nothing waiting", "Staff · Site A"),
}

/**
 * The supervisor's own day, team and rejected entries as the attendance stand-in has them now, so Cockpit says what My
 * attendance and My team show (walk F16). The other roles stay made up.
 */
private fun standInSupervisor(now: LocalDateTime): TodayFacts {
    val today = StandInServer.ownFacts(true).days.orEmpty().firstOrNull { it.attendanceDate == now.toLocalDate() }
    val own = today?.checkOutTime?.let { OwnAttendance(AttendanceState.OUT, it.toLocalTime()) }
        ?: today?.checkInTime?.let { OwnAttendance(AttendanceState.IN, it.toLocalTime()) }
        ?: OwnAttendance(AttendanceState.NOT_IN)
    val team = StandInServer.teamFacts(true)
    val counts = team.teams.values.firstNotNullOfOrNull { it }?.let(Attendance::counts)
    return TodayFacts(
        attendance = own,
        team = counts?.let { TeamDay(it.marked, it.total, if (it.sent < it.total) TeamState.NOT_SENT else TeamState.SENT) },
        returned = team.records.orEmpty().count { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED },
        // Walk R4: a supervisor has no Faces screen (P159), so no faces card; walk R12: Chat's number is the bar's.
        chatUnread = standInUnreadChats(now),
    )
}

private fun facts(day: Day, now: LocalDateTime): TodayFacts {
    val checkedIn = OwnAttendance(AttendanceState.IN, LocalTime.of(8, 57))
    val supervisor = standInSupervisor(now)
    // The unread numbers are the stand-in lists' own, as the bar counts them (walk R12, F6). Only HR has the Faces
    // screen (P159), so only HR's day has a faces card (walk R4).
    val chat = standInUnreadChats(now)
    val mail = standInUnreadMails(now)
    val manager = TodayFacts(
        attendance = checkedIn, toApprove = Waiting(8, oldestSince = now.minusHours(2)),
        sites = SitesDay(notSent = 1, verified = 1, approved = 1), chatUnread = chat, mailUnread = mail,
    )
    return when (day) {
        Day.SUPERVISOR -> supervisor
        Day.ENGINEER -> TodayFacts(
            attendance = checkedIn, toVerify = Waiting(12, sites = 2, deadline = now.toLocalDate().atTime(23, 30)), sites = SitesDay(notSent = 1, sent = 1), chatUnread = chat, mailUnread = mail,
        )
        Day.PROJECT_MANAGER -> manager
        Day.HR -> TodayFacts(attendance = checkedIn, toApprove = Waiting(3, oldestSince = now.minusHours(26)), facesMissing = 14, mailUnread = mail)
        Day.ADMIN -> TodayFacts(attendance = checkedIn, sites = SitesDay(notSent = 2, sent = 1, verified = 1, approved = 3), mailUnread = mail)
        Day.MANAGEMENT -> TodayFacts(toApprove = Waiting(5, oldestSince = now.minusHours(5)), sites = SitesDay(notSent = 2, sent = 1, verified = 1, approved = 3), chatUnread = chat, mailUnread = mail)
        Day.STAFF -> TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN, outsideSite = true), myRequest = MyRequest(RequestKind.LEAVE, RequestState.WAITING), chatUnread = chat)
        Day.EVENING -> TodayFacts(attendance = OwnAttendance(AttendanceState.OUT, LocalTime.of(17, 32)), team = TeamDay(24, 24, TeamState.APPROVED))
        Day.NEW_PERSON -> TodayFacts(setUp = false)
        Day.HOLIDAY -> supervisor.copy(holiday = true, returned = 0, chatUnread = 0)
        Day.OFFLINE -> supervisor.copy(online = false, waitingToSend = 3, asOf = now.minusMinutes(18), offlineHoursLeft = 3)
        Day.FAILED -> manager.copy(failed = listOf(Source.PURCHASES, Source.LEAVE), keyUnusedDays = 5)
        Day.QUIET -> TodayFacts(attendance = null, clockOffMinutes = -12)
    }
}

@Composable
fun TodayPreviewScreen(onOpen: (Lead) -> Unit, now: LocalDateTime = LocalDateTime.now(), open: Set<Lead> = Lead.entries.toSet()) {
    var day by rememberSaveable { mutableStateOf(Day.SUPERVISOR) }
    var retried by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        OutlineButton(
            "Role: ${day.label}",
            { day = Day.entries[(day.ordinal + 1) % Day.entries.size]; retried = false },
            Modifier.padding(horizontal = Look.Gap, vertical = 8.dp),
        )
        // "Try again" asks no server here: the stand-in shows the same made-up day with every check answered.
        val shown = facts(day, now).let { if (retried) it.copy(failed = emptyList()) else it }
        Box(Modifier.weight(1f)) { TodayScreen(day.who, shown, now, onOpen, onRefresh = { retried = true }, open = open) }
    }
}
