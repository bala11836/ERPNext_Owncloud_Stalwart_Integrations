package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Chat.kt. */
class ChatTest {
    private val now = LocalDateTime.of(2026, 11, 30, 18, 0)

    private fun message(id: String, minutesAgo: Long, mine: Boolean = false, text: String = "hello", waiting: Boolean = false) =
        Message(id, "Engineer", mine, text, now.minusMinutes(minutesAgo), waiting)

    private fun thread(id: String, vararg minutesAgo: Long, unread: Int = 0) =
        ChatThread(id, minutesAgo.mapIndexed { i, m -> message("$id-$i", m) }, unread)

    private fun room(id: String, member: Boolean = true, mayPost: Boolean = true, kind: RoomKind = RoomKind.DEPARTMENT, threads: List<ChatThread> = emptyList()) =
        Room(id, id, kind, member, mayPost, threads)

    @Test
    fun row01ServerOrder() {
        val spaces = listOf(Space("z", "Project 2", listOf(room("b"), room("a"))), Space("a", "Head office", listOf(room("c"))))
        assertEquals(listOf("z", "a"), Chat.shown(spaces).map { it.id })
        assertEquals(listOf("b", "a"), Chat.shown(spaces)[0].rooms.map { it.id })
    }

    @Test
    fun row02NotAMemberNotShown() {
        val spaces = listOf(Space("s", "Head office", listOf(room("in", threads = listOf(thread("t", 5, unread = 1))), room("out", member = false, threads = listOf(thread("u", 5, unread = 4))))))
        assertEquals(listOf("in"), Chat.shown(spaces)[0].rooms.map { it.id })
        assertEquals(1, Chat.total(spaces))
    }

    @Test
    fun row03EmptySpaceNotShown() {
        val spaces = listOf(Space("s", "Project 2", listOf(room("out", member = false))), Space("e", "Empty", emptyList()))
        assertTrue(Chat.shown(spaces).isEmpty())
    }

    @Test
    fun row04OpenFirstThenArchived() {
        val r = room("r", threads = listOf(thread("old", 6000), thread("quiet", 5000), thread("new", 1), thread("mid", 60)))
        val (open, archived) = Chat.threads(r, now)
        assertEquals(listOf("new", "mid"), open.map { it.id })
        assertEquals(listOf("quiet", "old"), archived.map { it.id })
    }

    @Test
    fun row05ArchivedAt72Hours() {
        assertTrue(Chat.archived(thread("t", 72 * 60), now))
        assertTrue(Chat.archived(thread("t", 9000, 72 * 60 + 1), now))
    }

    @Test
    fun row06OpenJustBefore() {
        assertFalse(Chat.archived(thread("t", 9000, 72 * 60 - 1), now))
    }

    @Test
    fun row07AReplyBringsItBack() {
        val quiet = thread("t", 9000, 5000)
        assertTrue(Chat.archived(quiet, now))
        assertFalse(Chat.archived(quiet.copy(messages = quiet.messages + message("r", 0)), now))
        assertFalse(Chat.archived(quiet.copy(messages = quiet.messages + message("w", 0, mine = true, waiting = true)), now))
    }

    @Test
    fun row08ClockBehind() {
        assertFalse(Chat.archived(thread("t", -600), now))
    }

    @Test
    fun row09UnreadCounts() {
        val site = room("site", threads = listOf(thread("a", 1, unread = 2), thread("b", 9000, unread = 1)))
        val stores = room("stores", threads = listOf(thread("c", 1, unread = 4)))
        val spaces = listOf(Space("p1", "Project 1", listOf(site, stores)), Space("ho", "Head office", listOf(room("n", threads = listOf(thread("d", 1, unread = 1))))))
        assertEquals(3, Chat.unread(site)) // the archived thread's message counts too
        assertEquals(7, Chat.unread(spaces[0]))
        assertEquals(8, Chat.total(spaces))
    }

    @Test
    fun row10MemberMayPost() {
        assertTrue(Chat.mayWrite(room("r")))
    }

    @Test
    fun row11MayNotPost() {
        assertFalse(Chat.mayWrite(room("n", mayPost = false, kind = RoomKind.ANNOUNCEMENTS)))
        assertFalse(Chat.mayWrite(room("d", mayPost = false)))
    }

    @Test
    fun row12AnnouncementsMayPost() {
        assertTrue(Chat.mayWrite(room("n", mayPost = true, kind = RoomKind.ANNOUNCEMENTS)))
    }

    @Test
    fun row13NotAMemberMayNotWrite() {
        assertFalse(Chat.mayWrite(room("r", member = false, mayPost = true)))
    }

    @Test
    fun row14ManagerMakesATask() {
        assertTrue(Chat.mayMakeTask(manager = true, message("m", 5)))
        assertTrue(Chat.mayMakeTask(manager = true, message("m", 5, mine = true)))
    }

    @Test
    fun row15NotAManager() {
        assertFalse(Chat.mayMakeTask(manager = false, message("m", 5)))
    }

    @Test
    fun row16WaitingMessage() {
        assertFalse(Chat.mayMakeTask(manager = true, message("m", 0, mine = true, waiting = true)))
        assertFalse(Chat.mayMakeTask(manager = true, message("m", 0, mine = true).copy(notSent = "refused")))
    }

    @Test
    fun row17SevenDays() {
        val t = ChatThread(
            "t",
            listOf(
                Message("first", "Engineer", false, "first", now.minusDays(9)),
                Message("old", "Engineer", false, "old", now.minusDays(8)),
                Message("edge", "Engineer", false, "edge", now.minusDays(7)),
                Message("unsent", "You", true, "unsent", now.minusDays(20), waiting = true),
                Message("refused", "You", true, "refused", now.minusDays(20), notSent = "refused"),
            ),
        )
        assertEquals(listOf("first", "edge", "unsent", "refused"), Chat.kept(t, now)!!.messages.map { it.id })
        assertEquals(listOf("unsent-only"), Chat.kept(ChatThread("u", listOf(Message("unsent-only", "You", true, "x", now.minusDays(20), waiting = true))), now)!!.messages.map { it.id })
    }

    @Test
    fun row18FirstMessageStays() {
        val t = ChatThread("t", listOf(Message("first", "Engineer", false, "Pour on Friday?", now.minusDays(10)), Message("new", "Engineer", false, "yes", now.minusDays(1))))
        val kept = Chat.kept(t, now)!!
        assertEquals(listOf("first", "new"), kept.messages.map { it.id })
        assertEquals("Pour on Friday?", Chat.title(kept))
    }

    @Test
    fun row19OldThreadGone() {
        assertNull(Chat.kept(ChatThread("t", listOf(Message("a", "Engineer", false, "a", now.minusDays(8)), Message("b", "Engineer", false, "b", now.minusDays(7).minusMinutes(1)))), now))
    }

    @Test
    fun row20Typed() {
        assertNull(Chat.cleaned(""))
        assertNull(Chat.cleaned("  \n "))
        assertEquals("on my way", Chat.cleaned("  on my way\n"))
        assertEquals(Chat.MAX_LENGTH, Chat.cleaned("x".repeat(5000))!!.length)
        // A cut never leaves half an emoji behind.
        val cut = Chat.limited("x".repeat(Chat.MAX_LENGTH - 1) + "😀")
        assertEquals(Chat.MAX_LENGTH - 1, cut.length)
        assertFalse(cut.last().isSurrogate())
    }

    @Test
    fun row21SentClearsTheDraft() {
        assertEquals("t", Chat.threadOf(SendResult.Accepted("t")))
        assertEquals("t", Chat.threadOf(SendResult.Waiting("t")))
    }

    @Test
    fun row22RefusedKeepsTheDraft() {
        assertNull(Chat.threadOf(SendResult.NotSent("the room is closed")))
    }

    @Test
    fun row23NotSentCanBeTriedAgain() {
        val refused = Message("c1", "You", true, "x", now, notSent = "refused", clientId = "c1")
        assertTrue(Chat.mayRetry(refused))
        assertFalse(refused.sent)
        assertFalse(Chat.mayRetry(refused.copy(notSent = null)))
        assertFalse(Chat.mayRetry(refused.copy(mine = false)))
        assertFalse(Chat.mayRetry(refused.copy(notSent = null, waiting = true)))
    }

    @Test
    fun row24TaskNeedsAPerson() {
        assertEquals("Choose who does it.", Chat.missingTask(null, now.toLocalDate(), now.toLocalDate()))
    }

    @Test
    fun row25TaskDueDate() {
        val today = now.toLocalDate()
        assertEquals("Choose by when.", Chat.missingTask("engineer", null, today))
        assertEquals("The due date cannot be in the past.", Chat.missingTask("engineer", today.minusDays(1), today))
        assertNull(Chat.missingTask("engineer", today, today))
    }

    @Test
    fun row28TaskFromAMessage() {
        val text = "Two more vibrators are needed.\nWho has the spare one?"
        val task = Chat.taskFrom("room-1", Message("m", "Store keeper", false, text, now), "engineer", now.toLocalDate(), "req-1")
        assertEquals("Two more vibrators are needed. Who has the spare one?", task.title)
        assertEquals(text, task.description)
        assertEquals("engineer", task.responsible)
        assertEquals("req-1", task.requestId)
    }

    @Test
    fun linesSayWhoWroteLastOnOneLine() {
        assertEquals("Engineer: hello", Chat.lastLine(message("a", 5)))
        assertEquals("You: two lines", Chat.lastLine(message("a", 5, mine = true, text = "two\nlines")))
        assertEquals("two lines", Chat.title(ChatThread("t", listOf(message("a", 5, text = "two\nlines")))))
        assertNull(Chat.latest(room("r")))
        assertEquals("t-1", Chat.latest(room("r", threads = listOf(thread("t", 50, 2), thread("u", 30))))!!.id)
    }

    @Test
    fun row29OwnSiteFirst() {
        val spaces = listOf(Space("ho", "Head office", listOf(room("a"))), Space("p1", "Project 1", listOf(room("b")), own = true), Space("p2", "Project 2", listOf(room("c"))))
        assertEquals(listOf("p1", "ho", "p2"), Chat.shown(spaces).map { it.id })
        assertEquals(listOf("ho", "p1", "p2"), Chat.shown(spaces, ownSiteFirst = false).map { it.id })
    }

    @Test
    fun row30Pinned() {
        val notices = room("notices", kind = RoomKind.ANNOUNCEMENTS)
        val shown = Chat.shown(listOf(Space("ho", "Head office", listOf(room("eng"), notices, room("hidden", member = false))), Space("p1", "Project 1", listOf(room("site")))))
        assertEquals(listOf("notices"), Chat.pinned(shown).map { it.second.id })
        assertEquals(listOf("site"), Chat.pinned(shown, announcements = false, named = listOf("site", "hidden")).map { it.second.id })
        assertEquals(listOf("notices", "site"), Chat.pinned(shown, named = listOf("site")).map { it.second.id })
    }

    @Test
    fun row31MakeATaskSetting() {
        val sent = message("m", 5)
        assertFalse(Chat.mayMakeTask(manager = true, sent, "nobody"))
        assertTrue(Chat.mayMakeTask(manager = true, sent, "managers"))
        assertFalse(Chat.mayMakeTask(manager = false, sent, "managers"))
        // The server lets only managers: "everyone" is no longer a choice. Given here as it is, it lets no one; from the
        // server's settings it would be refused and the default, "managers", used (AppSettings).
        assertFalse(Chat.mayMakeTask(manager = false, sent, "everyone"))
        assertFalse(Chat.mayMakeTask(manager = true, sent, "everyone"))
        assertFalse(Chat.mayMakeTask(manager = true, message("w", 5, waiting = true), "managers"))
        assertFalse(Chat.mayMakeTask(manager = true, sent, "something else"))
        assertEquals(listOf("nobody", "managers"), AppSettings.CHAT_MAKE_TASK.options)
    }

    @Test
    fun row32ArchiveAndKeepSettings() {
        assertTrue(Chat.archived(thread("t", 24 * 60), now, hours = 24))
        assertFalse(Chat.archived(thread("t", 24 * 60 - 1), now, hours = 24))
        val t = ChatThread("t", listOf(Message("a", "Engineer", false, "a", now.minusDays(5)), Message("b", "Engineer", false, "b", now.minusDays(2))))
        assertEquals(listOf("a", "b"), Chat.kept(t, now, days = 2)!!.messages.map { it.id })
        assertNull(Chat.kept(t, now, days = 1))
    }

    @Test
    fun row33TaskCarriesItsMessage() {
        val task = Chat.taskFrom("!room:chat.example.net", Message("\$event-1", "Store keeper", false, "Two more vibrators", now), "engineer", now.toLocalDate(), "req-1")
        assertEquals("!room:chat.example.net", task.chatRoom)
        assertEquals("\$event-1", task.chatEvent)
        // A task added in Tasks has neither.
        assertNull(NewTask("Helmets", now.toLocalDate(), "engineer", requestId = "r").chatRoom)
        assertNull(NewTask("Helmets", now.toLocalDate(), "engineer", requestId = "r").chatEvent)
    }

    @Test
    fun row34EmptyThreadSkipped() {
        val empty = ChatThread("empty", emptyList(), unread = 3) // building one never throws
        val r = room("r", threads = listOf(empty, thread("t", 5, unread = 1)))
        val spaces = listOf(Space("s", "Project 1", listOf(r, room("only-empty", threads = listOf(empty)))))
        val shown = Chat.shown(spaces)
        assertEquals(listOf(listOf("t"), emptyList()), shown[0].rooms.map { room -> room.threads.map { it.id } })
        assertEquals("what cannot be shown is not counted", 1, Chat.total(spaces))
        assertEquals(1, Chat.unread(shown[0]))
        // Also where a room is handed over as the server sent it.
        assertEquals(listOf("t") to emptyList<String>(), Chat.threads(r, now).let { (open, archived) -> open.map { it.id } to archived.map { it.id } })
        assertEquals("t-0", Chat.latest(r)!!.id)
        assertNull(Chat.latest(room("x", threads = listOf(empty))))
        assertNull(Chat.kept(empty, now))
    }
}
