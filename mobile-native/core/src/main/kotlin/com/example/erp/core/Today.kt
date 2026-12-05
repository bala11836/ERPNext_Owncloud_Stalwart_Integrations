package com.example.erp.core

import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Today, the home screen (plan of 27 November 2026, finalised by the owner the same day). It answers three
 * questions in this order: what must I do now, what is waiting on me, what should I know.
 *
 * The rules here work from what the server says exists for this person ([TodayFacts]); they never look at a job
 * title. A card is made only when it applies, and it carries counts, never a name, an amount or a message.
 */
enum class AttendanceState { NOT_IN, IN, OUT }

data class OwnAttendance(val state: AttendanceState, val at: LocalTime? = null, val outsideSite: Boolean = false)

/**
 * [SENT]: every entry is sent and not all are approved yet, wherever the server sent them (engineer or approver).
 * [SOME_REJECTED]: every entry is sent and at least one was rejected.
 */
enum class TeamState { NOT_SENT, WITH_ENGINEER, SENT, SOME_REJECTED, APPROVED }

data class TeamDay(val marked: Int, val total: Int, val state: TeamState)

/** Things of one kind that wait for this person's decision. [deadline] is a day and a time, so an old copy never says "today" wrongly. */
data class Waiting(
    val count: Int, val sites: Int = 1, val oldestSince: LocalDateTime? = null, val deadline: LocalDateTime? = null,
    /** How many of them are due today or were due already; zero when that is not known. */
    val urgent: Int = 0,
    /** Every one of them waits for this person's fingerprint on the phone (`Approvals.signedHere`). */
    val signed: Boolean = true,
)

/**
 * The person's tasks that need them today, as the bar counts them (B51): each part is null when the setting leaves
 * it out of the count. Counts only: a task's title is written by people and never reaches Cockpit.
 */
data class TasksDay(val overdue: Int? = null, val dueToday: Int? = null, val toConfirm: Int? = null) {
    val count: Int get() = (overdue ?: 0) + (dueToday ?: 0) + (toConfirm ?: 0)
}

/**
 * My own open request and what the server may be asked about. Both are fixed lists with the words written here:
 * nothing the server writes freely reaches Today, so a name or an amount cannot arrive inside a sentence.
 */
enum class RequestKind(val label: String) { LEAVE("Leave"), EXPENSE("Expense claim"), ADVANCE("Advance"), OTHER("Request") }

enum class RequestState(val sentence: String, val word: String, val tone: Tone) {
    WAITING("waiting for approval.", "Waiting", Tone.WAITING),
    APPROVED("approved.", "Approved", Tone.GOOD),
    RETURNED("rejected.", "Rejected", Tone.WRONG),
}

data class MyRequest(val kind: RequestKind, val state: RequestState)

enum class Source(val label: String) { ATTENDANCE("attendance"), APPROVALS("approvals"), PURCHASES("purchases"), PAYMENTS("payments"), LEAVE("leave"), FACES("faces"), CHAT("chat"), MAIL("mail"), TASKS("tasks") }

data class SitesDay(val notSent: Int = 0, val sent: Int = 0, val verified: Int = 0, val approved: Int = 0) {
    val total: Int get() = notSent + sent + verified + approved
}

/** What the server (and the phone's own queue) say about this person's day. Null or zero: it does not apply. */
data class TodayFacts(
    val attendance: OwnAttendance? = null,
    val team: TeamDay? = null,
    val returned: Int = 0,
    val waitingToSend: Int = 0,
    val toVerify: Waiting? = null,
    val toApprove: Waiting? = null,
    val sites: SitesDay? = null,
    val facesMissing: Int = 0,
    val myRequest: MyRequest? = null,
    /** Null: the person has no Tasks place, or the tasks could not be read ([failed] then names them). */
    val tasks: TasksDay? = null,
    val chatUnread: Int = 0,
    /** Null: this person has no mailbox. */
    val mailUnread: Int? = null,
    val holiday: Boolean = false,
    /** False until the project manager has given this person a site. */
    val setUp: Boolean = true,
    /** What could not be asked just now. */
    val failed: List<Source> = emptyList(),
    val online: Boolean = true,
    /** When the numbers were last fetched; shown when the phone is offline. */
    val asOf: LocalDateTime? = null,
    /** Minutes the phone's clock differs from the server's. */
    val clockOffMinutes: Int = 0,
    val offlineHoursLeft: Int? = null,
)

enum class CardKind { MY_ATTENDANCE, MY_TEAM, RETURNED, WAITING_TO_SEND, TO_VERIFY, TO_APPROVE, MY_SITES, FACES_MISSING, MY_REQUESTS, CHAT, MAIL }

/**
 * Where a card leads (walk F5: every card opens its place). Null on a card: its screen is not built yet, so the card
 * is not a button. [TEAM_RECORDS]: My team at "My sent records". [TASKS]: the Tasks place (an alert of work given or
 * overdue; a real build has no Tasks yet, so the web).
 */
enum class Lead { INBOX, CHAT, MAIL, MY_ATTENDANCE, MY_TEAM, TEAM_RECORDS, FACES, TASKS }

enum class Tone { GOOD, CARE, WRONG, PLAIN, WAITING }

/**
 * The card at the top of Cockpit: how much waits for this person's decision. Counts and urgency only, never an amount
 * or a name (owner, 5 Dec 2026): those are shown inside Inbox, after the fingerprint. [open]: it has the button that
 * opens Inbox (nothing is signed by that tap); otherwise the count is not known, and its button reads again.
 */
data class Vault(val label: String, val figure: String, val lines: List<String>, val urgent: Int, val open: Boolean)

/** One line of the tasks card: a kind of task and how many, never a task's own words. */
data class TaskRow(val title: String, val line: String, val tone: Tone, val word: String)

data class Card(val kind: CardKind, val title: String, val line: String, val tone: Tone, val word: String, val lead: Lead? = null, val deadline: LocalDateTime? = null)

object Today {

    private fun many(count: Int, one: String, more: String) = if (count == 1) "1 $one" else "$count $more"

    private fun due(deadline: LocalDateTime?, now: LocalDateTime): String = when {
        deadline == null -> ""
        now.isAfter(deadline) -> " Was due ${Format.inSentence(deadline, now)}."
        deadline.toLocalDate() == now.toLocalDate() -> " Due today, ${Format.time(deadline)}."
        else -> " Due ${Format.inSentence(deadline, now)}."
    }

    /** Where the team's sheet is: the sentence, its tone and the pill's word. */
    private fun sent(state: TeamState): Triple<String, Tone, String> = when (state) {
        TeamState.NOT_SENT -> Triple("Not sent yet.", Tone.CARE, "Not sent")
        TeamState.WITH_ENGINEER -> Triple("Sent, with the engineer.", Tone.WAITING, "Sent")
        TeamState.SENT -> Triple("Sent for approval.", Tone.WAITING, "Sent")
        TeamState.SOME_REJECTED -> Triple("Sent. Some entries were rejected.", Tone.WRONG, "Rejected")
        TeamState.APPROVED -> Triple("Approved.", Tone.GOOD, "Approved")
    }

    /** The line of Cockpit's crew card, beside its figure ("24 / 28"): what the figure counts and where the sheet is, never the figure again. */
    fun crewLine(team: TeamDay): String = "Marked so far. " + sent(team.state).first

    /**
     * The letters on Cockpit's round account button: the first letters of the first two words of the person's name, in
     * capitals; one letter for one word. Null (a person glyph is drawn): no name is held, or only the sign-in address.
     */
    fun initials(name: String?): String? {
        val words = name?.takeIf { '@' !in it }?.split(Regex("\\s+"))?.filter { it.firstOrNull()?.isLetter() == true }.orEmpty()
        return words.take(2).joinToString("") { it.take(1).uppercase() }.ifEmpty { null }
    }

    /**
     * The cards for today, in order: anything with a deadline today first (the nearest first), then my own work,
     * then what waits for my decision, then what I should know. Nothing is listed that does not apply.
     */
    fun cards(facts: TodayFacts, now: LocalDateTime): List<Card> {
        val cards = mutableListOf<Card>()
        val own = facts.attendance
        if (own != null && !facts.holiday) {
            val time = own.at?.let(Format::time)
            val outside = if (own.outsideSite && own.state != AttendanceState.OUT) " You are outside the site." else ""
            cards += when (own.state) {
                AttendanceState.NOT_IN -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Not checked in yet.$outside", Tone.CARE, "Not checked in", Lead.MY_ATTENDANCE)
                AttendanceState.IN -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Checked in${time?.let { " at $it" }.orEmpty()}.$outside", Tone.GOOD, "Checked in", Lead.MY_ATTENDANCE)
                AttendanceState.OUT -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Checked out${time?.let { " at $it" }.orEmpty()}.", Tone.PLAIN, "Done", Lead.MY_ATTENDANCE)
            }
        }
        // A team without people, or more marked than there are people, is not a day the app can describe: no card.
        facts.team?.takeIf { !facts.holiday && it.total > 0 && it.marked in 0..it.total }?.let { team ->
            val (state, tone, word) = sent(team.state)
            cards += Card(CardKind.MY_TEAM, "My team today", "Marked ${team.marked} of ${team.total}. $state", tone, word, Lead.MY_TEAM)
        }
        if (facts.returned > 0) {
            cards += Card(CardKind.RETURNED, "Rejected", many(facts.returned, "entry was", "entries were") + " rejected.", Tone.WRONG, "${facts.returned}", Lead.TEAM_RECORDS)
        }
        if (facts.waitingToSend > 0) {
            cards += Card(CardKind.WAITING_TO_SEND, "Waiting to send", many(facts.waitingToSend, "thing is", "things are") + " saved on this phone and not sent yet.", Tone.WAITING, "${facts.waitingToSend}")
        }
        facts.toVerify?.takeIf { it.count > 0 }?.let {
            cards += Card(CardKind.TO_VERIFY, "To verify", many(it.count, "entry", "entries") + (if (it.sites > 0) " at " + many(it.sites, "site", "sites") else "") + "." + due(it.deadline, now), Tone.CARE, "${it.count}", Lead.INBOX, it.deadline)
        }
        facts.toApprove?.takeIf { it.count > 0 }?.let {
            val oldest = it.oldestSince?.let { since -> ", the oldest for ${Format.waiting(since, now)}" }.orEmpty()
            cards += Card(CardKind.TO_APPROVE, "To approve", "${it.count} waiting$oldest." + due(it.deadline, now), Tone.CARE, "${it.count}", Lead.INBOX, it.deadline)
        }
        // Face queue and access requests get no card until their own lists exist: Inbox holds neither (walk F5).
        facts.sites?.takeIf { it.total > 0 && !facts.holiday }?.let { sites ->
            val parts = listOfNotNull(
                "${sites.approved} approved".takeIf { sites.approved > 0 },
                "${sites.verified} verified".takeIf { sites.verified > 0 },
                "${sites.sent} sent".takeIf { sites.sent > 0 },
                "${sites.notSent} not sent yet".takeIf { sites.notSent > 0 },
            )
            val done = sites.approved == sites.total
            cards += Card(CardKind.MY_SITES, "My sites today", many(sites.total, "site", "sites") + ": " + parts.joinToString(", ") + ".", if (done) Tone.GOOD else Tone.PLAIN, if (done) "All approved" else "In progress")
        }
        if (facts.facesMissing > 0) {
            cards += Card(CardKind.FACES_MISSING, "Faces missing", many(facts.facesMissing, "worker has", "workers have") + " no face enrolled.", Tone.PLAIN, "${facts.facesMissing}", Lead.FACES)
        }
        facts.myRequest?.let { cards += Card(CardKind.MY_REQUESTS, "My requests", "${it.kind.label}: ${it.state.sentence}", it.state.tone, it.state.word) }
        if (facts.chatUnread > 0) cards += Card(CardKind.CHAT, "Chat", "${facts.chatUnread} unread.", Tone.PLAIN, "${facts.chatUnread}", Lead.CHAT)
        if ((facts.mailUnread ?: 0) > 0) cards += Card(CardKind.MAIL, "Mail", "${facts.mailUnread} unread.", Tone.PLAIN, "${facts.mailUnread}", Lead.MAIL)
        // A deadline today (or one already missed) goes first, the nearest first; everything else, also a deadline
        // on a later day, keeps the order above.
        fun urgent(card: Card) = card.deadline != null && !card.deadline.toLocalDate().isAfter(now.toLocalDate())
        return cards.sortedWith(compareBy<Card> { !urgent(it) }.thenBy { if (urgent(it)) it.deadline else null })
    }

    /**
     * Cockpit while someone is signed in (walk R3): only the attendance cards, from what My attendance and My team
     * read from the server ([own], [team]), so Cockpit never says other numbers than the screens behind it. Nothing
     * made up is added; a part that could not be read is named as failed, never shown as zero.
     * - My attendance: today's entry at the first check-in site (`Attendance.ownNow`); a rejected or unknown one has
     *   no card (My attendance says it).
     * - My team today: the first site the person supervises or checks (never a PM's), with the counts My team shows.
     * - Rejected: the team's rejected entries of My sent records (the person's own are not in it, walk R9).
     */
    fun fromServer(own: OwnFacts?, team: TeamFacts?): TodayFacts {
        val site = own?.sites?.firstOrNull()
        val days = own?.days
        val now = if (site != null && days != null) Attendance.ownNow(site, days) else null
        val entry = now?.entry
        val attendance = when {
            now == null -> null
            entry == null -> OwnAttendance(AttendanceState.NOT_IN).takeIf { now.action == OwnAction.CHECK_IN }
            EntryState.of(entry.state) !in setOf(EntryState.SUBMITTED, EntryState.APPROVED) -> null
            entry.checkOutTime != null -> OwnAttendance(AttendanceState.OUT, entry.checkOutTime.toLocalTime())
            else -> OwnAttendance(AttendanceState.IN, entry.checkInTime?.toLocalTime())
        }
        val marks = team?.sites?.firstOrNull { it.supervisor || it.verifier }?.takeIf { team.marks }
        val sheet = marks?.let { team.teams[it.name] }
        val teamDay = sheet?.let { s ->
            val counts = Attendance.counts(s)
            val state = when {
                counts.sent < counts.total -> TeamState.NOT_SENT
                s.workers.any { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED } -> TeamState.SOME_REJECTED
                s.workers.all { EntryState.of(it.state) == EntryState.APPROVED } -> TeamState.APPROVED
                else -> TeamState.SENT
            }
            TeamDay(counts.marked, counts.total, state)
        }
        val records = Attendance.sentRecords(team?.records, team?.employee)
        val failed = own == null || own.sites == null || own.days == null || team == null || team.records == null || (marks?.shiftNow != null && sheet == null)
        return TodayFacts(
            attendance = attendance, team = teamDay,
            returned = records.orEmpty().count { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED },
            failed = if (failed) listOf(Source.ATTENDANCE) else emptyList(),
            online = own?.online != false && team?.online != false,
        )
    }

    /**
     * [facts] with what waits in the server's Inbox ([items]; null: the list could not be read, which is named as
     * failed and never shown as zero). To verify: the entries that wait for the person's check; to decide: everything
     * else the list holds. Counts, the oldest wait and the nearest deadline only.
     */
    fun withInbox(facts: TodayFacts, items: List<WaitingItem>?, now: LocalDateTime): TodayFacts {
        if (items == null) return facts.copy(failed = facts.failed + Source.APPROVALS)
        fun waiting(of: List<WaitingItem>) = of.takeIf { it.isNotEmpty() }?.let { list ->
            Waiting(
                list.size, sites = 0, oldestSince = list.mapNotNull { it.since }.minOrNull(), deadline = list.mapNotNull { it.deadline }.minOrNull(),
                urgent = list.count { it.deadline != null && !it.deadline.toLocalDate().isAfter(now.toLocalDate()) },
                signed = list.all(Approvals::signedHere),
            )
        }
        val (verify, decide) = items.partition { it.reason == "verify" }
        return facts.copy(toVerify = waiting(verify), toApprove = waiting(decide))
    }

    /** [facts] with the person's tasks ([lists]; null: they could not be read), counted as the bar counts them ([parts], B51). */
    fun withTasks(facts: TodayFacts, lists: TaskLists?, now: LocalDateTime, parts: List<String>): TodayFacts {
        if (lists == null) return facts.copy(failed = facts.failed + Source.TASKS)
        fun part(name: String) = if (name in parts) Tasks.count(lists, now.toLocalDate(), listOf(name)) else null
        return facts.copy(tasks = TasksDay(part("overdue"), part("today"), part("to_confirm")))
    }

    /**
     * The vault card, only when it has something to say: something waits (the count, one line per kind, how many are
     * urgent, the button to Inbox); or the count is not known, under a plain label and never as zero: the list could
     * not be read, without a connection ("Offline") or with one ("Approvals"), each with the button that reads again.
     * Nothing waits: no card at all (null); the status line and the empty line say it. The lines are those of the two
     * Inbox cards, so they hold counts, waits and deadlines only.
     *
     * A list that is held is always counted, also without a connection: it is the list the bar's number is the size
     * of, so the card and the bar never differ; the card then says it is as last read and claims nothing newer.
     * The label says "fingerprint" only when everything counted waits for one here; otherwise "Waiting for you".
     */
    fun vault(facts: TodayFacts, now: LocalDateTime): Vault? {
        val waiting = listOfNotNull(facts.toVerify, facts.toApprove).filter { it.count > 0 }
        val count = waiting.sumOf { it.count }
        return when {
            Source.APPROVALS in facts.failed && !facts.online -> Vault("Offline", "Not known", listOf("No connection. The number shows when the phone is connected again."), 0, false)
            // Said once, here: the card names what could not be read and carries "Try again" itself.
            Source.APPROVALS in facts.failed -> Vault("Approvals", "Could not be read", emptyList(), 0, false)
            count == 0 -> null
            else -> Vault(
                if (waiting.all { it.signed }) "Waiting for fingerprint" else "Waiting for you", "$count waiting",
                cards(facts.copy(holiday = false), now).filter { it.kind == CardKind.TO_VERIFY || it.kind == CardKind.TO_APPROVE }
                    .map { (if (it.kind == CardKind.TO_VERIFY) "To verify: " else "To decide: ") + it.line } +
                    listOfNotNull("As last read. No connection.".takeIf { !facts.online }),
                waiting.sumOf { it.urgent }, true,
            )
        }
    }

    /** The lines of the tasks card, the most pressing first; none when no task needs the person today. */
    fun taskRows(day: TasksDay): List<TaskRow> = listOfNotNull(
        day.overdue?.takeIf { it > 0 }?.let { TaskRow("Overdue", many(it, "task is", "tasks are") + " past the due date.", Tone.WRONG, "$it late") },
        day.dueToday?.takeIf { it > 0 }?.let { TaskRow("Due today", many(it, "task", "tasks") + " to finish today.", Tone.CARE, "$it today") },
        day.toConfirm?.takeIf { it > 0 }?.let { TaskRow("To confirm", many(it, "task waits", "tasks wait") + " for your confirmation.", Tone.WAITING, "$it") },
    )

    /** The one status line under the date. */
    fun status(facts: TodayFacts, now: LocalDateTime): Pair<Tone, String> = when {
        !facts.online -> {
            val waiting = if (facts.waitingToSend > 0) ": " + many(facts.waitingToSend, "thing waits", "things wait") + " to be sent" else ""
            val age = facts.asOf?.let { ". The numbers are as of ${Format.inSentence(it, now)}" }.orEmpty()
            Tone.PLAIN to "No connection$waiting$age."
        }
        kotlin.math.abs(facts.clockOffMinutes) >= 5 ->
            Tone.CARE to "Your phone's clock is ${kotlin.math.abs(facts.clockOffMinutes)} minutes ${if (facts.clockOffMinutes > 0) "ahead" else "behind"}. Attendance uses the server's time."
        // Never "Up to date" above "Could not check" (walk F14).
        facts.failed.isNotEmpty() -> Tone.CARE to "Some numbers could not be checked."
        else -> Tone.GOOD to "Up to date."
    }

    /**
     * Things that cost access if ignored. (No "not opened for N days" here: an app on screen was just opened; S34
     * signs in again at the opening after `key_unused_days`, second review of b5014ac8.)
     */
    fun warnings(facts: TodayFacts): List<String> = listOfNotNull(
        facts.offlineHoursLeft?.takeIf { !facts.online && it > 0 }?.let { "Without a connection the app opens for ${many(it, "more hour", "more hours")}." },
        "Without a connection the app will not open again. Connect before you close it.".takeIf { !facts.online && facts.offlineHoursLeft != null && facts.offlineHoursLeft <= 0 },
    )

    /**
     * What is said when there is no card. "Nothing is waiting" is said only when everything could be checked just
     * now: a source that failed is named instead ([TodayFacts.failed]), and without a connection nothing is
     * claimed at all (the status line says "No connection"). Never an all-clear the app cannot stand behind.
     */
    fun emptyLine(facts: TodayFacts): String? = when {
        !facts.setUp -> "You are set up. Your site and your team appear here when the project manager adds you."
        facts.failed.isNotEmpty() -> null
        !facts.online -> null
        facts.holiday -> "Today is a holiday for your site. Nothing is waiting for you."
        else -> "Nothing is waiting for you today."
    }

    /** What could not be checked, by name; [said]: sources a card of the page already names (the vault card: approvals). */
    fun failedLine(facts: TodayFacts, said: Set<Source> = emptySet()): String? = (facts.failed - said).takeIf { it.isNotEmpty() }?.let { failed -> "Could not check: ${failed.joinToString(", ") { it.label }}. What is shown may be incomplete." }
}
