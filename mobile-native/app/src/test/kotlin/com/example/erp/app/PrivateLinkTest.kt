package com.example.erp.app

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
        Safe.wipe(app)
        PrivateLink.library = null
        Session.lock()
    }

    /** A made-up pin (b108): without one the node is never joined (PN16). */
    private val pins = listOf("A".repeat(43) + "=")

    private fun follow(on: Boolean = true, signedIn: Boolean = true, fallback: Boolean = true, pins: List<String> = this.pins, host: String = "erp.example.com", join: () -> Reply = joinAnswer) =
        PrivateLink.follow(app, on, signedIn, host, pins, fallback, join)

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
        fun ask(host: String, port: Int, type: java.net.Authenticator.RequestorType) =
            java.net.Authenticator.requestPasswordAuthentication(host, null, port, "http", "pn", "basic", null, type)
        val got = ask(loopback, 18123, java.net.Authenticator.RequestorType.PROXY)
        assertNotNull(got)
        assertEquals("pn", got!!.userName)
        assertEquals("made-up-proxy-secret", String(got.password))
        assertNull("another host", ask("192.0.2.1", 18123, java.net.Authenticator.RequestorType.PROXY))
        assertNull("another port", ask(loopback, 18124, java.net.Authenticator.RequestorType.PROXY))
        assertNull("a server, not the proxy", ask(loopback, 18123, java.net.Authenticator.RequestorType.SERVER))
        PrivateLink.locked()
        assertNull("the node is down", ask(loopback, 18123, java.net.Authenticator.RequestorType.PROXY))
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

    @Test
    fun aRefusalIsSaidInTheAppsOwnWords() {
        follow(fallback = false) { Reply.Answer(417, "the server's sentence", fields = mapOf("code" to "too_many_joins")) }
        assertEquals(PrivateNetwork.REFUSED_TOO_MANY, PrivateLink.line)
        assertEquals(PrivateNetwork.Status.NOT_JOINED to "${PrivateNetwork.REFUSED_TOO_MANY} ${PrivateNetwork.HELD_LINE}", PrivateLink.shown())
    }

    /** PN24: no fingerprint for the join yet: nothing sent, This phone offers Join; after it, the join, and no offer. */
    @Test
    fun theJoinWaitsForItsFingerprint() {
        follow { Reply.Answer(428, fields = mapOf("code" to PrivateNetwork.ASK_CODE)) }
        assertTrue(starts.isEmpty())
        assertTrue(PrivateLink.asks)
        assertEquals(PrivateNetwork.ASK_LINE, PrivateLink.line)
        follow { Reply.Answer(403, fields = mapOf("code" to "private_network_not_allowed")) }
        assertFalse("a new try cannot help: no Join", PrivateLink.asks)
        follow()
        assertFalse(PrivateLink.asks)
        assertEquals(PrivateNetwork.Status.ON, PrivateLink.status)
    }

    @Test
    fun withoutTheFallbackTheServersCallsAreHeldNotSwitched() {
        PrivateLink.library = null // not in this build: never joined
        ServerSocket(0, 1, InetAddress.getByName(loopback)).use { server ->
            follow(fallback = false, host = loopback)
            assertTrue(PrivateLink.holds(java.net.URI("http://$loopback:${server.localPort}/api/method/custom_hr.api.anything")))
            assertFalse("the start answer", PrivateLink.holds(java.net.URI("http://$loopback/api/method/${com.example.erp.core.SignIn.BOOTSTRAP}")))
            assertFalse("the join", PrivateLink.holds(java.net.URI("http://$loopback/api/method/${PrivateNetwork.JOIN_CALL}")))
            assertFalse("a sign-in page", PrivateLink.holds(java.net.URI("http://$loopback/login")))
            assertFalse("another host", PrivateLink.holds(java.net.URI("https", "mail.example.com", "/api/method/x", null)))
            server.soTimeout = 300
            val reply = HttpTransport("http://$loopback:${server.localPort}").callAs("t", "custom_hr.api.anything", emptyMap(), java.util.UUID.randomUUID().toString())
            assertTrue("no connection: kept and sent by itself later: $reply", reply is Reply.NoConnection)
            assertTrue("nothing reached the server", runCatching { server.accept().close() }.isFailure)
            assertTrue(PrivateLink.shown().second.endsWith(PrivateNetwork.HELD_LINE))
            // The fallback yes: the normal route again, and the row says so.
            follow(fallback = true, host = loopback)
            assertFalse(PrivateLink.holds(java.net.URI("http://$loopback:${server.localPort}/api/method/custom_hr.api.anything")))
            assertTrue(PrivateLink.shown().second.endsWith(PrivateNetwork.FALLBACK_LINE))
            // Signed out (a wipe): sign-in uses the public address, never held.
            follow(fallback = false, host = loopback)
            Safe.wipe(app)
            assertFalse(PrivateLink.holds(java.net.URI("http://$loopback:${server.localPort}/api/method/custom_hr.api.anything")))
        }
    }

    @Test
    fun theTunnelsCertificateMustMatchAPin() {
        val root = app.resources.openRawResource(R.raw.chat_root_isrg_x1).use { java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(it) }
        val pin = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256").digest(root.publicKey.encoded))
        fun session(certificates: Array<java.security.cert.Certificate>?) = java.lang.reflect.Proxy.newProxyInstance(
            javax.net.ssl.SSLSession::class.java.classLoader, arrayOf(javax.net.ssl.SSLSession::class.java),
        ) { _, method, _ -> if (method.name == "getPeerCertificates") certificates ?: throw javax.net.ssl.SSLPeerUnverifiedException("none") else null } as javax.net.ssl.SSLSession
        val anyName = javax.net.ssl.HostnameVerifier { _, _ -> true }
        assertTrue("the current pin", PrivateLink.pinned(listOf(pin), anyName).verify(server, session(arrayOf(root))))
        assertTrue("the next pin beside it", PrivateLink.pinned(listOf(pins.single(), pin), anyName).verify(server, session(arrayOf(root))))
        assertFalse("no pin matches", PrivateLink.pinned(pins, anyName).verify(server, session(arrayOf(root))))
        assertFalse("no pins", PrivateLink.pinned(emptyList(), anyName).verify(server, session(arrayOf(root))))
        assertFalse("no certificates", PrivateLink.pinned(listOf(pin), anyName).verify(server, session(null)))
        assertFalse("the name check still counts", PrivateLink.pinned(listOf(pin)) { _, _ -> false }.verify(server, session(arrayOf(root))))
        // A connection through the node gets the pin check; the same pins give the same check (connections may be reused).
        follow()
        val connection = java.net.URL("https://$server/").openConnection() as javax.net.ssl.HttpsURLConnection
        val before = connection.hostnameVerifier
        PrivateLink.pin(connection)
        assertTrue(connection.hostnameVerifier !== before)
        val again = java.net.URL("https://$server/").openConnection() as javax.net.ssl.HttpsURLConnection
        PrivateLink.pin(again)
        assertTrue(connection.hostnameVerifier === again.hostnameVerifier)
    }
}
