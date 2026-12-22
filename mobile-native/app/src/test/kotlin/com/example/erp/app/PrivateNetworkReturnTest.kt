package com.example.erp.app

import android.content.Context
import android.net.ConnectivityManager
import android.os.Looper
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import com.example.erp.core.Attendance
import com.example.erp.core.BackgroundSend
import com.example.erp.core.Door
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.Signup
import com.example.erp.core.Tokens
import com.example.erp.core.Tracer
import java.net.URI
import java.time.Duration
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowNetwork

/**
 * PN29 on the app's own screen ([MainActivity]): the signal comes back and the private network with it, and what waited
 * goes, with no tap, no lock and no unlock. The server and the node library are played; a call is held, sent through the
 * tunnel or sent the normal way exactly as [HttpTransport.open] decides it.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class PrivateNetworkReturnTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app get() = RuntimeEnvironment.getApplication()
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val before = oneAccount.get(null)
    private val host = "erp.example.invalid"
    private val base = "https:" + "//$host" // in two parts: no address in the source
    private val pins = listOf("A".repeat(43) + "=")
    private val item = "11111111-2222-4333-8444-555555555555"
    private lateinit var account: Account
    private var screen: ActivityController<MainActivity>? = null

    /** What reached the server, by method; [tunnelled]: those of them that came through the tunnel. */
    private val arrived = CopyOnWriteArrayList<String>()
    private val tunnelled = CopyOnWriteArrayList<String>()

    /** The server ends the sign-in: every signed call and renewal is refused with its code. */
    @Volatile private var ended = false

    /** The server's own node is down: the phone has signal, no join succeeds. Each try is counted; [hang] holds it. */
    @Volatile private var nodeDown = false
    private val tries = AtomicInteger()
    @Volatile private var hang: CountDownLatch? = null

    /** How far the phone's clock since its start has moved on beyond the test's own. */
    @Volatile private var later = 0L
    @Volatile private var minimum = "0.0.0"

    @Volatile private var signal = true
    @Volatile private var fallback = "no"

    /** Whether the tunnel carries calls; what goes into a dead one is lost only once the node stops. */
    @Volatile private var tunnel = true
    @Volatile private var starts = 0
    private val stopped = CountDownLatch(1)

    /** A send is on its way in the dead tunnel: only then is the check there given up. */
    private val inside = CountDownLatch(1)

    private val library = PrivateLink.Library { _, _, _, _, _, _, store ->
        tries.incrementAndGet()
        hang?.await(20, TimeUnit.SECONDS)
        if (!signal || nodeDown) throw IllegalStateException("no signal")
        store.write("_machinekey", byteArrayOf(1))
        starts++
        object : PrivateLink.Running {
            override val port = 18123
            override val secret = "made-up-proxy-secret"
            override fun close() = stopped.countDown()
            override fun leave() = Unit
        }
    }

    private fun start() = mapOf(
        "user" to "a@example.com", "full_name" to "Person A", "manager" to "false", "sites" to "[]", "check_in_sites" to "[]", "version" to "0.2.0",
        "contract" to SignIn.KNOWN_CONTRACTS.first(), "minimum_app_version" to minimum, "decision_windows" to TestWindows.JSON,
        "settings" to """{"private_network": "yes", "private_network_fallback": "$fallback", "private_network_pins": ["${pins.single()}"]}""",
    )

    private inner class Played : HttpTransport(base, "0.1.0") {
        override fun form(method: String, fields: String, trackingId: String, bearer: String?, streamed: Boolean): Reply = if (ended) ENDED else Reply.NoConnection("not played")

        override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean, start: Boolean, go: () -> Boolean): Reply {
            val through = PrivateLink.proxyFor(host) != null
            if (!through && PrivateLink.holds(URI("$base/api/method/$method"))) return Reply.NoConnection("NotJoined")
            if (!signal) return Reply.NoConnection("no signal")
            if (through && !tunnel) {
                if (method == PrivateNetwork.CHECK_CALL) {
                    inside.await(5, TimeUnit.SECONDS)
                } else {
                    inside.countDown()
                    stopped.await(20, TimeUnit.SECONDS)
                    Thread.sleep(500) // its run is still on its way when the node has stopped
                }
                return Reply.NoConnection("lost in the tunnel")
            }
            arrived += method
            if (through) tunnelled += method
            if (ended) return ENDED
            return when (method) {
                SignIn.BOOTSTRAP -> Reply.Answer(200, fields = start())
                Requests.STATUS -> Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))
                else -> Reply.Answer(200)
            }
        }
    }

    @Before
    fun aSignedInPhone() {
        Safe.wipe(app)
        Recover.reset()
        SettingsInUse.start(com.example.erp.core.AppSettings.DEFAULTS) // once in a process: the screen made below keeps the start answer's
        Session.back() // an earlier test's screen left; its clock is not this test's
        Session.open(ByteArray(32) { 7 })
        Session.askOnArrival = false
        PrivateLink.library = library
        PrivateLink.server = host
        account = Account(app, SignInConfig(base, "client-1", host, "/signed-in"), "0.1.0", PhoneLock(app), Tracer(), running = { android.os.SystemClock.elapsedRealtime() + later }, boot = { 1 }, transport = { _, _ -> Played() })
        oneAccount.set(null, account)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
        assertTrue(Safe(app).put(Account.TOKENS, Tokens("access-1", "refresh-1", System.currentTimeMillis() + 3_600_000).sealed()))
    }

    @After
    fun restore() {
        stopped.countDown()
        hang?.countDown()
        screen?.let { runCatching { it.pause().stop() }; it.destroy() }
        OutboxStore.of(app).forget()
        SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS
        PrivateLink.server = null
        PrivateLink.signedIn = { true }
        Safe.wipe(app)
        PrivateLink.library = null
        Session.lock()
        Recover.reset()
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        oneAccount.set(null, before)
        Session.askOnArrival = true
    }

    /** The start answer was read, the person joined once ([check]: how that went), and own work waits on the phone. */
    private fun joined(check: () -> Reply = { Reply.Answer(200) }) {
        account.start()
        assertTrue(account.signedIn)
        assertEquals("the played settings are in use", pins to (fallback == "yes"), PrivateNetwork.pins(SettingsInUse.now) to SettingsInUse.now.privateNetworkFallback)
        PrivateLink.follow(app, true, true, host, pins, check) {
            Reply.Answer(200, fields = mapOf("key" to "hskey-auth-MADEupKEY0123456789", "control_url" to "https:" + "//control.example.com", "server_address" to "100.100.0.5:443", "expires_in" to "600"))
        }
        assertEquals(1, starts)
        assertTrue(
            OutboxStore.of(app).keep(
                Pending(item, Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$item\",\"offline\":true}"), "Check in at Site A, without signal", Outbox.ownDoc("SITE-A", java.time.LocalDate.now()), "in|SITE-A", "a@example.com", System.currentTimeMillis(), Outbox.ONE_DAY_MS),
            ),
        )
        arrived.clear()
        tries.set(0)
    }

    /** Whether a call of [method] to the server is held now, as [HttpTransport.open] asks it. */
    private fun held(method: String) = PrivateLink.proxyFor(host) == null && PrivateLink.holds(URI("$base/api/method/$method"))

    private fun sentThroughTheTunnel() {
        settle("what waited is sent") { Attendance.CHECK_IN in arrived }
        assertTrue("through the tunnel, never the normal way", Attendance.CHECK_IN in tunnelled)
    }

    private fun screen() = Robolectric.buildActivity(MainActivity::class.java).also { screen = it }.setup()

    /** The work of other threads, and what they hand to the main one, without the clock moving. */
    private fun settle(what: String, done: () -> Boolean) {
        val until = System.nanoTime() + 10_000_000_000L
        while (!done() && System.nanoTime() < until) {
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(20)
        }
        assertTrue("$what; the server got $arrived", done())
    }

    /** The clock moves [seconds], one at a time, so each second's work can end. */
    private fun pass(seconds: Int) = repeat(seconds) {
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(1))
        Thread.sleep(10)
    }

    private fun networkReturns() {
        val manager = shadowOf(app.getSystemService(ConnectivityManager::class.java))
        manager.networkCallbacks.toList().forEach { it.onAvailable(ShadowNetwork.newInstance(7)) }
        pass(63) // MainActivity's 2 s and up to 60 s at random
    }

    private fun words() = PrivateLink.shown().first

    /** The recheck's 1: a refused pin, an unlock without signal, the fallback no. Out of sight, so no recovery pass helps. */
    @Test
    fun afterARefusedPinTheSignalsReturnAsksTheStartAnswerAndSendsWhatWaits() {
        joined { Reply.Unsafe("made-up") }
        PrivateLink.locked() // the lock; the unlock without signal has only the kept start answer
        signal = false
        screen().pause().stop()
        settle("not joined") { words() == PrivateNetwork.Status.NOT_JOINED }
        signal = true
        networkReturns()
        settle("joined again by itself") { words() == PrivateNetwork.Status.ON }
        sentThroughTheTunnel()
        assertEquals("one start answer asked", 1, arrived.count { it == SignIn.BOOTSTRAP })
        assertEquals(2, starts)
    }

    /** The older case: the node could not start at an unlock without signal. The same return, no start answer needed. */
    @Test
    fun aNodeThatCouldNotStartWithoutSignalStartsAtTheSignalsReturn() {
        joined()
        PrivateLink.locked()
        signal = false
        screen().pause().stop()
        settle("not joined") { words() == PrivateNetwork.Status.NOT_JOINED }
        signal = true
        networkReturns()
        settle("joined by itself") { words() == PrivateNetwork.Status.ON }
        sentThroughTheTunnel()
        assertEquals("the settings are not in doubt", 0, arrived.count { it == SignIn.BOOTSTRAP })
    }

    /**
     * The recheck's 3: the tunnel works again but the phone never left its network (one weak bar), so nothing tells the
     * app: the recovery passes put the row right.
     */
    @Test
    fun theRowIsOnAgainOnceTheTunnelWorksWithoutAnyNetworkChange() {
        joined()
        signal = false
        screen()
        Recover.known(true) // the phone calls its network good all the while
        settle("the row says it") { words() == PrivateNetwork.Status.NOT_JOINED }
        signal = true
        pass(30)
        settle("the row follows") { words() == PrivateNetwork.Status.ON }
        assertEquals("the node had stayed up", 1, starts)
        sentThroughTheTunnel()
    }

    /** A dead tunnel at a site: the tries slow down (5 s, 15 s, 60 s, 5 minutes). */
    @Test
    fun aDeadTunnelIsTriedAtASlowingPace() {
        joined()
        val checks = java.util.concurrent.atomic.AtomicInteger()
        account = Account(app, account.config, "0.1.0", PhoneLock(app), Tracer(), boot = { 1 }, transport = { _, _ ->
            object : HttpTransport(base, "0.1.0") {
                override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean, start: Boolean, go: () -> Boolean): Reply {
                    if (method == PrivateNetwork.CHECK_CALL) checks.incrementAndGet()
                    return Reply.NoConnection("no signal")
                }
            }
        })
        assertTrue(account.opened())
        oneAccount.set(null, account)
        screen()
        Recover.known(true)
        pass(600)
        val seen = checks.get()
        assertTrue("tried again, but slowly: $seen checks in 10 minutes", seen in 4..12)
    }

    /**
     * The recheck's 2, the fallback yes: a send went into the dead tunnel; its node is stopped, and the send goes again
     * the normal way at once, although the lost run was still on its way.
     */
    @Test
    fun whatADeadTunnelLostIsSentTheNormalWayAtOnce() {
        fallback = "yes"
        joined()
        tunnel = false
        screen()
        settle("sent the normal way") { Attendance.CHECK_IN in arrived }
        assertEquals(PrivateNetwork.Status.NOT_JOINED, words())
    }

    /** PN20 (Opus review of fcf34352f, B1): the app opened but not unlocked, its door Out: a background send is held. */
    @Test
    fun theLockedAppHoldsAsWell() {
        joined()
        Session.lock()
        Session.askOnArrival = false
        account = Account(app, account.config, "0.1.0", PhoneLock(app), Tracer(), boot = { 1 }, transport = { _, _ -> Played() }) // a new process
        oneAccount.set(null, account)
        screen()
        assertTrue("nobody is in yet", account.door is Door.Out)
        assertTrue(held(Attendance.CHECK_IN))
        assertTrue(held(BackgroundSend.ISSUE))
        assertTrue("the start answer is never held", !held(SignIn.BOOTSTRAP))
    }

    /** B1: the server asks for a newer app: its calls wait too. */
    @Test
    fun anAppThatMustUpdateHoldsAsWell() {
        joined()
        PrivateLink.locked()
        nodeDown = true
        screen()
        minimum = "9.0.0"
        account.start()
        assertTrue(account.door is Door.Update)
        assertTrue(held(Attendance.CHECK_IN))
    }

    /** B1: past the offline hours the door is Stuck: what waits never goes the normal way, and goes once the phone is joined again. */
    @Test
    fun pastTheOfflineHoursWhatWaitsStillTakesOnlyTheTunnel() {
        joined()
        PrivateLink.locked()
        signal = false
        val screen = screen()
        screen.pause().stop()
        later = Duration.ofDays(2).toMillis()
        account.start() // no answer
        assertTrue("${account.door}", account.door is Door.Stuck)
        signal = true
        networkReturns()
        assertEquals("held, not sent the normal way", emptyList<String>(), arrived.filter { it == Attendance.CHECK_IN })
        screen.start().resume()
        Recover.known(true)
        pass(40)
        settle("in again, joined by itself") { words() == PrivateNetwork.Status.ON }
        sentThroughTheTunnel()
    }

    /** B1, the other side: with no sign-in on the phone nothing of a new one, a new phone or the old one's end is held. */
    @Test
    fun afterTheServerEndedTheSignInNothingIsHeld() {
        joined()
        PrivateLink.locked()
        screen().pause().stop()
        PrivateLink.locked()
        assertTrue(held(Attendance.CHECK_IN))
        ended = true
        SettingsInUse.now.let { assertTrue(it.privateNetwork && !it.privateNetworkFallback) }
        account.start()
        assertTrue("${account.door}", account.door is Door.Out)
        assertEquals("the phone still knows whose data it holds", "a@example.com", account.user)
        assertEquals(emptyList<String>(), OPEN.filter(::held))
        assertTrue("no idle tries for nobody", !PrivateLink.holding)
        // A pair renewed under a lock key that is gone since is nobody's sign-in either (a key erase, then "Ask for a new key").
        Account::class.java.getDeclaredField("freshKey").apply { isAccessible = true }.set(account, "an erased key")
        Account::class.java.getDeclaredField("fresh").apply { isAccessible = true }.set(account, Tokens("access-2", "refresh-2", Long.MAX_VALUE))
        assertEquals(emptyList<String>(), OPEN.filter(::held))
    }

    @Test
    fun afterASignOutNothingIsHeldAndNothingIsTried() {
        joined()
        screen()
        settle("joined") { words() == PrivateNetwork.Status.ON }
        account.signOut(null)
        assertEquals(emptyList<String>(), OPEN.filter(::held))
        assertTrue(!PrivateLink.holding)
        arrived.clear()
        Session.open(ByteArray(32) { 8 }) // the next person's key: the app is open, nobody is in
        Recover.network(false)
        Recover.network(true)
        networkReturns()
        assertEquals("no join, no call", 0 to emptyList<String>(), tries.get() to arrived.toList())
    }

    /** The server ended the sign-in while its calls waited: the recovery stops, so no screen is told that its tries are slow. */
    @Test
    fun aSignInThatEndedLeavesNoRecoveryRunning() {
        joined()
        PrivateLink.locked()
        signal = false
        screen()
        Recover.known(true)
        settle("not joined") { words() == PrivateNetwork.Status.NOT_JOINED }
        pass(3)
        signal = true
        ended = true
        account.start()
        assertTrue("${account.door}", account.door is Door.Out)
        pass(130)
        assertTrue("nothing fails any more", !Recover.slow)
    }

    /** The lock's key is gone and its safe could not be emptied: what is left opens for nobody, so a new key can be asked for. */
    @Test
    fun aSignInWhoseLockKeyIsGoneHoldsNothing() {
        joined()
        PrivateLink.locked()
        screen().pause().stop()
        PrivateLink.locked()
        assertTrue(held(Attendance.CHECK_IN))
        Session.lock()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().putString(PhoneLock.LOSS, com.example.erp.core.KeyLoss.NEW_FINGERPRINT.name).commit()
        assertTrue("the sealed pair is still there", Safe(app).sealed(Account.TOKENS) != null)
        assertEquals(emptyList<String>(), OPEN.filter(::held))
    }

    /** S1: with the fallback yes a recovery pass starts no node: new calls would go into a tunnel that may be dead. */
    @Test
    fun withTheFallbackARecoveryPassStartsNoNode() {
        fallback = "yes"
        joined()
        PrivateLink.locked()
        nodeDown = true
        screen()
        settle("the return to the app tried once") { tries.get() == 1 && words() == PrivateNetwork.Status.NOT_JOINED }
        Recover.network(false)
        Recover.network(true)
        pass(30)
        assertEquals(1, tries.get())
        networkReturns()
        settle("the network's return still tries") { tries.get() == 2 }
    }

    /** S3: nothing is tried or asked for a sign-out that is due, or while the door is not In (its own recovery asks then). */
    @Test
    fun noTryWhileASignOutIsDueOrNobodyIsIn() {
        joined { Reply.Unsafe("made-up") }
        PrivateLink.locked()
        signal = false
        screen().pause().stop()
        signal = true
        val marks = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        marks.edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
        networkReturns()
        marks.edit().remove(Account.SIGN_OUT_DUE).commit()
        assertEquals("a sign-out is due", emptyList<String>(), arrived.toList())
        signal = false
        later = Duration.ofDays(2).toMillis()
        account.start()
        assertTrue(account.door is Door.Stuck)
        signal = true
        networkReturns()
        assertEquals("not In", emptyList<String>(), arrived.toList())
        assertEquals(1, starts)
    }

    /** S3: a network that flaps every second for a minute, then one that returns again and again while a try hangs. */
    @Test
    fun aFlappingNetworkNeverPilesUpTries() {
        joined()
        PrivateLink.locked()
        signal = false
        screen()
        settle("the return to the app tried") { tries.get() >= 1 && words() == PrivateNetwork.Status.NOT_JOINED }
        val manager = shadowOf(app.getSystemService(ConnectivityManager::class.java))
        repeat(60) {
            Recover.network(false)
            manager.networkCallbacks.toList().forEach { it.onAvailable(ShadowNetwork.newInstance(7)) }
            Recover.network(true)
            pass(1)
        }
        val flapped = tries.get()
        assertTrue("$flapped tries in 60 changes", flapped <= 5)
        pass(70)
        settle("quiet again") { words() == PrivateNetwork.Status.NOT_JOINED }
        val before = tries.get()
        val held = CountDownLatch(1)
        hang = held
        repeat(8) { networkReturns() }
        assertEquals("one try hangs", before + 1, tries.get())
        hang = null
        held.countDown()
        settle("it ended") { words() == PrivateNetwork.Status.NOT_JOINED }
        Thread.sleep(300)
        assertTrue("${tries.get() - before} tries for 8 returns", tries.get() - before <= 2)
    }

    private companion object {
        val ENDED = Reply.Answer(401, fields = mapOf("code" to "sign_in_ended"))

        /** Sign-up, new phone, the old sign-in's end: the calls a phone with no sign-in on it must be able to make. */
        val OPEN = listOf(Signup.REQUEST, Signup.STATUS, Signup.REKEY_REQUEST, Signup.REKEY_CUE, Signup.REKEY_FACE, SignIn.REVOKE, SignIn.FORGET_PHONE, BackgroundSend.REVOKE)
    }
}
