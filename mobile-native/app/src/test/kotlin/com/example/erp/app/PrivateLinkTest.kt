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

    private val pretend = PrivateLink.Library { dir, control, joinKey, host, target, store ->
        starts += "$control|$joinKey|$host|$target|$dir"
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
            override fun leave() = left.countDown()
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

    private fun follow(on: Boolean = true, signedIn: Boolean = true) = PrivateLink.follow(app, on, signedIn, "erp.example.com", joinAnswer)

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
        assertEquals("https://$control|$key|erp.example.com:443|100.100.0.5:443|${File(app.noBackupFilesDir, "pn").path}", starts.single())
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
        assertTrue("rejoined with the kept state and no key", starts.last().startsWith("https://$control||"))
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
        PrivateLink.follow(app, true, true, "erp.example.com") { Reply.Answer(403, fields = mapOf("code" to "not_allowed")) }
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
        PrivateLink.library = PrivateLink.Library { dir, c, k, h, t, s ->
            inside.countDown()
            go.await(5, TimeUnit.SECONDS)
            pretend.start(dir, c, k, h, t, s)
        }
        val join = thread { follow() }
        assertTrue(inside.await(5, TimeUnit.SECONDS))
        Safe.wipe(app)
        go.countDown()
        join.join(5_000)
        assertTrue("the node that came up after the wipe left", left.await(5, TimeUnit.SECONDS))
        assertNull(PrivateLink.proxyFor("erp.example.com"))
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
}
