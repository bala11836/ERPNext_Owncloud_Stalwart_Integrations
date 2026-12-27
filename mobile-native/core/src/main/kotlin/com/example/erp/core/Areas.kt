package com.example.erp.core

import java.time.ZoneId

/*
 * "Who can see <area>" (owner and MD, 27 December 2026; the server's `team_tasks/areas.py`): the head of a department, the
 * project manager of a project, and for the high-level groups the HR Head, see whom they let into their area, let somebody
 * in, take somebody out, and answer once who of the earlier people may stay. It opens reading the tasks and being in the chat
 * rooms, nothing else. Each step is signed, and the server decides everything again at each call.
 *
 * Path table (one test per row in AreasTest, named by its number):
 *
 * | #    | Part              | Valid row                                                  | Invalid row / edge                                  |
 * |------|-------------------|------------------------------------------------------------|-----------------------------------------------------|
 * | AR1  | the list          | `on` with `areas` and `people`                             | `on` missing or false: no area; no list: null;      |
 * |      |                   |                                                            | a damaged row: left out and said                    |
 * | AR2  | held, or no words | kinds `department`, `project`, `group`                     | `manager`, `level`, a `site:` group, an unknown     |
 * |      |                   |                                                            | kind, `placed`, `rooms`, `history`: nothing at all  |
 * | AR3  | an area's name    | its label; a project as "project <label>"                  | two of one kind and label: the record name          |
 * | AR4  | who let them in   | the day at the site                                        | no zone or no time: no day                          |
 * | AR5  | the question      | what they will see, by the kind of area                    |                                                     |
 * | AR6  | who may be chosen | in a group the owner decides about HR Heads only, and the  | never oneself; nobody who is let in already         |
 * |      |                   | HR Head about everybody else                               |                                                     |
 * | AR7  | two of one name   | the account beside the name, in the signed line too        | nobody else's account is shown                      |
 * | AR8  | the first day     | exactly the tapped names, as JSON text                     | an untapped name is not sent: it is asked again     |
 * | AR9  | a refusal         | the server's agreed sentence                               | any other: one general sentence, never the code     |
 * | AR10 | the second look   | the same area, people, question and person                 | anything else: nothing is signed                    |
 * | AR11 | never kept        | the three steps are signed and only sent while their page  | the reading is not signed; none is kept             |
 * |      |                   | is open (SignedDecision.NOT_RESENT)                        |                                                     |
 */

enum class AreaKind(val server: String) { DEPARTMENT("department"), PROJECT("project"), GROUP("group") }

/** [user]: the account, sent, and shown only where two people have one name. */
data class AreaPerson(val user: String, val name: String)

/** Somebody who was let in: [by] whom, [at] in seconds; null when not known. */
data class AreaGuest(val who: AreaPerson, val by: String?, val at: Long?)

/** [area]: the record name, sent; [waiting]: could see it until the rule began, and nobody has answered yet. */
data class Area(val kind: AreaKind, val area: String, val label: String, val people: List<AreaGuest>, val waiting: List<AreaPerson>)

/** Whom one may let in. [ownerDecides]: an HR Head, whose place in a group is the owner's decision. */
data class AreaChoice(val who: AreaPerson, val ownerDecides: Boolean)

/** [me]: the signed-in account, null when not known (the server refuses it then); [owner]: the caller answers as the owner; [unread]: a part could not be read. */
data class AreaLists(val areas: List<Area>, val people: List<AreaChoice>, val me: String?, val owner: Boolean, val unread: Boolean = false)

object Areas {
    private const val API = "erpnext_drive_integrations.team_tasks.areas."
    const val LIST = API + "areas_list"
    const val LET = API + "area_let_in"
    const val TAKE = API + "area_take_back"
    const val ANSWER = API + "area_answer"

    /** Agreed (owner and MD, 27 December 2026), as every sentence below without a mark. */
    const val LET_SOMEBODY = "Let somebody in"
    const val LET_IN = "Let in"
    const val KEEP = "Keep"
    const val TAKE_OUT = "Take out"
    const val CANCEL = Mailboxes.CANCEL
    const val BACK = Installed.BACK

    const val TITLE = "Who can see my areas" // NEW TEXT, needs both words
    const val ROW = "Let somebody see your department, project or group, or take them out." // NEW TEXT, needs both words
    const val NOBODY = "You have let nobody in." // NEW TEXT, needs both words
    const val SEARCH = "Search a name" // NEW TEXT, needs both words
    const val SAVED = "Your answer is saved." // NEW TEXT, needs both words

    /** As on the pages before this one, marked there. */
    const val CONFIRM = ComputerChanges.CONFIRM
    const val READING = Mailboxes.READING
    const val UNREAD_ROW = Mailboxes.UNREAD_ROW
    const val NO_PERSON = Mailboxes.NO_PERSON
    const val CHANGED = Mailboxes.CHANGED
    const val TOO_LATE = Mailboxes.TOO_LATE
    const val NOT_DONE = Mailboxes.NOT_DONE
    const val NO_ANSWER_YET = Mailboxes.NO_ANSWER_YET

    private const val UNREADABLE = "The answer could not be read. Read the list again."

    /** The server takes at most this many names in one answer; the others are asked about after it. */
    const val MOST = 200

    /** AR2: a field site of no project stands among the groups, and only takes `placed`. */
    private const val SITE = "site:"

    /** Whole on a page: a name is never cut. */
    private fun safe(text: String) = Mailboxes.address(text)

    private fun String.oneLine() = replace("\u200B", "")

    // ---------- the area ----------

    /** AR3. */
    fun place(lists: AreaLists, area: Area): String {
        val twins = lists.areas.count { it.kind == area.kind && it.label.equals(area.label, ignoreCase = true) }
        val name = safe(if (twins > 1) area.area else area.label)
        return if (area.kind == AreaKind.PROJECT) "project $name" else name
    }

    fun title(lists: AreaLists, area: Area): String = "Who can see ${place(lists, area)}"

    /** Their own place is not in the answer, so the page says so; a group has nobody of its own. */
    fun ownPeople(lists: AreaLists, area: Area): String? =
        if (area.kind == AreaKind.GROUP) null else "People who belong to ${place(lists, area)} are not on this list." // NEW TEXT, needs both words

    fun name(who: AreaPerson): String = safe(who.name)

    /** AR7: null where the name says who it is. */
    fun account(lists: AreaLists, area: Area, who: AreaPerson): String? {
        val others = lists.people.map { it.who } + area.people.map { it.who } + area.waiting
        return safe(who.user).takeIf { others.any { !it.user.equals(who.user, ignoreCase = true) && name(it).equals(name(who), ignoreCase = true) } }
    }

    /** AR4. */
    fun guest(row: AreaGuest, zone: ZoneId?): String {
        val by = row.by ?: return "${name(row.who)}."
        val day = Mailboxes.at(row.at, zone)?.let { " on ${Format.date(it.toLocalDate())}" }.orEmpty()
        return "${name(row.who)}. Let in by ${safe(by)}$day."
    }

    // ---------- AR6: about whom this person decides here ----------

    private fun decides(lists: AreaLists, area: Area, who: AreaPerson): Boolean =
        !who.user.equals(lists.me, ignoreCase = true) &&
            (area.kind != AreaKind.GROUP || lists.owner == lists.people.any { it.ownerDecides && it.who.user.equals(who.user, ignoreCase = true) })

    fun offered(lists: AreaLists, area: Area): List<AreaPerson> = lists.people.map { it.who }.filter { who ->
        decides(lists, area, who) && area.people.none { it.who.user.equals(who.user, ignoreCase = true) }
    }

    fun mayTakeOut(lists: AreaLists, area: Area, row: AreaGuest): Boolean = decides(lists, area, row.who)

    /** Who is asked about on the first day; one answer is all or nothing, so nobody whom the server would refuse. */
    fun asked(lists: AreaLists, area: Area): List<AreaPerson> = area.waiting.filter { decides(lists, area, it) }.take(MOST)

    fun find(lists: AreaLists, area: Area, typed: String): List<AreaPerson> = typed.trim().let { word ->
        offered(lists, area).filter { who -> listOfNotNull(who.name, account(lists, area, who)?.oneLine()).any { it.contains(word, ignoreCase = true) } }
    }

    // ---------- the questions; [signs]: the fingerprint question's line, all that the page says ----------

    /** AR5. */
    fun question(lists: AreaLists, area: Area, who: AreaPerson): String = when (area.kind) {
        AreaKind.DEPARTMENT -> "${name(who)} will see all tasks and chat rooms of ${place(lists, area)}, in every project."
        AreaKind.PROJECT -> "${name(who)} will see all tasks and chat rooms of ${place(lists, area)}."
        AreaKind.GROUP -> "${name(who)} will be in the chat room ${place(lists, area)} and can read its earlier messages." // NEW TEXT, needs both words
    }

    fun takeQuestion(lists: AreaLists, area: Area, who: AreaPerson): String = "Take ${name(who)} out of ${place(lists, area)}?"

    fun firstDay(lists: AreaLists, area: Area): String = "These people could see ${place(lists, area)} until now. Who may stay?"

    private fun signs(question: String, account: String?) = listOfNotNull(question, account).joinToString(" ").oneLine()

    fun letSigns(lists: AreaLists, area: Area, who: AreaPerson): String = signs(question(lists, area, who), account(lists, area, who))

    fun takeSigns(lists: AreaLists, area: Area, who: AreaPerson): String = signs(takeQuestion(lists, area, who), account(lists, area, who))

    fun answerSigns(lists: AreaLists, area: Area, yes: List<AreaPerson>, no: List<AreaPerson>): String {
        fun names(people: List<AreaPerson>) = people.joinToString(", ") { who -> name(who) + account(lists, area, who)?.let { " ($it)" }.orEmpty() }
        return listOfNotNull("${title(lists, area)}.", names(yes).takeIf { it.isNotEmpty() }?.let { "$KEEP: $it." }, names(no).takeIf { it.isNotEmpty() }?.let { "$TAKE_OUT: $it." })
            .joinToString(" ").oneLine()
    }

    // ---------- what is sent ----------

    fun args(area: Area, who: AreaPerson): Map<String, String?> = mapOf("kind" to area.kind.server, "area" to area.area, "user" to who.user)

    /** AR8. `of` is left out: the server then takes the names as those of `waiting`. */
    fun answerArgs(area: Area, yes: List<AreaPerson>, no: List<AreaPerson>): Map<String, String?> {
        fun list(people: List<AreaPerson>) = Attendance.json(mapOf("x" to people.map { it.user })).removePrefix("{\"x\":").removeSuffix("}")
        return mapOf("kind" to area.kind.server, "area" to area.area, "yes" to list(yes), "no" to list(no))
    }

    /** One request ID for one decision: another area, person or answer is another one. */
    fun key(method: String, args: Map<String, String?>): String = Mailboxes.key(method, args)

    // ---------- AR10: read once more before the fingerprint; null: as it was ----------

    private fun moved(now: AreaLists, area: Area, asItWas: (Area) -> Boolean): String? = CHANGED.takeUnless { now.areas.any { it == area && asItWas(it) } }

    fun letMoved(was: AreaLists, now: AreaLists, area: Area, who: AreaPerson): String? =
        moved(now, area) { who in offered(now, it) && letSigns(now, it, who) == letSigns(was, area, who) }

    fun takeMoved(was: AreaLists, now: AreaLists, area: Area, row: AreaGuest): String? =
        moved(now, area) { mayTakeOut(now, it, row) && takeSigns(now, it, row.who) == takeSigns(was, area, row.who) }

    fun answerMoved(was: AreaLists, now: AreaLists, area: Area, yes: List<AreaPerson>, no: List<AreaPerson>): String? =
        moved(now, area) { asked(now, it).containsAll(yes + no) && answerSigns(now, it, yes, no) == answerSigns(was, area, yes, no) }

    // ---------- answers ----------

    private fun done(fields: Map<String, String?>, words: String) = if (fields["code"] == "done") true to words else false to UNREADABLE

    fun letIn(lists: AreaLists, area: Area, who: AreaPerson, fields: Map<String, String?>): Pair<Boolean, String> = done(fields, "${name(who)} can now see ${place(lists, area)}.")

    /** Not "can no longer see": a place of their own there stays. */
    fun takenOut(lists: AreaLists, area: Area, who: AreaPerson, fields: Map<String, String?>): Pair<Boolean, String> =
        done(fields, "${name(who)} was taken out of ${place(lists, area)}.") // NEW TEXT, needs both words

    fun answered(fields: Map<String, String?>): Pair<Boolean, String> = done(fields, SAVED)

    /** AR9: this page's own codes; their agreed sentences come from the server (its `owner_rules.py`), with the area's name. */
    internal val SAID: Set<String> = setOf("area_head_only", "area_manager_only", "area_hr_head_only", "area_not_for_yourself", "area_already", "area_not_in", "area_not_on")

    private fun sentence(said: String?) = said?.takeIf { ' ' in it.trim() }

    fun stays(code: String?): Boolean = Installed.stays(code)

    /** AR9: every other code as on "Heads and administrators": the same calls behind it refuse there. */
    fun refusal(code: String?, said: String?): String = if (code in SAID) sentence(said) ?: NOT_DONE else Installed.refusal(code, said)

    /** AR9: why the list is not shown; null: no refusal with words of its own. */
    fun listRefusal(code: String?, said: String?): String? = Installed.listRefusal(code, said)

    // ---------- AR1, AR2: the answer ----------

    /** `areas_list`'s answer; [areas] and [people] as plain values. Null when it is no such answer. */
    fun read(on: String?, areas: Any?, people: Any?, me: String?, owner: Boolean): AreaLists? {
        if (on != "true") return AreaLists(emptyList(), emptyList(), me, owner)
        val all = areas as? List<*> ?: return null
        val everybody = people as? List<*> ?: return null
        val drawn = all.filterNot(::withoutWords)
        val read = drawn.map(::area)
        val choices = everybody.mapNotNull(::choice)
        return AreaLists(read.mapNotNull { it?.first }, choices, me?.trim(), owner, unread = read.any { it == null || it.second } || choices.size < everybody.size)
    }

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** AR2: held by the owner's side, their calls and words change: nothing is shown, not even that something is there. */
    private fun withoutWords(item: Any?): Boolean {
        val row = item as? Map<*, *> ?: return false
        return AreaKind.entries.none { it.server == row["kind"] } || row["kind"] == AreaKind.GROUP.server && row.text("area")?.startsWith(SITE) == true
    }

    /** The area, and whether somebody in it could not be read. */
    private fun area(item: Any?): Pair<Area, Boolean>? {
        val row = item as? Map<*, *> ?: return null
        val kind = AreaKind.entries.firstOrNull { it.server == row["kind"] } ?: return null
        val people = row["people"] as? List<*> ?: return null
        val waiting = row["waiting"] as? List<*> ?: return null
        val guests = people.mapNotNull(::inside)
        val asked = waiting.mapNotNull(::person)
        return Area(kind, row.text("area") ?: return null, row.text("label") ?: return null, guests, asked) to (guests.size + asked.size < people.size + waiting.size)
    }

    private fun person(item: Any?): AreaPerson? {
        val row = item as? Map<*, *> ?: return null
        return AreaPerson(row.text("user") ?: return null, row.text("name") ?: return null)
    }

    private fun inside(item: Any?): AreaGuest? {
        val who = person(item) ?: return null
        val row = item as Map<*, *>
        return AreaGuest(who, row.text("by"), (row["at"] as? Number)?.toLong())
    }

    private fun choice(item: Any?): AreaChoice? {
        val who = person(item) ?: return null
        return AreaChoice(who, (item as Map<*, *>)["owner_decides"] as? Boolean ?: return null)
    }
}
