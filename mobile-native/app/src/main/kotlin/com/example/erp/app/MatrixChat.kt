package com.example.erp.app

import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatSession
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.ChatThread
import com.example.erp.core.Message
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.Space
import com.example.erp.core.TaskResult
import java.io.File
import java.lang.ref.Reference
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.matrix.rustcomponents.sdk.Client
import org.matrix.rustcomponents.sdk.ClientBuilder
import org.matrix.rustcomponents.sdk.ClientDelegate
import org.matrix.rustcomponents.sdk.ClientSessionDelegate
import org.matrix.rustcomponents.sdk.DateDividerMode
import org.matrix.rustcomponents.sdk.EmbeddedEventDetails
import org.matrix.rustcomponents.sdk.EventOrTransactionId
import org.matrix.rustcomponents.sdk.EventTimelineItem
import org.matrix.rustcomponents.sdk.Membership
import org.matrix.rustcomponents.sdk.MsgLikeKind
import org.matrix.rustcomponents.sdk.OAuthConfiguration
import org.matrix.rustcomponents.sdk.ProfileDetails
import org.matrix.rustcomponents.sdk.RoomType
import org.matrix.rustcomponents.sdk.Session
import org.matrix.rustcomponents.sdk.SlidingSyncVersion
import org.matrix.rustcomponents.sdk.SlidingSyncVersionBuilder
import org.matrix.rustcomponents.sdk.SqliteStoreBuilder
import org.matrix.rustcomponents.sdk.SyncService
import org.matrix.rustcomponents.sdk.TaskHandle
import org.matrix.rustcomponents.sdk.Timeline
import org.matrix.rustcomponents.sdk.TimelineConfiguration
import org.matrix.rustcomponents.sdk.TimelineDiff
import org.matrix.rustcomponents.sdk.TimelineFilter
import org.matrix.rustcomponents.sdk.TimelineFocus
import org.matrix.rustcomponents.sdk.TimelineItem
import org.matrix.rustcomponents.sdk.TimelineItemContent
import org.matrix.rustcomponents.sdk.TimelineListener
import uniffi.matrix_sdk_common.BackgroundTaskFailureReason
import uniffi.matrix_sdk_ui.TimelineReadReceiptTracking
import org.matrix.rustcomponents.sdk.Room as LibraryRoom

/*
 * The one place in the app that touches the chat library (matrix-rust-sdk's Kotlin bindings, sdk-android 26.11.17): a
 * repository test refuses an import of it anywhere else. Chat phase 1: sign-in, then reading only (spaces, rooms,
 * conversations, messages), from the library's own sealed store when there is no signal.
 *
 * uniffi GHSA-mrxp-mvfr-53r7 (open in every release up to uniffi 0.32.2; cleanup row 2.85): an object handed into a
 * library call can be collected while the call still runs. The advisory's workaround is kept here throughout: every
 * object a call receives (its receiver included) is in a local or a field and fenced after the call ([held]);
 * callbacks return only values a field holds; listeners live in fields as long as their handles.
 */

/** Runs [call] and keeps [objects] reachable until it returned (the uniffi workaround). */
internal inline fun <T> held(vararg objects: Any?, call: () -> T): T = try {
    call()
} finally {
    for (o in objects) Reference.reachabilityFence(o)
}

private fun session(s: ChatSession) = Session(s.access, s.refresh, s.user, s.device, s.homeserver, s.oauth, SlidingSyncVersion.NATIVE)

private fun session(s: Session) = ChatSession(s.userId, s.deviceId, s.accessToken, s.refreshToken, s.homeserverUrl, s.oauthData)

/**
 * A client on the store in [dir], opened with [passphrase] (the safe's 32 random bytes), trusting only [roots] (CH3; the
 * phone's own store off, so no authority added to a phone can read chat). No backups, no cross-signing, no crash reporting.
 */
private suspend fun build(dir: File, passphrase: String, homeserver: String, roots: List<ByteArray>, delegate: ClientSessionDelegate?): Client {
    val keep = mutableListOf<Any>(roots)
    fun <T : Any> k(x: T): T = x.also { keep += it }
    try {
        val base = k(SqliteStoreBuilder(File(dir, "data").also { it.mkdirs() }.path, File(dir, "cache").also { it.mkdirs() }.path))
        val store = k(base.passphrase(passphrase))
        var b = k(ClientBuilder())
        b = k(b.homeserverUrl(homeserver))
        b = k(b.sqliteStore(store))
        b = k(b.addRootCertificates(roots))
        check(com.example.erp.core.ChatTrust.BUILT_IN_ROOTS_OFF)
        b = k(b.disableBuiltInRootCertificates())
        b = k(b.slidingSyncVersionBuilder(SlidingSyncVersionBuilder.NATIVE))
        b = k(b.threadsEnabled(true, false))
        b = k(b.autoEnableBackups(false))
        b = k(b.autoEnableCrossSigning(false))
        if (delegate != null) b = k(b.setSessionDelegate(k(delegate)))
        return b.build()
    } finally {
        for (o in keep) Reference.reachabilityFence(o)
    }
}

/**
 * The chat sign-in's library half (C12-C15): the address from the library's own PKCE round, and the session from the
 * return. The same client must make the address and take the return (it keeps the verifier), so one lives here per
 * attempt; [close] ends it. The store under [dir] is the one the session will use, opened with its key already.
 */
class MatrixSignIn(
    private val dir: File, private val passphrase: String, private val homeserver: String, private val roots: List<ByteArray>,
    private val config: ChatSignInConfig, private val clientUri: String,
) {
    private var client: Client? = null

    /** The sign-in address for the phone's browser; [ChatAttempt.begin] judges it before anything opens it. */
    suspend fun address(): String {
        close()
        val c = build(dir, passphrase, homeserver, roots, null).also { client = it }
        val oauth = OAuthConfiguration(
            clientName = "ERP", redirectUri = config.returnLink, clientUri = clientUri, logoUri = null, tosUri = null, policyUri = null,
            staticRegistrations = mapOf(config.issuer to config.clientId),
        )
        val data = held(c, oauth) { c.urlForOauth(oauth, null, null, null, null) }
        return held(data) { data.loginUrl() }.also { data.close() }
    }

    /** [link] is a return [ChatAttempt.returned] let through; the session it gives goes only into the safe. */
    suspend fun finish(link: String): ChatSession {
        val c = checkNotNull(client) { "no chat sign-in in progress" }
        held(c) { c.loginWithOauthCallback(link) }
        return session(held(c) { c.session() }).also { close() }
    }

    fun close() {
        client?.close()
        client = null
    }
}

/**
 * The real [ChatClient]. Opens the store with the safe's key, restores the session (renewals go back to the safe
 * through [ChatOpen.renewed]; a refused renewal is [ChatOpen.ended]) and keeps the sync running while the app is open.
 * [spaces] is a snapshot made off the main thread: the spaces the person is in and their rooms (the server's
 * hierarchy, read again every [STRUCTURE_MS]), each room's conversations from its live timeline (threads hidden, so
 * each top-level message is a conversation, with its latest reply), and an opened conversation in full.
 * Phase 1 reads only: no room may be written in (`mayPost` false), no task is made, no pusher is set (phase 4).
 */
class MatrixChat(private val open: ChatOpen) : ChatClient {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @Volatile private var closed = false

    @Volatile private var client: Client? = null

    @Volatile private var sync: SyncService? = null

    @Volatile private var snapshot: List<Space> = emptyList()

    @Volatile private var troubleNow: String? = null

    override val trouble: String? get() = troubleNow

    /** The session the library asks for again (the delegate returns only what this field holds). */
    @Volatile private var current: Session = session(open.session)

    private val sessions = object : ClientSessionDelegate {
        override fun retrieveSessionFromKeychain(userId: String): Session = current

        override fun saveSessionInKeychain(session: Session) {
            current = session
            open.renewed(session(session))
        }
    }

    private val errors = object : ClientDelegate {
        override fun didReceiveAuthError(isSoftLogout: Boolean) = open.ended()

        override fun onBackgroundTaskErrorReport(taskName: String, error: BackgroundTaskFailureReason) = Unit
    }

    private var delegateHandle: TaskHandle? = null

    /** A timeline with its listener and what it showed, as plain data (a message, or null for anything else). */
    private class Watched(val room: LibraryRoom, val timeline: Timeline, val listener: TimelineListener, val items: MutableList<Shown?>) {
        var handle: TaskHandle? = null
    }

    private class Shown(val message: Message, val latest: Message?)

    /** Per room ID: its space structure entry; per room ID and per opened conversation: their timelines. */
    @Volatile private var structure: List<Pair<Space, List<Pair<String, String>>>> = emptyList()
    private val rooms = java.util.concurrent.ConcurrentHashMap<String, Watched>()
    private val threads = java.util.concurrent.ConcurrentHashMap<String, Watched>()
    private val kinds = java.util.concurrent.ConcurrentHashMap<String, RoomKind>()

    init {
        scope.launch {
            try {
                val c = build(open.dir, open.passphrase, open.session.homeserver, open.roots, sessions)
                if (closed) return@launch c.close()
                client = c
                delegateHandle = held(c, errors) { c.setDelegate(errors) }
                val restore = current
                held(c, restore) { c.restoreSession(restore) }
                val builder = held(c) { c.syncService() }
                val offline = held(builder) { builder.withOfflineMode() }
                val s = held(builder, offline) { offline.finish() }
                sync = s
                held(s) { s.start() }
                var read = 0L
                while (isActive && !closed) {
                    if (System.currentTimeMillis() - read >= STRUCTURE_MS) {
                        readStructure(c)
                        read = System.currentTimeMillis()
                    }
                    snapshot = assemble()
                    delay(SNAPSHOT_MS)
                }
            } catch (e: Exception) {
                if (!closed) troubleNow = ChatConnect.trouble(e.message)
            }
        }
    }

    private suspend fun readStructure(c: Client) {
        val service = held(c) { c.spaceService() }
        val spaces = held(service) { service.topLevelJoinedSpaces() }
        structure = spaces.map { space ->
            val list = held(service) { service.spaceRoomList(space.roomId) }
            try {
                held(list) { list.paginate() }
                val children = held(list) { list.rooms() }.filter { it.state == Membership.JOINED && it.roomType == RoomType.Room }
                Space(space.roomId, space.displayName, emptyList()) to children.map { it.roomId to it.displayName }
            } finally {
                list.close()
            }
        }
        service.close()
        for ((_, children) in structure) for ((id, _) in children) watch(c, id)
    }

    /** The room's live timeline, once: threads hidden, so its top-level messages are its conversations. */
    private suspend fun watch(c: Client, roomId: String) {
        if (rooms.containsKey(roomId)) return
        val room = held(c) { c.getRoom(roomId) } ?: return
        val levels = held(room) { room.getPowerLevels() }
        val values = held(levels) { levels.values() }
        levels.close()
        // ponytail: an announcements room is one whose default level may not post (the server's read-only rooms);
        // a field of the server's own when it sends one.
        kinds[roomId] = if (values.eventsDefault > values.usersDefault) RoomKind.ANNOUNCEMENTS else RoomKind.DEPARTMENT
        rooms[roomId] = timeline(room, TimelineFocus.Live(hideThreadedEvents = true))
    }

    private suspend fun timeline(room: LibraryRoom, focus: TimelineFocus): Watched {
        val config = TimelineConfiguration(
            focus = focus, filter = TimelineFilter.All, internalIdPrefix = null, dateDividerMode = DateDividerMode.DAILY,
            trackReadReceipts = TimelineReadReceiptTracking.DISABLED, reportUtds = false,
        )
        val timeline = held(room, config) { room.timelineWithConfiguration(config) }
        val items = mutableListOf<Shown?>()
        val listener = object : TimelineListener {
            override fun onUpdate(diff: List<TimelineDiff>) = synchronized(items) { for (d in diff) apply(items, d, current.userId) }
        }
        val watched = Watched(room, timeline, listener, items)
        watched.handle = held(timeline, listener) { timeline.addListener(listener) }
        held(timeline) { timeline.paginateBackwards(PAGE) }
        return watched
    }

    private fun assemble(): List<Space> = structure.map { (space, children) ->
        space.copy(rooms = children.map { (id, name) ->
            val shown = rooms[id]?.let { w -> synchronized(w.items) { w.items.filterNotNull() } }.orEmpty()
            val conversations = shown.map { root ->
                val full = threads[root.message.id]?.let { w -> synchronized(w.items) { w.items.filterNotNull().map { it.message } } }
                val replies = full?.filter { it.id != root.message.id } ?: listOfNotNull(root.latest)
                ChatThread(root.message.id, listOf(root.message) + replies)
            }
            Room(id, name, kinds[id] ?: RoomKind.DEPARTMENT, member = true, mayPost = false, threads = conversations)
        })
    }

    override fun spaces(): List<Space> = if (closed) emptyList() else snapshot

    override fun actions(sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit): ChatActions = ChatActions(
        opened = { threadId -> scope.launch { openThread(threadId) } },
        send = { _, _, _, _ -> com.example.erp.core.SendResult.NotSent(READ_ONLY) },
        delete = {},
        sign = sign,
        makeTask = { TaskResult.Lost(READ_ONLY) },
    )

    /** An opened conversation: its own timeline, kept until chat closes. */
    private suspend fun openThread(threadId: String) {
        if (closed || threads.containsKey(threadId)) return
        val room = rooms.values.firstOrNull { w -> synchronized(w.items) { w.items.any { it?.message?.id == threadId } } }?.room ?: return
        try {
            threads[threadId] = timeline(room, TimelineFocus.Thread(threadId))
        } catch (e: Exception) {
            troubleNow = ChatConnect.trouble(e.message)
        }
    }

    /** Phase 4 registers the pusher; until then nothing is set (false: tried again at the next start). */
    override fun pusher(address: String?): Boolean = false

    override fun close() {
        if (closed) return
        closed = true
        snapshot = emptyList()
        val c = client
        val s = sync
        CoroutineScope(Dispatchers.IO).launch {
            scope.cancel()
            runCatching { s?.let { held(it) { it.stop() } } }
            for (w in threads.values + rooms.values) {
                w.handle?.cancel()
                w.timeline.close()
                w.room.close()
            }
            threads.clear()
            rooms.clear()
            delegateHandle?.cancel()
            s?.close()
            c?.close()
        }
    }

    companion object {
        const val READ_ONLY = "Writing in chat comes with the next version of the app. Use the web for now."
        const val STRUCTURE_MS = 30_000L
        const val SNAPSHOT_MS = 2_000L
        private val PAGE: UShort = 50u

        private fun at(ms: ULong): LocalDateTime = LocalDateTime.ofInstant(Instant.ofEpochMilli(ms.toLong()), ZoneId.systemDefault())

        private fun name(sender: String, profile: ProfileDetails): String = (profile as? ProfileDetails.Ready)?.displayName?.takeIf { it.isNotBlank() } ?: sender

        private fun id(of: EventOrTransactionId): String = when (of) {
            is EventOrTransactionId.EventId -> of.eventId
            is EventOrTransactionId.TransactionId -> of.transactionId
        }

        /** A text message as core's [Message]; anything else (a state change, an unreadable event) is null. */
        private fun shown(e: EventTimelineItem, me: String): Shown? {
            val like = (e.content as? TimelineItemContent.MsgLike)?.content ?: return null
            val text = (like.kind as? MsgLikeKind.Message)?.content?.body ?: return null
            val message = Message(id(e.eventOrTransactionId), name(e.sender, e.senderProfile), e.isOwn, text, at(e.timestamp))
            val latest = (like.threadSummary?.let { summary -> held(summary) { summary.latestEvent() } } as? EmbeddedEventDetails.Ready)?.let { r ->
                val body = ((r.content as? TimelineItemContent.MsgLike)?.content?.kind as? MsgLikeKind.Message)?.content?.body
                body?.let { Message(id(r.eventOrTransactionId), name(r.sender, r.senderProfile), r.sender == me, it, at(r.timestamp)) }
            }
            return Shown(message, latest)
        }

        private fun shown(item: TimelineItem, me: String): Shown? = try {
            held(item) { item.asEvent() }?.let { shown(it, me) }
        } finally {
            item.close()
        }

        private fun apply(items: MutableList<Shown?>, d: TimelineDiff, me: String) {
            fun shown(item: TimelineItem): Shown? = shown(item, me)
            when (d) {
                is TimelineDiff.Append -> items += d.values.map { shown(it) }
                is TimelineDiff.Clear -> items.clear()
                is TimelineDiff.PushFront -> items.add(0, shown(d.value))
                is TimelineDiff.PushBack -> items += shown(d.value)
                is TimelineDiff.PopFront -> if (items.isNotEmpty()) items.removeAt(0)
                is TimelineDiff.PopBack -> if (items.isNotEmpty()) items.removeAt(items.size - 1)
                is TimelineDiff.Insert -> items.add(d.index.toInt().coerceIn(0, items.size), shown(d.value))
                is TimelineDiff.Set -> if (d.index.toInt() in items.indices) items[d.index.toInt()] = shown(d.value)
                is TimelineDiff.Remove -> if (d.index.toInt() in items.indices) items.removeAt(d.index.toInt())
                is TimelineDiff.Truncate -> while (items.size > d.length.toInt()) items.removeAt(items.size - 1)
                is TimelineDiff.Reset -> {
                    items.clear()
                    items += d.values.map { shown(it) }
                }
            }
        }
    }
}
