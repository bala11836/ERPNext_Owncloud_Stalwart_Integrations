package com.example.erp.core

import java.time.LocalDateTime

/*
 * "Heads and administrators" (owner and MD, 27 December 2026; the server's `custom_hr/installed.py`): the owner, and before the
 * handover the first administrator, sees who is HR Head, administrator or head of a department, chooses a person and takes one
 * off; a new owner confirms the list once. These are the highest rights there are: each step is signed, and the server decides
 * everything again at each call. An account name is only sent, never shown: a sign-in name and the department tell people apart.
 *
 * Path table (one test per row in InstalledTest, named by its number):
 *
 * | #    | Part              | Valid row                                                  | Invalid row / edge                                  |
 * |------|-------------------|------------------------------------------------------------|-----------------------------------------------------|
 * | IN1  | the list          | `items` with `mark`                                        | no list: null; a damaged row: left out and said,    |
 * |      |                   |                                                            | and such a list can never be confirmed              |
 * | IN2  | whom to choose    | `people`, `departments` of `installed_choices`             | a damaged one: left out and said; two people whom   |
 * |      |                   |                                                            | nothing tells apart: neither can be chosen          |
 * | IN3  | a department      | its label                                                  | two of one label, or not in the list: record name   |
 * | IN4  | times             | with a "T" or a blank                                      | none: from before the list; damaged: IN1            |
 * | IN5  | the marks of a row| each in its own words                                      | "take one off" never while it is allowed            |
 * | IN6  | the question      | person, role and department; the HR Head's what they see;  |                                                     |
 * |      |                   | "Until the handover only." for the caller themselves       | nobody else                                         |
 * | IN7  | what is sent      | `department` only for a head; the `mark` of the list shown |                                                     |
 * | IN8  | a refusal         | the server's agreed sentence for the codes of [SAID]       | any other: one general sentence, never the code     |
 * |      | too late          |                                                            | never "nothing was changed" (as in Mailboxes)       |
 * | IN9  | the second look   | the same words, person, department, row or mark            | anything else: nothing is signed                    |
 * | IN10 | never kept        | the three steps are signed and only sent while their page  | the two readings are not signed; none is kept       |
 * |      |                   | is open (SignedDecision.NOT_RESENT)                        |                                                     |
 */

enum class InstalledRole(val server: String, val words: String) {
    HR_HEAD("hr_head", "HR Head"), ADMINISTRATOR("administrator", "Administrator"), HEAD("department_head", "Head of a department")
}

/** One role of one person. [department]: its record name, for a head only; [by], [at]: null when not known; [both]: the same person holds the other role too. */
data class InstalledRow(
    val role: InstalledRole, val user: String, val name: String, val department: String?, val by: String?, val at: LocalDateTime?,
    val enabled: Boolean, val owner: Boolean, val unknown: Boolean, val both: Boolean, val untilHandover: Boolean, val sameName: Boolean, val wasHrHead: Boolean,
)

/** What ended by itself at the handover. */
data class InstalledEnd(val name: String, val department: String)

/** [department]: the record name of where they work. */
data class InstalledPerson(val user: String, val name: String, val department: String?, val signIn: String?)

data class InstalledDepartment(val name: String, val label: String)

/** [mark]: of exactly these [rows]; [self]: the caller's account while they may choose themselves as HR Head; [unread], [choicesUnread]: a part could not be read. */
data class InstalledLists(
    val rows: List<InstalledRow>, val mark: String?, val toConfirm: Boolean, val noHrHead: Boolean, val self: String?,
    val setupLine: String?, val noTopLine: String?, val ended: List<InstalledEnd>, val unread: Boolean,
    val people: List<InstalledPerson>, val departments: List<InstalledDepartment>, val choicesUnread: Boolean,
) {
    /** IN1: a row left out would be a person the owner did not see. */
    val confirmable: Boolean get() = toConfirm && !unread && mark != null
}

object Installed {
    private const val API = "erpnext_drive_integrations.custom_hr.installed."
    const val LIST = API + "installed_list"
    const val CHOICES = API + "installed_choices"
    const val GIVE = API + "installed_give"
    const val TAKE = API + "installed_take"
    const val CONFIRM = API + "installed_confirm"

    /** Agreed (owner and MD, 27 December 2026), as every sentence below without a mark. */
    const val TITLE = "Heads and administrators"
    const val CHOOSE_ONE = "Choose a person"
    const val CHOOSE = "Choose"
    const val TAKE_OFF = "Take off"
    const val CANCEL = Mailboxes.CANCEL
    const val BACK = "Back"
    const val KNOW_THEM = "These people were chosen before you became the owner. Do you know them all?"
    const val CONFIRM_LIST = "Yes, confirm the list"
    const val LATER = "Later"
    const val NO_HR_HEAD = "There is no HR Head. Choose one."
    const val UNTIL_HANDOVER = "Until the handover only."
    const val TWO_ROLES = "One person cannot be administrator and HR Head. Choose another person. Nothing was changed."
    const val YOU_ARE_ADMINISTRATOR = "You are now the administrator, because the last one left."

    const val ROW = "Who is HR Head, head of a department or administrator. Choose or take off." // NEW TEXT, needs both words
    const val CONFIRMED = "The list is confirmed." // NEW TEXT, needs both words
    const val OWNER = "Owner" // NEW TEXT, needs both words
    const val UNKNOWN = "Was not chosen in the app. Choose this person again or take them off." // NEW TEXT, needs both words
    const val OFF = "Cannot sign in at the moment." // NEW TEXT, needs both words
    const val BOTH = "The same person is administrator and HR Head. Take one off." // NEW TEXT, needs both words
    const val SAME_NAME = "Another person on this list has the same name." // NEW TEXT, needs both words
    const val WAS_HR_HEAD = "Was the HR Head before. One person cannot be both." // NEW TEXT, needs both words
    const val BEFORE = "Chosen before this list began." // NEW TEXT, needs both words
    const val NOT_SIGNED_IN = "Has not signed in yet." // NEW TEXT, needs both words
    const val LOOKS_THE_SAME = "Another person looks the same here. Choose this person after their first sign-in." // NEW TEXT, needs both words
    const val SEARCH_PERSON = "Search a name or department" // NEW TEXT, needs both words
    const val SEARCH_DEPARTMENT = "Search a department" // NEW TEXT, needs both words
    const val NO_DEPARTMENT = "No department with this name." // NEW TEXT, needs both words

    /** As on the page "Mailboxes", marked there. */
    const val READING = Mailboxes.READING
    const val UNREAD_ROW = Mailboxes.UNREAD_ROW
    const val NO_PERSON = Mailboxes.NO_PERSON
    const val CHANGED = Mailboxes.CHANGED
    const val TOO_LATE = Mailboxes.TOO_LATE
    const val NOT_DONE = Mailboxes.NOT_DONE
    const val NO_ANSWER_YET = Mailboxes.NO_ANSWER_YET

    private const val UNREADABLE = "The answer could not be read. Read the list again."

    /** Whole on a page: a name is never cut. */
    private fun safe(text: String) = Mailboxes.address(text)

    // ---------- the list ----------

    /** IN3: the label, where it names one department only; else the record name. */
    fun department(lists: InstalledLists, record: String): String {
        val label = lists.departments.firstOrNull { it.name == record }?.label ?: return safe(record)
        return safe(if (lists.departments.count { it.label.equals(label, ignoreCase = true) } == 1) label else record)
    }

    fun rowTitle(lists: InstalledLists, row: InstalledRow): String = safe(row.name) + row.department?.let { ", ${department(lists, it)}" }.orEmpty()

    /** IN2: what tells two people of one name apart, as far as the list of people knows this one. */
    fun rowSignIn(lists: InstalledLists, row: InstalledRow): String? = lists.people.firstOrNull { it.user.equals(row.user, ignoreCase = true) }?.let(::signIn)

    fun chosen(row: InstalledRow): String = when {
        row.unknown -> UNKNOWN
        row.at == null -> BEFORE
        row.by == null -> "Chosen on ${Format.date(row.at.toLocalDate())}." // NEW TEXT, needs both words
        else -> "Chosen by ${safe(row.by)} on ${Format.date(row.at.toLocalDate())}." // NEW TEXT, needs both words
    }

    /** IN5: what the owner should look at, one sentence each. */
    fun marks(row: InstalledRow): List<String> = listOfNotNull(
        OFF.takeIf { !row.enabled }, UNTIL_HANDOVER.takeIf { row.untilHandover }, BOTH.takeIf { row.both && !row.untilHandover },
        SAME_NAME.takeIf { row.sameName && !row.both }, WAS_HR_HEAD.takeIf { row.wasHrHead },
    )

    fun endedLine(lists: InstalledLists, end: InstalledEnd): String =
        "${safe(end.name)} is no longer the head of ${department(lists, end.department)}. It ended at the handover." // NEW TEXT, needs both words

    // ---------- choosing ----------

    fun personTitle(person: InstalledPerson): String = safe(person.name)

    private fun signIn(person: InstalledPerson) = person.signIn?.let { "Sign-in name: ${safe(it)}" } ?: NOT_SIGNED_IN // NEW TEXT, needs both words

    /** IN2: shown wherever the person is chosen, the page before the fingerprint too. */
    fun personText(lists: InstalledLists, person: InstalledPerson): String = listOfNotNull(person.department?.let { department(lists, it) }, signIn(person)).joinToString("\n")

    /** IN2: the wrong one of two would get the rights. */
    fun offered(lists: InstalledLists, person: InstalledPerson): Boolean = person.signIn != null || lists.people.count {
        safe(it.name).equals(safe(person.name), ignoreCase = true) && personText(lists, it) == personText(lists, person)
    } == 1

    fun findPerson(lists: InstalledLists, typed: String): List<InstalledPerson> = typed.trim().let { word ->
        lists.people.filter { person -> listOfNotNull(person.name, person.signIn, person.department?.let { department(lists, it) }).any { it.contains(word, ignoreCase = true) } }
    }

    fun findDepartment(lists: InstalledLists, typed: String): List<InstalledDepartment> = typed.trim().let { word ->
        lists.departments.filter { it.label.contains(word, ignoreCase = true) || it.name.contains(word, ignoreCase = true) }
    }

    fun whatShouldBe(person: InstalledPerson): String = "What should ${safe(person.name)} be?"

    fun whichDepartment(person: InstalledPerson): String = "Which department does ${safe(person.name)} head?"

    /** IN6. [record]: the department's record name, for a head. */
    fun question(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String {
        val name = safe(person.name)
        return when (role) {
            InstalledRole.HEAD -> "$name will be the head of ${department(lists, record.orEmpty())}."
            InstalledRole.HR_HEAD -> "$name will be the HR Head. This person sees everybody's pay and personal records."
            InstalledRole.ADMINISTRATOR -> "$name will be an administrator. This person can change settings and accounts." // NEW TEXT, needs both words
        }
    }

    /** IN6: what the first administrator chooses for themselves ends at the handover. */
    fun untilHandover(lists: InstalledLists, person: InstalledPerson, role: InstalledRole): String? =
        UNTIL_HANDOVER.takeIf { role != InstalledRole.ADMINISTRATOR && person.user.equals(lists.self, ignoreCase = true) }

    /** The fingerprint question's line: all that the page says. */
    fun signs(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String =
        listOfNotNull(question(lists, person, role, record), untilHandover(lists, person, role), signIn(person)).joinToString(" ").replace("\u200B", "")

    fun takeQuestion(lists: InstalledLists, row: InstalledRow): String {
        val name = safe(row.name)
        return when (row.role) {
            InstalledRole.HEAD -> "Take $name off as head of ${department(lists, row.department.orEmpty())}?"
            InstalledRole.HR_HEAD -> "Take $name off as HR Head?" // NEW TEXT, needs both words
            InstalledRole.ADMINISTRATOR -> "Take $name off as administrator?" // NEW TEXT, needs both words
        }
    }

    fun takeSigns(lists: InstalledLists, row: InstalledRow): String = listOfNotNull(takeQuestion(lists, row), rowSignIn(lists, row)).joinToString(" ").replace("\u200B", "")

    /** IN7: of a person to choose and of one to take off. */
    fun args(user: String, role: InstalledRole, record: String?): Map<String, String?> = buildMap {
        put("user", user)
        put("role", role.server)
        if (role == InstalledRole.HEAD) put("department", record)
    }

    fun confirmArgs(lists: InstalledLists): Map<String, String?> = mapOf("mark" to lists.mark)

    /** One request ID for one decision: another person, role, department or list is another one. */
    fun key(method: String, args: Map<String, String?>): String = Mailboxes.key(method, args)

    // ---------- IN9: read once more before the fingerprint; null: as it was ----------

    fun giveMoved(was: InstalledLists, now: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String? = CHANGED.takeUnless {
        person in now.people && offered(now, person) && (role != InstalledRole.HEAD || now.departments.any { it.name == record }) &&
            signs(now, person, role, record) == signs(was, person, role, record) && personText(now, person) == personText(was, person)
    }

    fun takeMoved(was: InstalledLists, now: InstalledLists, row: InstalledRow): String? = CHANGED.takeUnless { row in now.rows && takeSigns(now, row) == takeSigns(was, row) }

    fun confirmMoved(was: InstalledLists, now: InstalledLists): String? = CHANGED.takeUnless { now.confirmable && now.mark == was.mark && now.rows == was.rows }

    // ---------- answers ----------

    private fun done(fields: Map<String, String?>, words: String) = if (fields["code"] == "done") true to words else false to UNREADABLE

    fun given(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?, fields: Map<String, String?>): Pair<Boolean, String> {
        val name = safe(person.name)
        return done(
            fields,
            when (role) {
                InstalledRole.HEAD -> "$name is now the head of ${department(lists, record.orEmpty())}."
                InstalledRole.HR_HEAD -> "$name is now the HR Head." // NEW TEXT, needs both words
                InstalledRole.ADMINISTRATOR -> "$name is now an administrator."
            },
        )
    }

    fun taken(lists: InstalledLists, row: InstalledRow, fields: Map<String, String?>): Pair<Boolean, String> {
        val name = safe(row.name)
        val words = when (row.role) {
            InstalledRole.HEAD -> "$name is no longer the head of ${department(lists, row.department.orEmpty())}." // NEW TEXT, needs both words
            InstalledRole.HR_HEAD -> "$name is no longer the HR Head." // NEW TEXT, needs both words
            InstalledRole.ADMINISTRATOR -> "$name is no longer an administrator."
        }
        return done(fields, words + if (fields["owner_is_administrator"] == "true") " $YOU_ARE_ADMINISTRATOR" else "")
    }

    fun confirmed(fields: Map<String, String?>): Pair<Boolean, String> = done(fields, CONFIRMED)

    /** IN8: the codes whose agreed sentence the server sends itself (its `owner_rules.py`). */
    internal val SAID: Set<String> = setOf(
        "owner_only", "not_allowed", "phone_only", "owner_phone_only", "phone_not_confirmed", "signature_needed", "two_roles", "already_admin", "not_admin", "already_paused",
        "not_found", "person_inactive", "role_profile", "administrator_protected", "admin_paused", "last_admin", "no_owner", "owner_phone_needed", "request_too_old", "server_only", "owner_record_unreadable",
    )

    /** Refused only for its time: an earlier try of the same decision, whose answer was lost, may have been carried out. */
    private val LATE = SignedDecision.STALE_CODES + SignedDecision.EXPIRED_CODE

    /** The refusals of every approval that the app words as on its other pages. */
    private val AS_ELSEWHERE = setOf("no_check_in", "away_today", "key_suspended", "signin_service_error")

    /** Nothing is wrong with what was chosen: the page stays for another try. After every other refusal the list is read again. */
    fun stays(code: String?): Boolean = code == "signin_service_error"

    private fun sentence(said: String?) = said?.takeIf { ' ' in it.trim() }

    /** IN8: a refused step in words. [said]: the server's own sentence, taken for the codes of [SAID] only: any other may hold a name. */
    fun refusal(code: String?, said: String?): String = when (code) {
        in SAID -> sentence(said) ?: if (code == "two_roles") TWO_ROLES else SignedDecision.sentence(code)
        in LATE -> TOO_LATE
        in AS_ELSEWHERE -> AdminPhone.refusal(code)
        else -> SignedDecision.sentence(code) ?: Requests.sentence(code)
    } ?: NOT_DONE

    /** IN8: why the list is not shown; null: no refusal with words of its own. */
    fun listRefusal(code: String?, said: String?): String? = when (code) {
        "phone_only" -> "Open this on your key phone."
        "signin_service_error" -> Mailboxes.SIGN_IN_SERVICE
        in SAID -> sentence(said) ?: NOT_DONE
        else -> null
    }

    // ---------- IN1, IN2: the answers ----------

    /** `installed_list`'s and `installed_choices`' answers; [items], [ended], [people] and [departments] as plain values. Null when they are no such answers. */
    fun read(fields: Map<String, String?>, items: Any?, ended: Any?, people: Any?, departments: Any?): InstalledLists? {
        val all = items as? List<*> ?: return null
        val everybody = people as? List<*> ?: return null
        val places = departments as? List<*> ?: return null
        val over = ended as? List<*> ?: emptyList<Any?>()
        val rows = all.mapNotNull(::row)
        val ends = over.mapNotNull(::end)
        val persons = everybody.mapNotNull(::person)
        val known = places.mapNotNull(::place)
        fun line(key: String) = fields[key]?.let(Inbox::clean)?.takeIf { it.isNotBlank() }
        return InstalledLists(
            rows, fields["mark"]?.trim()?.takeIf { it.isNotEmpty() }, toConfirm = fields["to_confirm"] == "true", noHrHead = fields["no_hr_head"] == "true",
            self = fields["both_until_handover"]?.trim()?.takeIf { it.isNotEmpty() }, setupLine = line("setup_line"), noTopLine = line("no_top_line"), ended = ends,
            unread = rows.size + ends.size < all.size + over.size, people = persons, departments = known, choicesUnread = persons.size + known.size < everybody.size + places.size,
        )
    }

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    private fun row(item: Any?): InstalledRow? {
        val row = item as? Map<*, *> ?: return null
        val role = InstalledRole.entries.firstOrNull { it.server == row["role"] } ?: return null
        val record = row.text("department")
        if ((role == InstalledRole.HEAD) != (record != null)) return null
        // IN4: a time that cannot be read is not the same as none.
        val at = PersonalRecords.time(row.text("at"))
        if (at == null && row["at"] != null) return null
        fun yes(key: String) = row[key] as? Boolean
        return InstalledRow(
            role, row.text("user") ?: return null, row.text("full_name") ?: return null, record, row.text("by_name"), at,
            enabled = yes("enabled") ?: return null, owner = yes("owner") ?: return null, unknown = yes("unknown") ?: return null, both = row["both_roles"] != null,
            untilHandover = yes("until_handover") ?: return null, sameName = yes("same_name") ?: return null, wasHrHead = yes("was_hr_head") ?: return null,
        )
    }

    private fun end(item: Any?): InstalledEnd? {
        val row = item as? Map<*, *> ?: return null
        return InstalledEnd(row.text("full_name") ?: return null, row.text("department") ?: return null)
    }

    private fun person(item: Any?): InstalledPerson? {
        val row = item as? Map<*, *> ?: return null
        return InstalledPerson(row.text("user") ?: return null, row.text("full_name") ?: return null, row.text("department"), row.text("sign_in_name"))
    }

    private fun place(item: Any?): InstalledDepartment? {
        val row = item as? Map<*, *> ?: return null
        return InstalledDepartment(row.text("name") ?: return null, row.text("label") ?: return null)
    }
}
