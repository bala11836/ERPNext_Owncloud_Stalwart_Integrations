package com.example.erp.app

import com.example.erp.core.AppSettings
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog

/**
 * The private network on the phone (b94) against a pretend node library and a pretend `pn_join`: the setting off
 * changes nothing; the node's state only sealed in the safe; the lock stops it; every wipe removes it; the app's
 * connections keep the server's own name (TLS and its pins see that name) and go through the proxy only for it.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PrivateLinkTest {
    private val app: android.content.Context get() = RuntimeEnvironment.getApplication()
    private val control = "control.example.com"
    private val loopback = "127.0.0.1"
    private val server = "erp.example.com"
    private val joins = CopyOnWriteArrayList<String>()
    private val starts = CopyOnWriteArrayList<String>()
    private val left = CountDownLatch(1)
    @Volatile
    private var closed = 0
    private var failures = 0
    private val key = "hskey-auth-MADEupKEY0123456789"
    private val secretState = "made-up-node-private-key".toByteArray()

    private val joinAnswer: () -> Reply = {
        joins += "pn_join"
        Reply.Answer(200, fields = mapOf("key" to key, "control_url" to "https://$control", "server_address" to "100.100.0.5:443", "expires_in" to "600"))
    }

    @Volatile
    private var lastStore: PrivateLink.Store? = null

    /** What a pretend node does when told to leave (default: nothing more). */
    @Volatile
    private var onLeave: (PrivateLink.Store, String) -> Unit = { _, _ -> }

    private val pretend = PrivateLink.Library { dir, hostname, control, joinKey, host, target, store ->
        starts += "$hostname|$control|$joinKey|$host|$target|$dir"
        lastStore = store
        if (failures > 0) {
            failures--
            throw IllegalStateException("made-up failure")
        }
        if (joinKey.isNotEmpty()) check(store.write("_machinekey", secretState)) else check(store.read("_machinekey").contentEquals(secretState))
        File(dir).mkdirs()
        object : PrivateLink.Running {
            override val port = 18123
            override val secret = "made-up-proxy-secret"
            override fun close() {
                closed++
            }
            override fun leave() {
                onLeave(store, dir)
                left.countDown()
            }
        }
    }

    @Before
    fun setUp() {
        Safe.wipe(app)
        PrivateLink.library = pretend
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun tearDown() {
        SettingsInUse.now = AppSettings.DEFAULTS
        PrivateLink.server = null
        PrivateLink.signedIn = { true }
        Safe.wipe(app)
        PrivateLink.library = null
        Session.lock()
    }

    /** A made-up pin (b108): without one the node is never joined (PN16). */
    private val pins = listOf("A".repeat(43) + "=")

    private fun follow(on: Boolean = true, signedIn: Boolean = true, pins: List<String> = this.pins, host: String = "erp.example.com", check: () -> Reply = answered, join: () -> Reply = joinAnswer) =
        PrivateLink.follow(app, on, signedIn, host, pins, check, join)

    /** PN25: the checked call through the tunnel, answered. */
    private val answered: () -> Reply = { Reply.Answer(200) }

    /** The settings in use (B71 on, B73 as given), as the start answer would set them. */
    private fun settings(fallback: Boolean) {
        SettingsInUse.now = AppSettings.parse(mapOf("private_network" to "yes", "private_network_fallback" to if (fallback) "yes" else "no")).settings
    }

    @Test
    fun settingOffChangesNothing() {
        follow(on = false)
        assertTrue("no join key asked", joins.isEmpty())
        assertTrue("no node started", starts.isEmpty())
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertNull(PrivateLink.line)
        // The build's own state: no library, the setting on, still nothing asked or routed.
        PrivateLink.library = null
        follow(on = true)
        assertTrue(joins.isEmpty())
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertEquals(PrivateNetwork.NOT_IN_BUILD_LINE, PrivateLink.line)
    }

    @Test
    fun joinsOnceAndRoutesOnlyTheServer() {
        follow()
        assertEquals(1, joins.size)
        assertEquals("app-phone|https://$control|$key|erp.example.com:443|100.100.0.5:443|${File(app.noBackupFilesDir, "pn").path}", starts.single())
        val proxy = PrivateLink.proxyFor("erp.example.com")
        assertNotNull(proxy)
        assertEquals("127.0.0.1", (proxy!!.address() as java.net.InetSocketAddress).hostString)
        assertNull("another host is never routed", PrivateLink.proxyFor("mail.example.com"))
        assertNull(PrivateLink.proxyFor(null))
        assertEquals(PrivateNetwork.CONNECTED, PrivateLink.line)
        follow()
        assertEquals("a running node is not joined again", 1, starts.size)
    }

    @Test
    fun nodeStateOnlySealedInTheSafe() {
        follow()
        val safe = Safe(app)
        val names = safe.names().filter { it.startsWith("pn.") }
        assertTrue(names.isNotEmpty())
        val prefs = app.getSharedPreferences(Safe.FILE, android.content.Context.MODE_PRIVATE).all.entries.joinToString { "${it.key}=${it.value}" }
        assertFalse("the node key is never in the clear", prefs.contains(String(secretState)) || prefs.contains(android.util.Base64.encodeToString(secretState, android.util.Base64.NO_WRAP)))
        assertFalse(prefs.contains(key))
    }

    @Test
    fun lockStopsAndUnlockRejoinsWithoutANewKey() {
        follow()
        Session.lock()
        val until = System.nanoTime() + 5_000_000_000
        while (closed == 0 && System.nanoTime() < until) Thread.sleep(10)
        assertEquals("stopped at the lock, on its own thread", 1, closed)
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        follow()
        assertEquals("locked: nothing started", 1, starts.size)
        Session.open(ByteArray(32) { 7 })
        follow()
        assertEquals("no second key", 1, joins.size)
        assertTrue("rejoined with the kept state and no key", starts.last().startsWith("app-phone|https://$control||"))
    }

    @Test
    fun aFailedRejoinAsksOneNewKey() {
        follow()
        Session.lock()
        Session.open(ByteArray(32) { 7 })
        failures = 1
        follow()
        assertEquals(2, joins.size)
        assertNotNull(PrivateLink.proxyFor("erp.example.com"))
        PrivateLink.locked()
        failures = 2
        follow()
        assertEquals("one new key, not a loop", 3, joins.size)
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertEquals(PrivateNetwork.FAILED, PrivateLink.line)
    }

    @Test
    fun aRefusedJoinKeepsTheAppAsBefore() {
        follow { Reply.Answer(403, fields = mapOf("code" to "not_allowed")) }
        assertTrue(starts.isEmpty())
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertEquals(PrivateNetwork.FAILED, PrivateLink.line)
    }

    @Test
    fun everyWipeRemovesTheNode() {
        follow()
        val dir = File(app.noBackupFilesDir, "pn")
        assertTrue(dir.exists())
        // Sign-out, the safety sign-out and the key's erase all empty the safe through Safe.wipe (PhoneLock.forget / erase).
        Safe.wipe(app)
        assertTrue("told to leave", left.await(5, TimeUnit.SECONDS))
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertTrue(Safe(app).names().none { it.startsWith("pn.") })
        assertFalse(dir.exists())
        follow()
        assertEquals("the next sign-in needs a new key", 2, joins.size)
    }

    @Test
    fun aWipeWhileJoiningWins() {
        val inside = CountDownLatch(1)
        val go = CountDownLatch(1)
        PrivateLink.library = PrivateLink.Library { dir, n, c, k, h, t, s ->
            inside.countDown()
            go.await(5, TimeUnit.SECONDS)
            // A node that comes up although its sealed store now refuses writes (the wipe changed the generation).
            val refused = object : PrivateLink.Store {
                override fun read(key: String) = s.read(key)
                override fun write(key: String, value: ByteArray): Boolean {
                    assertFalse("the store refuses after the wipe", s.write(key, value))
                    return true
                }
            }
            pretend.start(dir, n, c, k, h, t, refused)
        }
        val join = thread { follow() }
        assertTrue(inside.await(5, TimeUnit.SECONDS))
        Safe.wipe(app)
        go.countDown()
        join.join(5_000)
        assertTrue("the node that came up after the wipe left", left.await(5, TimeUnit.SECONDS))
        assertFalse(join.isAlive)
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertTrue(Safe(app).names().none { it.startsWith("pn.") })
        // Cleanup 3.60 b: the folder the late node made after the wipe is gone too.
        assertFalse("the node's folder is gone", File(app.noBackupFilesDir, "pn").exists())
    }

    @Test
    fun aLeavingNodeNeverRemovesANewerJoin() {
        // Cleanup 3.60 a: the old node is still leaving (slow network) when the next sign-in joins; its cleanup afterwards
        // must leave the newer node's sealed state and folder alone.
        val leaving = CountDownLatch(1)
        val release = CountDownLatch(1)
        onLeave = { _, _ ->
            leaving.countDown()
            release.await(5, TimeUnit.SECONDS)
        }
        follow()
        Safe.wipe(app)
        assertTrue(leaving.await(5, TimeUnit.SECONDS))
        onLeave = { _, _ -> }
        follow() // the newer join, while the old node is still leaving
        assertEquals(2, joins.size)
        assertNotNull(PrivateLink.proxyFor("erp.example.com"))
        release.countDown()
        Thread.getAllStackTraces().keys.filter { it.name == "pn-leave" }.forEach { it.join(5_000) }
        assertTrue("the newer node's state is kept", Safe(app).names().any { it.startsWith("pn.state.") })
        assertTrue(Safe(app).names().contains("pn.joined"))
        assertTrue("the newer node's folder is kept", File(app.noBackupFilesDir, "pn").exists())
        assertNotNull(PrivateLink.proxyFor("erp.example.com"))
    }

    @Test
    fun connectionsKeepTheServerNameThroughTheProxy() {
        // A pretend proxy: it reads what the app asks for and refuses, so nothing goes further.
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { proxy ->
            val asked = CopyOnWriteArrayList<String>()
            val reader = thread {
                proxy.accept().use { s ->
                    asked += s.getInputStream().bufferedReader().readLine().orEmpty()
                    s.getOutputStream().write("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n".toByteArray())
                }
            }
            val routed = java.net.Proxy(java.net.Proxy.Type.HTTP, java.net.InetSocketAddress("127.0.0.1", proxy.localPort))
            val http = HttpTransport("https://$server", route = { host -> routed.takeIf { host == "erp.example.com" } })
            val reply = http.callAs(null, "ping", emptyMap(), java.util.UUID.randomUUID().toString(), read = true)
            reader.join(5_000)
            assertEquals("the tunnel is asked for the server's own name; TLS checks that name inside it", "CONNECT erp.example.com:443 HTTP/1.1", asked.single())
            assertTrue("a refused tunnel is no answer, never a reply of the server", reply is Reply.NoConnection || reply is Reply.Unsafe)
        }
    }

    @Test
    fun withTheSettingOffTheTransportIsOpenedAsBefore() {
        // The default route is PrivateLink's: nothing joined, so every host gets null and openConnection() as before.
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
            val asked = CopyOnWriteArrayList<String>()
            val reader = thread {
                server.accept().use { s ->
                    asked += s.getInputStream().bufferedReader().readLine().orEmpty()
                    s.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 15\r\n\r\n{\"message\": {}}".toByteArray())
                }
            }
            val seen = CopyOnWriteArrayList<String?>()
            val http = HttpTransport("http://$loopback:${server.localPort}", route = { host -> seen += host; PrivateLink.proxyFor(host) })
            val reply = http.callAs(null, "ping", emptyMap(), java.util.UUID.randomUUID().toString(), read = true)
            reader.join(5_000)
            assertEquals(listOf("127.0.0.1"), seen)
            assertTrue("straight to the server, not through a proxy: ${asked.single()}", asked.single().startsWith("GET /api/method/ping"))
            assertEquals(200, (reply as Reply.Answer).status)
        }
    }

    private fun waitUntil(what: String, check: () -> Boolean) {
        val until = System.nanoTime() + 5_000_000_000
        while (!check() && System.nanoTime() < until) Thread.sleep(10)
        assertTrue(what, check())
    }

    @Test
    fun noDeadlockBetweenTheLockAndAJoin() {
        // Review b94, 1: Session.lock holds Session's monitor while it calls PrivateLink.locked (the gate). A join must
        // never hold the gate while it waits for Session (the safe's writes take Session's monitor).
        val inside = CountDownLatch(1)
        val go = CountDownLatch(1)
        PrivateLink.library = PrivateLink.Library { _, _, _, _, _, _, _ ->
            inside.countDown()
            go.await(5, TimeUnit.SECONDS)
            object : PrivateLink.Running {
                override val port = 18123
                override val secret = "made-up-proxy-secret"
                override fun close() {}
                override fun leave() {}
            }
        }
        val join = thread { follow() }
        assertTrue(inside.await(5, TimeUnit.SECONDS))
        val stopped = CountDownLatch(1)
        synchronized(Session) { // as Session.lock holds it
            go.countDown() // the join goes on to keep its record in the safe, which waits for Session
            Thread.sleep(500)
            val lock = thread { PrivateLink.locked(); stopped.countDown() }
            assertTrue("the lock's call to PrivateLink went through while a join waited for Session", stopped.await(3, TimeUnit.SECONDS))
            lock.join(1_000)
        }
        join.join(5_000)
        assertFalse(join.isAlive)
    }

    @Test
    fun aLeavingNodeWritesNothingBack() {
        // Review b94, 2: a node told to leave may still write its state and files; after the wipe nothing of it stays.
        onLeave = { store, dir ->
            assertFalse("the store refuses after the wipe", store.write("_machinekey", secretState))
            File(dir).mkdirs()
            File(dir, "tailscaled.log1.txt").writeText("made-up")
        }
        follow()
        Safe.wipe(app)
        assertTrue(left.await(5, TimeUnit.SECONDS))
        waitUntil("the folder is gone after leaving") { !File(app.noBackupFilesDir, "pn").exists() }
        assertTrue(Safe(app).names().none { it.startsWith("pn.") })
    }

    @Test
    fun aRefusedNewKeyKeepsTheKeptNode() {
        // Review b94, 4: the kept node is forgotten only once a new join key is here.
        follow()
        PrivateLink.locked()
        failures = 1
        follow { Reply.NoConnection("no signal") }
        assertTrue("the kept node is still there", Safe(app).names().any { it.startsWith("pn.state.") })
        assertTrue(Safe(app).names().contains("pn.joined"))
        follow()
        assertEquals("rejoined with it, no new key", 1, joins.size)
    }

    @Test
    fun theProxyPasswordOnlyForTheNodesProxy() {
        follow()
        fun ask(host: String, port: Int, type: java.net.Authenticator.RequestorType, site: InetAddress? = InetAddress.getByName(loopback)) =
            java.net.Authenticator.requestPasswordAuthentication(host, site, port, "https", "pn", "Basic", null, type)
        // As Android asks (AuthenticatorAdapter.authenticateProxy): the address's looked-up name, normally "localhost".
        val proxy = PrivateLink.proxyFor(server)!!.address() as java.net.InetSocketAddress
        val got = ask(proxy.hostName, proxy.port, java.net.Authenticator.RequestorType.PROXY, proxy.address)
        assertNotNull(got)
        assertEquals("pn", got!!.userName)
        assertEquals("made-up-proxy-secret", String(got.password))
        assertNotNull("whatever name this phone gives itself", ask("localhost", 18123, java.net.Authenticator.RequestorType.PROXY))
        assertNull("another address, whatever name it gives", ask(loopback, 18123, java.net.Authenticator.RequestorType.PROXY, InetAddress.getByName("192.0.2.1")))
        assertNull("no address", ask(loopback, 18123, java.net.Authenticator.RequestorType.PROXY, null))
        assertNull("another port", ask(loopback, 18124, java.net.Authenticator.RequestorType.PROXY))
        assertNull("a server, not the proxy", ask(loopback, 18123, java.net.Authenticator.RequestorType.SERVER))
        PrivateLink.locked()
        assertNull("the node is down", ask(loopback, 18123, java.net.Authenticator.RequestorType.PROXY))
    }

    /** One call through a proxy that really asks for the password: 407, the password, 200. */
    @Test
    fun theTunnelsPasswordIsGivenWhenTheProxyAsks() {
        ServerSocket(0, 5, InetAddress.getByName(loopback)).use { proxy ->
            proxy.soTimeout = 5_000
            val heads = CopyOnWriteArrayList<String>()
            // A header's name is compared without case: the JDK these tests run on writes "Proxy-authorization".
            val password = "Basic " + java.util.Base64.getEncoder().encodeToString("pn:made-up-proxy-secret".toByteArray())
            fun given(head: String) = head.lineSequence().firstOrNull { it.startsWith("Proxy-Authorization:", ignoreCase = true) }?.substringAfter(':')?.trim()
            val reader = thread {
                runCatching {
                    while (heads.size < 2) proxy.accept().use { s ->
                        val lines = s.getInputStream().bufferedReader()
                        while (heads.size < 2) {
                            val head = generateSequence { lines.readLine()?.takeIf { it.isNotEmpty() } }.joinToString("\n")
                            if (head.isEmpty()) break
                            heads += head
                            val answer = if (given(head) == password) "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 19\r\n\r\n{\"message\": \"pong\"}"
                            else "HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"pn\"\r\nContent-Length: 0\r\n\r\n"
                            s.getOutputStream().write(answer.toByteArray())
                        }
                    }
                }
            }
            PrivateLink.library = PrivateLink.Library { _, _, _, _, _, _, _ ->
                object : PrivateLink.Running {
                    override val port = proxy.localPort
                    override val secret = "made-up-proxy-secret"
                    override fun close() {}
                    override fun leave() {}
                }
            }
            val http = HttpTransport("http://$loopback:9")
            val replies = CopyOnWriteArrayList<Reply>()
            follow(host = loopback, check = { http.callAs(null, PrivateNetwork.CHECK_CALL, emptyMap(), java.util.UUID.randomUUID().toString(), read = true).also { replies += it } })
            reader.join(5_000)
            assertEquals("${replies.single()}", 200, (replies.single() as? Reply.Answer)?.status)
            assertEquals(2, heads.size)
            assertNull("not sent before it is asked for", given(heads[0]))
            assertEquals(password, given(heads[1]))
            assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
        }
    }

    /** PN25: a refused certificate or pin: Not joined with the reason, the calls stay in the tunnel until the lock, no normal route opens. */
    @Test
    fun aRefusedPinIsNotOnAndOpensNoNormalRoute() {
        settings(fallback = true)
        follow(check = { Reply.Unsafe("made-up") })
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.FAILED} ${PrivateNetwork.HELD_LINE}", PrivateLink.shown())
        assertNotNull("still through the tunnel", PrivateLink.proxyFor(server))
        assertEquals(0, closed)
        follow(check = { Reply.NoConnection("no signal") })
        assertNotNull("no answer at a later try opens nothing either", PrivateLink.proxyFor(server))
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        // The right pins from the company system: checked again by itself, with the same node and no new key.
        follow(pins = listOf("B".repeat(43) + "="))
        assertEquals(PrivateNetwork.Status.ON to PrivateNetwork.CONNECTED, PrivateLink.shown())
        assertEquals(1, starts.size)
        assertEquals(1, joins.size)
        // New pins that do not match: no longer On.
        follow(check = { Reply.Unsafe("made-up") })
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        assertNotNull(PrivateLink.proxyFor(server))
    }

    /** PN27: after a refusal the start answer, which brings corrected pins, comes first; the node only after it. */
    @Test
    fun afterARefusedPinTheNodeWaitsForTheNextStartAnswer() {
        settings(fallback = true)
        follow(check = { Reply.Unsafe("made-up") })
        PrivateLink.locked()
        follow() // the unlock, before its start answer
        assertEquals("the node is not started with the refused pins", 1, starts.size)
        assertNull("the start answer takes the normal route", PrivateLink.proxyFor(server))
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.FAILED} ${PrivateNetwork.FALLBACK_LINE}", PrivateLink.shown())
        PrivateLink.load(app) // a restart of the app reads it again
        PrivateLink.keep(app, false, fresh = false) // the start answer kept in the safe: the old pins
        follow()
        assertEquals(1, starts.size)
        PrivateLink.keep(app, false, fresh = true) // from the server
        follow(pins = listOf("B".repeat(43) + "="))
        assertEquals(2, starts.size)
        assertEquals("rejoined with the kept node, no second key", 1, joins.size)
        assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
        // On again: the next unlock waits for nothing.
        PrivateLink.locked()
        follow(pins = listOf("B".repeat(43) + "="))
        assertEquals(3, starts.size)
        // A pin found right while the node stayed up clears it as well; a wipe too.
        follow(check = { Reply.Unsafe("made-up") })
        follow()
        PrivateLink.locked()
        follow()
        assertEquals(4, starts.size)
        follow(check = { Reply.Unsafe("made-up") })
        Safe.wipe(app)
        PrivateLink.load(app)
        follow()
        assertEquals(5, starts.size)
        // A wipe while the refused check ran: nothing of it is left for the next sign-in.
        follow(check = { Safe.wipe(app); Reply.Unsafe("made-up") })
        PrivateLink.load(app)
        follow()
        assertEquals(6, starts.size)
    }

    /** PN28: a node that says On is checked again at every follow (a resume, an unlock, a start answer). */
    @Test
    fun aNodeThatIsOnIsCheckedAtEveryFollow() {
        settings(fallback = true)
        var checks = 0
        val counted: () -> Reply = { checks++; Reply.Answer(200) }
        follow(check = counted)
        follow(check = counted)
        assertEquals(2, checks)
        assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
        for (own in listOf(401, 429)) {
            follow(check = { Reply.Answer(own) })
            assertEquals("$own may be the app's own, with nothing sent: it says nothing about the tunnel", PrivateNetwork.Status.ON, PrivateLink.status)
        }
        assertEquals(0, closed)
        follow(check = { Reply.NoConnection("dead") })
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        assertNull("a dead tunnel does not hold the app: the fallback yes", PrivateLink.proxyFor(server))
        assertEquals(1, closed)
        follow()
        assertEquals("back by itself, with the kept node", listOf(PrivateNetwork.Status.ON, 2, 1), listOf(PrivateLink.status, starts.size, joins.size))
        follow(check = { Reply.Unsafe("made-up") })
        assertEquals("the server's certificate changed", PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        assertNotNull(PrivateLink.proxyFor(server))
        follow()
        // New pins need a real answer: the app's own 429 is not one.
        follow(pins = listOf("B".repeat(43) + "="), check = { Reply.Answer(429) })
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
    }

    /** PN28: a check that waited behind the app's own transfers and never went out says nothing: a running upload is not cut. */
    @Test
    fun aCheckThatNeverGotItsTurnChangesNothing() {
        settings(fallback = true)
        assertTrue("On: what waits is sent", follow())
        assertTrue(follow(check = { Reply.NoConnection(NO_TURN) }))
        assertEquals(PrivateNetwork.Status.ON to 0, PrivateLink.status to closed)
        assertTrue("stopped, the normal route is open: what waits is sent", follow(check = { Reply.NoConnection("dead") }))
        assertEquals(PrivateNetwork.Status.NOT_JOINED to 1, PrivateLink.status to closed)
        assertFalse("nothing changed", follow(pins = emptyList()))
    }

    /** PN29: the app tries by itself only while a sign-in's calls wait: not with the fallback, not On, not after a wipe or with nobody signed in. */
    @Test
    fun onlyASignInsHeldCallsAreWaitedFor() {
        settings(fallback = true)
        follow(check = { Reply.NoConnection("dead") })
        assertFalse("the fallback yes", PrivateLink.holding)
        settings(fallback = false)
        assertTrue(PrivateLink.holding)
        PrivateLink.signedIn = { false }
        assertFalse("nobody is signed in", PrivateLink.holding)
        PrivateLink.signedIn = { true }
        follow()
        assertFalse("On", PrivateLink.holding)
        Safe.wipe(app)
        assertFalse("after a wipe", PrivateLink.holding)
    }

    /** PN27: a check that passed after the lock took its node never ends the wait of a refusal. */
    @Test
    fun aLatePassedCheckNeverEndsTheWait() {
        settings(fallback = true)
        follow(check = { Reply.Unsafe("made-up") })
        assertFalse("the node is up: no start answer is needed yet", PrivateLink.needsStart)
        follow(check = { PrivateLink.locked(); Reply.Answer(200) })
        assertTrue(PrivateLink.needsStart)
        follow()
        assertEquals("no node before the next start answer", 1, starts.size)
    }

    /** PN25: no answer through the tunnel is a failed join: the fallback decides, as for every failed join. */
    @Test
    fun noAnswerThroughTheTunnelIsNotOn() {
        settings(fallback = true)
        follow(check = { Reply.NoConnection("no route") })
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.FAILED} ${PrivateNetwork.FALLBACK_LINE}", PrivateLink.shown())
        assertNull("the fallback yes: the normal way", PrivateLink.proxyFor(server))
        assertEquals("the node is stopped", 1, closed)
        settings(fallback = false)
        follow(check = { Reply.NoConnection("no route") })
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.FAILED} ${PrivateNetwork.HELD_LINE}", PrivateLink.shown())
        assertNotNull("the fallback no: the tunnel stays, nothing goes the normal way", PrivateLink.proxyFor(server))
        follow()
        assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
        assertEquals("rejoined with the kept node, no second key", 1, joins.size)
    }

    /** A lock or a wipe while the join is checked: never "On" for a node that is stopped. */
    @Test
    fun aLockDuringTheCheckIsNeverOn() {
        ShadowLog.clear()
        follow(check = { PrivateLink.locked(); Reply.Answer(200) })
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        assertFalse(PrivateNetwork.CONNECTED == PrivateLink.line)
        follow(check = { Safe.wipe(app); Reply.Answer(200) })
        assertEquals(PrivateNetwork.Status.OFF, PrivateLink.status)
        assertNull(PrivateLink.line)
        assertFalse(ShadowLog.getLogsForTag("PrivateLink").any { it.msg == "status On" })
    }

    // b108, stage 3 (core rows PN13-PN23).

    @Test
    fun noPinsNoJoin() {
        follow(pins = emptyList())
        assertTrue("no join key asked", joins.isEmpty())
        assertNull(PrivateLink.proxyFor("erp.example.com"))
        assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
        assertEquals("${PrivateNetwork.NO_PINS_LINE} ${PrivateNetwork.FALLBACK_LINE}", PrivateLink.shown().second)
    }

    @Test
    fun theRowFollowsTheNode() {
        val told = CopyOnWriteArrayList<PrivateNetwork.Status>()
        PrivateLink.changed = { told += PrivateLink.status }
        try {
            follow(on = false)
            assertEquals(PrivateNetwork.Status.OFF to PrivateNetwork.OFF_LINE, PrivateLink.shown())
            assertEquals("every follow tells the screen", listOf(PrivateNetwork.Status.OFF), told.toList())
            told.clear()
            follow()
            assertEquals(listOf(PrivateNetwork.Status.JOINING, PrivateNetwork.Status.ON), told.toList())
            assertEquals(PrivateNetwork.Status.ON to PrivateNetwork.CONNECTED, PrivateLink.shown())
            PrivateLink.locked()
            assertEquals(PrivateNetwork.Status.NOT_JOINED, PrivateLink.status)
            Safe.wipe(app)
            assertEquals(PrivateNetwork.Status.OFF, PrivateLink.status)
        } finally {
            PrivateLink.changed = {}
        }
    }

    /** B6.3: what the app really logs over a join, a refusal, a refused pin, the lock and a wipe: the fixed words, nothing else. */
    @Test
    fun theLogHoldsOnlyTheFixedWords() {
        ShadowLog.clear()
        follow()
        PrivateLink.locked()
        failures = 1 // the kept node does not start again, so a new key is asked (and refused)
        follow { Reply.Answer(417, "the sentence of $server", fields = mapOf("code" to "control_unavailable")) }
        val noCertificate = java.lang.reflect.Proxy.newProxyInstance(
            javax.net.ssl.SSLSession::class.java.classLoader, arrayOf(javax.net.ssl.SSLSession::class.java),
        ) { _, method, _ -> if (method.name == "getPeerCertificates") throw javax.net.ssl.SSLPeerUnverifiedException(server) else null } as javax.net.ssl.SSLSession
        assertFalse(PrivateLink.pinned(pins, { _, _ -> true }).verify(server, noCertificate))
        Safe.wipe(app)
        assertEquals(
            listOf("status Joining", "status On", "status Not joined", "status Joining", "join failed: IllegalStateException", "status Not joined", "pin refused", "status Off"),
            ShadowLog.getLogsForTag("PrivateLink").map { it.msg },
        )
        val all = ShadowLog.getLogs().joinToString("\n") { "${it.tag} ${it.msg} ${it.throwable ?: ""}" }
        for (secret in listOf(server, control, key, "100.100.0.5", String(secretState), "made-up-proxy-secret")) assertFalse(secret, secret in all)
    }

    @Test
    fun aRefusalIsSaidInTheAppsOwnWords() {
        settings(fallback = false)
        follow { Reply.Answer(417, "the server's sentence", fields = mapOf("code" to "control_unavailable")) }
        assertEquals(PrivateNetwork.REFUSED_CONTROL, PrivateLink.line)
        assertTrue("a new try can help: Join", PrivateLink.asks)
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.REFUSED_CONTROL} ${PrivateNetwork.HELD_LINE}", PrivateLink.shown())
        follow { Reply.Answer(417, fields = mapOf("code" to "too_many_joins")) }
        assertFalse("too many today: no Join", PrivateLink.asks)
    }

    /** PN24: no fingerprint for the join yet: nothing sent, This phone offers Join; after it, the join, and no offer. */
    @Test
    fun theJoinWaitsForItsFingerprint() {
        val told = CopyOnWriteArrayList<String?>()
        PrivateLink.changed = { told += PrivateLink.line }
        try {
            follow { PrivateNetwork.joinOrAsk(null) { error("never sent") } }
            assertTrue(starts.isEmpty())
            assertTrue(PrivateLink.asks)
            assertEquals(PrivateNetwork.ASK_LINE, PrivateLink.line)
            assertEquals("the screen was told of the new line", PrivateNetwork.ASK_LINE, told.last())
            follow { Reply.Answer(403, fields = mapOf("code" to "private_network_not_allowed")) }
            assertFalse("a new try cannot help: no Join", PrivateLink.asks)
            assertEquals(PrivateNetwork.REFUSED_NOT_ALLOWED, told.last())
            follow { PrivateNetwork.joinOrAsk(PrivateNetwork.JOIN_WHAT, joinAnswer) }
            assertFalse(PrivateLink.asks)
            assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
        } finally {
            PrivateLink.changed = {}
        }
    }

    private fun call(server: ServerSocket, method: String = "custom_hr.api.anything"): Reply {
        server.soTimeout = 300
        return HttpTransport("http://$loopback:${server.localPort}").callAs("t", method, emptyMap(), java.util.UUID.randomUUID().toString())
    }

    private fun reached(server: ServerSocket) = runCatching { server.accept().close() }.isSuccess

    private fun held(port: Int, method: String = "custom_hr.api.anything") = PrivateLink.holds(java.net.URI("http://$loopback:$port/api/method/$method"))

    @Test
    fun withoutTheFallbackTheServersCallsAreHeldNotSwitched() {
        PrivateLink.library = null // not in this build: never joined
        PrivateLink.server = loopback
        ServerSocket(0, 1, InetAddress.getByName(loopback)).use { server ->
            val port = server.localPort
            settings(fallback = false)
            follow(host = loopback)
            assertTrue(held(port))
            assertFalse("the start answer", held(port, com.example.erp.core.SignIn.BOOTSTRAP))
            assertFalse("the join", held(port, PrivateNetwork.JOIN_CALL))
            assertTrue("a page outside /api/method/ (the sign-in's own steps are exempt by their caller)", PrivateLink.holds(java.net.URI("http://$loopback:$port/login")))
            assertFalse("another host", PrivateLink.holds(java.net.URI("https", "mail.example.com", "/api/method/x", null)))
            val reply = call(server)
            assertTrue("no connection: kept and sent by itself later: $reply", reply is Reply.NoConnection)
            assertFalse("nothing reached the server", reached(server))
            assertTrue(PrivateLink.shown().second.endsWith(PrivateNetwork.HELD_LINE))
            // The settings are read at every call: the fallback yes, the normal route at once, and the row says so.
            settings(fallback = true)
            assertFalse(held(port))
            assertTrue(PrivateLink.shown().second.endsWith(PrivateNetwork.FALLBACK_LINE))
            // The account's sign-in is read at every call too.
            settings(fallback = false)
            PrivateLink.signedIn = { false }
            assertFalse("signed out: sign-in on the public address", held(port))
        }
    }

    /** Opus review of b108: held before the start answer, in a background send's own process, and while a join runs. */
    @Test
    fun theKeptRuleHoldsWhereTheSettingsAreNotLoaded() {
        PrivateLink.server = loopback
        ServerSocket(0, 1, InetAddress.getByName(loopback)).use { server ->
            val port = server.localPort
            PrivateLink.keep(app, true, fresh = true)
            // A new process (the background send): the settings are the defaults, the kept rule is read.
            SettingsInUse.now = AppSettings.DEFAULTS
            PrivateLink.load(app)
            assertTrue(held(port))
            assertTrue(call(server) is Reply.NoConnection)
            assertFalse(reached(server))
            // While a join is on its way, nothing else goes on the public address.
            var during: Boolean? = null
            follow(host = loopback, join = { during = held(port); joinAnswer() })
            assertEquals(true, during)
            assertFalse("joined: through the node", held(port))
            // The company system says the fallback is yes again: kept at the next start answer, not held.
            PrivateLink.keep(app, false, fresh = true)
            PrivateLink.locked()
            assertFalse(held(port))
            PrivateLink.keep(app, true, fresh = true)
            Safe.wipe(app)
            PrivateLink.load(app)
            assertFalse("every wipe forgets the rule", held(port))
        }
    }

    @Test
    fun theTunnelsCertificateMustMatchAPinOfTheVerifiedChain() {
        val root = app.resources.openRawResource(R.raw.chat_root_isrg_x1).use { java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(it) } as java.security.cert.X509Certificate
        val other = app.resources.openRawResource(R.raw.chat_root_isrg_x2).use { java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(it) } as java.security.cert.X509Certificate
        val pin = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256").digest(root.publicKey.encoded))
        fun session(certificates: Array<java.security.cert.Certificate>?) = java.lang.reflect.Proxy.newProxyInstance(
            javax.net.ssl.SSLSession::class.java.classLoader, arrayOf(javax.net.ssl.SSLSession::class.java),
        ) { _, method, _ -> if (method.name == "getPeerCertificates") certificates ?: throw javax.net.ssl.SSLPeerUnverifiedException("none") else null } as javax.net.ssl.SSLSession
        val anyName = javax.net.ssl.HostnameVerifier { _, _ -> true }
        val asSent: (Array<java.security.cert.X509Certificate>, String) -> List<java.security.cert.X509Certificate> = { chain, _ -> chain.toList() }
        assertTrue("the current pin", PrivateLink.pinned(listOf(pin), anyName, asSent).verify(server, session(arrayOf(root))))
        assertTrue("the next pin beside it", PrivateLink.pinned(listOf(pins.single(), pin), anyName, asSent).verify(server, session(arrayOf(root))))
        assertFalse("no pin matches", PrivateLink.pinned(pins, anyName, asSent).verify(server, session(arrayOf(root))))
        assertFalse("no pins", PrivateLink.pinned(emptyList(), anyName, asSent).verify(server, session(arrayOf(root))))
        assertFalse("no certificates", PrivateLink.pinned(listOf(pin), anyName, asSent).verify(server, session(null)))
        assertFalse("the name check still counts", PrivateLink.pinned(listOf(pin), { _, _ -> false }, asSent).verify(server, session(arrayOf(root))))
        // CVE-2016-2402 class: an unpinned leaf with the pinned certificate added after it. The phone's trust rules build
        // the chain from the leaf (here: up to another root); the added certificate is not in it, so it is refused.
        val builtFromTheLeaf: (Array<java.security.cert.X509Certificate>, String) -> List<java.security.cert.X509Certificate> = { chain, _ -> listOf(chain.first(), other) }
        assertFalse("a pinned certificate merely added to the sent chain", PrivateLink.pinned(listOf(pin), anyName, builtFromTheLeaf).verify(server, session(arrayOf(other, root))))
        val refuses: (Array<java.security.cert.X509Certificate>, String) -> List<java.security.cert.X509Certificate> = { _, _ -> throw java.security.cert.CertificateException("not trusted") }
        assertFalse("a chain that does not verify", PrivateLink.pinned(listOf(pin), anyName, refuses).verify(server, session(arrayOf(root))))
    }

    @Test
    fun newPinsNewCheckSamePinsSameCheck() {
        follow()
        val first = PrivateLink.check()
        follow()
        assertTrue("same pins: same check, connections may be reused", first === PrivateLink.check())
        PrivateLink.locked()
        follow(pins = pins + ("B".repeat(43) + "="))
        assertTrue("new pins: a new check, nothing verified with the old pins is reused", first !== PrivateLink.check())
    }

    /** The transport: through the node, the connection's verifier is the pin check; straight, the phone's own; held: no connection. */
    @Test
    fun theTransportPinsOnlyTheNodesConnections() {
        follow()
        val base = "https://" + server
        val address = java.net.URI("$base/api/method/x")
        val proxied = HttpTransport(base, route = { java.net.Proxy(java.net.Proxy.Type.HTTP, java.net.InetSocketAddress(loopback, 1)) }).open(address) as javax.net.ssl.HttpsURLConnection
        assertTrue(proxied.hostnameVerifier === PrivateLink.check())
        val straight = HttpTransport(base, route = { null }).open(address) as javax.net.ssl.HttpsURLConnection
        assertTrue(straight.hostnameVerifier !== PrivateLink.check())
        val error = runCatching { HttpTransport(base, route = { null }, held = { true }).open(address) }.exceptionOrNull()
        assertTrue("$error", error is PrivateLink.NotJoined)
    }

    /** Opus recheck 1: a cold start's resume, before any start answer, never overwrites the kept rule. */
    @Test
    fun aResumeBeforeTheStartAnswerKeepsTheRule() {
        PrivateLink.server = loopback
        PrivateLink.keep(app, true, fresh = true)
        SettingsInUse.now = AppSettings.DEFAULTS // a cold start: the defaults, private_network no
        follow(on = false, host = loopback) // what the resume and the unlock run
        PrivateLink.load(app)
        assertTrue(held(4443))
    }

    /** Opus recheck 2: the default check verifies the chain itself; a pinned certificate merely sent along is refused. */
    @Test
    fun theDefaultCheckNeverPinsTheCertificatesAsSent() {
        fun load(id: Int) = app.resources.openRawResource(id).use { java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(it) } as java.security.cert.X509Certificate
        val pinned = load(R.raw.chat_root_isrg_x1)
        val leaf = load(R.raw.chat_root_isrg_x2)
        val pin = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256").digest(pinned.publicKey.encoded))
        val session = java.lang.reflect.Proxy.newProxyInstance(javax.net.ssl.SSLSession::class.java.classLoader, arrayOf(javax.net.ssl.SSLSession::class.java)) { _, method, _ ->
            if (method.name == "getPeerCertificates") arrayOf<java.security.cert.Certificate>(leaf, pinned) else null
        } as javax.net.ssl.SSLSession
        // With the certificates as sent, the pinned one is in the list and this would pass; verified, it never is.
        assertFalse(PrivateLink.pinned(listOf(pin), { _, _ -> true }).verify(server, session))
    }

    /** Opus recheck 4: any other address of the server is held too; only the sign-in's own steps keep the public address. */
    @Test
    fun everyAddressOfTheServerIsHeldButTheSignInsOwnSteps() {
        PrivateLink.server = server
        settings(fallback = false)
        val base = "https://" + server
        val http = HttpTransport(base, route = { null })
        for (path in listOf("/files/a.pdf", "/private/files/b.jpg", "/app/home", "/api/resource/Task")) {
            val error = runCatching { http.open(java.net.URI(base + path)) }.exceptionOrNull()
            assertTrue("$path: $error", error is PrivateLink.NotJoined)
        }
        assertTrue("the sign-in's own page", http.open(java.net.URI("$base/login"), signIn = true) is javax.net.ssl.HttpsURLConnection)
        assertTrue("the start answer", http.open(java.net.URI("$base/api/method/${com.example.erp.core.SignIn.BOOTSTRAP}")) is javax.net.ssl.HttpsURLConnection)
    }
}
