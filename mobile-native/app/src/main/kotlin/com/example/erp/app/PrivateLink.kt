package com.example.erp.app

import android.content.Context
import android.util.Base64
import androidx.core.content.edit
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import java.io.File
import java.net.Authenticator
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy
import java.net.URI
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import java.security.KeyStore
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/**
 * The private network on the phone (b94, stage 1; rules in core [PrivateNetwork]). Off by default (setting B71): then
 * nothing here runs and every connection is opened exactly as before. On, signed in and unlocked: a one-time join key
 * from `pn_join`, the node started, and the app's own HTTPS to the server's name sent through the node's proxy on
 * 127.0.0.1 to the server's private address. TLS stays the app's own inside the tunnel, so the certificate rules
 * (`network_security.xml`) still check the server's name; the proxy allows only that one name and only with a
 * password made new at every start.
 *
 * The node's state (its private key among it) is kept only in the safe ([Safe], sealed with the data key, no backup),
 * so a locked app cannot start it and the node stops at the lock ([locked]). Every wipe ([Safe.wipe]: sign-out, the
 * safety sign-out, the key's erase) removes the node: it is told to leave, its state and folder go.
 *
 * [library] (b98): the gomobile binding of `mobile-native/pn` ([PnLibrary] on [PnBinding]) when the build has the library
 * (`pn/build-aar.sh`, checked by SHA-256); null without it, and then the setting on gives one quiet line and changes
 * nothing while the fallback is yes (with it no, the server's calls are held: [holds]). The Go library is loaded only at the first join (the setting on, signed in, unlocked).
 * ponytail: the node runs only while the app is open; no background service (stage 1).
 *
 * Stage 3 (b108; core rows PN13-PN23): the tunnel's TLS is also checked against the pins the company system sends
 * (B74, current and next, [check]; no pins: never joined); while not joined, the server's calls take the normal route
 * only when the fallback (B73) allows it, otherwise they are held as "no connection" ([holds]) and This phone says so
 * ([status], [shown]). Never a silent switch: a pin refusal is "unsafe", never a fallback.
 *
 * On is said only after one checked call through the tunnel (PN25, [prove]). A refused certificate or pin leaves the
 * node up, so the server's calls stay in the tunnel and are refused there and This phone says Not joined, until the app
 * locks or restarts. Then no node is up, the fallback decides as always, and the node starts only after the next start
 * answer (PN27): it brings corrected pins, and the tunnel that refused the old ones could not.
 */
object PrivateLink {
    /** One running node: the proxy's port and password (memory only), and the one name it carries. */
    interface Running {
        val port: Int
        val secret: String
        fun close()
        fun leave()
    }

    /** The node's sealed state, read and written by the library. Empty / false: nothing kept, or the app is locked. */
    interface Store {
        fun read(key: String): ByteArray
        fun write(key: String, value: ByteArray): Boolean
    }

    /** The node library. Throws when joining fails (nothing then keeps running). */
    fun interface Library {
        fun start(dir: String, hostname: String, controlUrl: String, joinKey: String, host: String, target: String, store: Store): Running
    }

    /** The node's name on the private network: the same neutral word on every phone, never a person's or a phone's name. */
    const val HOSTNAME = "app-phone"

    @Volatile
    var library: Library? = PnBinding.go?.let(::PnLibrary)

    private class Up(val node: Running, val host: String) {
        /** PN25: its certificate or pin was refused; a later try without an answer does not open the normal route. */
        @Volatile
        var refused = false
    }

    @Volatile
    private var up: Up? = null

    private val gate = Any()

    /** Changes at every wipe: a join that was on its way across a wipe leaves at once, never stays (sign-out wins). */
    @Volatile
    private var generation = 0

    /** Counts every join begun (under this object's monitor, as [follow] runs): a leaving node's cleanup never removes a newer join's state. */
    @Volatile
    private var started = 0

    /** PN22: This phone's row. */
    @Volatile
    var status = PrivateNetwork.Status.OFF
        private set

    /** PN24: This phone offers "Join" (one fingerprint, then [follow] again): the last join needs a new signature. */
    @Volatile
    var asks = false
        private set

    /** Told at every change of [status], [line] or [asks] (on whichever thread): the open screen reads [shown] again. */
    @Volatile
    var changed: () -> Unit = {}

    /** PN19-PN21: the server's name, whose calls [holds] may hold (a test sets its own). */
    @Volatile
    internal var server: String? = try {
        URI(BuildConfig.SERVER).host
    } catch (e: java.net.URISyntaxException) {
        null
    }

    /**
     * PN20, PN21: whether a sign-in is on this phone (also locked, or past the offline hours), read at every call; the app's
     * screen sets the account's ([Account.holdsSignIn]). A process without a screen runs only a background send, which is
     * always for a signed-in person: true.
     */
    @Volatile
    var signedIn: () -> Boolean = { true }

    /**
     * PN20 (Opus review of b108): the hold rule (`private_network` yes and the fallback no) as the company system last
     * said, kept in plain preferences (not secret), so a process started by a background send, or the open app before
     * its start answer, holds as well. Written at every start answer and resume ([keep]); gone at every wipe.
     */
    @Volatile
    private var kept = false

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /**
     * PN27: the last check was refused (the certificate, a pin): no node starts before the next start answer. Kept as
     * [kept] is, so a restart of the app waits too; gone with a passed check, that answer and every wipe.
     */
    @Volatile
    private var waits = false

    private fun waits(context: Context, now: Boolean) {
        if (waits == now) return
        waits = now
        prefs(context).edit { putBoolean(WAITS, now) }
    }

    /**
     * Only at the company system's start answer (Account), before anything is sent: the rule as it says it now. [fresh]:
     * it came from the server just now, not from the safe, so its pins are the ones to try (PN27).
     */
    fun keep(context: Context, hold: Boolean, fresh: Boolean) {
        kept = hold
        prefs(context).edit { putBoolean(HOLD, hold) }
        if (fresh) waits(context, false)
    }

    /** At a process start (the open app, the background send): the kept rule, and whether a start answer is waited for. */
    fun load(context: Context) {
        kept = prefs(context).getBoolean(HOLD, false)
        waits = prefs(context).getBoolean(WAITS, false)
    }

    /** PN29: the refused pins are waited out (PN27) and no node is up: only a new start answer helps, so the app asks for one by itself. */
    val needsStart: Boolean get() = waits && up == null

    /** PN29: a sign-in's calls wait for the node, so the app tries by itself (MainActivity) until it is On; never after a sign-out. */
    val holding: Boolean get() = holdRule() && signedIn() && status != PrivateNetwork.Status.ON && status != PrivateNetwork.Status.OFF

    /** The settings in use now, or the kept rule: hold the server's calls while not joined. */
    private fun holdRule(): Boolean = SettingsInUse.now.let { it.privateNetwork && !it.privateNetworkFallback } || kept

    /** PN17, PN18: one verifier per pin set (a new set gives new connections: none verified with older pins is reused). */
    @Volatile
    private var pins: List<String> = emptyList()

    @Volatile
    private var verifier: HostnameVerifier = pinned(emptyList())

    /** The line for This phone; null: nothing to say (the setting is off). */
    @Volatile
    var line: String? = null
        private set

    private const val STATE = "pn.state."
    private const val JOINED = "pn.joined"
    private const val USER = "pn"

    /** PN22: the row's status and line, for This phone. Not joined with the node up (PN25): the calls wait, whatever the fallback. */
    fun shown(): Pair<PrivateNetwork.Status, String> = status.let { now ->
        now to PrivateNetwork.line(now, line?.takeIf { it != PrivateNetwork.CONNECTED && it != PrivateNetwork.CONNECTING }, fallback = !holdRule() && up == null)
    }

    /** This phone's own words about the last Join (the fingerprint question's trouble, for example no key): on the row. */
    fun tell(why: String) {
        line = why
        set(status)
    }

    /** Every change of the row (its state, its line, Join) is told, so the open screen never shows an old line. */
    private fun set(now: PrivateNetwork.Status) {
        synchronized(gate) { put(now) }
        changed()
    }

    /** Under the gate, so a lock's or a wipe's word is never overwritten by an older one ([said]). */
    private fun put(now: PrivateNetwork.Status) {
        if (now != status) android.util.Log.i("PrivateLink", PrivateNetwork.logLine(now)) // B6.3
        status = now
    }

    /** What the check of [of] showed, only while it is still the node that is up: a lock or a wipe meanwhile has said its own. */
    private fun said(of: Up, now: PrivateNetwork.Status, words: String) {
        synchronized(gate) {
            if (up !== of) return
            line = words
            put(now)
        }
        changed()
    }

    /**
     * PN19-PN21: a connection to [uri] that must not go out: the node does not carry the server, the fallback is no and
     * the call is not one of the sign-in, start or join calls. Every other address of the server is held too (a page or
     * file outside `/api/method/`); the sign-in's own pages are exempt by their caller ([HttpTransport.hop]), not here. [HttpTransport] then answers "no connection", so unsent
     * work stays and is sent by itself once joined.
     */
    fun holds(uri: URI): Boolean {
        if (uri.host == null || uri.host != server) return false
        val method = uri.path.orEmpty().takeIf { it.startsWith(API) }?.removePrefix(API)
        // Read at every call (Opus review): the settings in use or the kept rule, and whether a sign-in is on this phone now.
        return PrivateNetwork.held(on = holdRule(), fallback = false, signedIn = signedIn(), joined = up?.host == uri.host, method = method)
    }

    /** What [HttpTransport] throws for a held call: an I/O failure, so every caller reads it as "no connection". */
    class NotJoined : java.io.IOException("the company network is not joined")

    /** PN17, PN18: the tunnel's TLS checked against the pins too, for a connection through the node's proxy. */
    fun pin(connection: HttpsURLConnection) {
        connection.hostnameVerifier = verifier
    }

    /** The pin check in use now (one object per pin set). */
    internal fun check(): HostnameVerifier = verifier

    /**
     * PN17, PN18. The pins are compared with the chain the phone's own trust rules built and verified for [host]
     * (`X509TrustManagerExtensions`, the app's trusted roots), never with the certificates as the server sent them: a
     * pinned certificate merely added to a sent chain proves nothing (the CVE-2016-2402 class, Opus review of b108).
     * [name]: the phone's own name check; [verify]: the verified chain (a test passes its own for made-up certificates).
     */
    internal fun pinned(
        set: List<String>,
        name: HostnameVerifier = HttpsURLConnection.getDefaultHostnameVerifier(),
        verify: (Array<X509Certificate>, String) -> List<X509Certificate> = ::verified,
    ): HostnameVerifier = HostnameVerifier { host, session ->
        val chain = try {
            verify(session.peerCertificates.filterIsInstance<X509Certificate>().toTypedArray(), host).map { it.publicKey.encoded }
        } catch (e: SSLPeerUnverifiedException) {
            emptyList()
        } catch (e: CertificateException) {
            emptyList()
        } catch (e: RuntimeException) {
            android.util.Log.w("PrivateLink", "chain not verified: ${e.javaClass.simpleName}")
            emptyList()
        }
        // Fail closed: the name as always, and one key of the verified chain among the pins; refused, the call is "unsafe".
        (name.verify(host, session) && PrivateNetwork.pinned(set, chain)).also { if (!it) android.util.Log.w("PrivateLink", PrivateNetwork.PIN_REFUSED) }
    }

    /** The phone's default trust rules (the app's network security configuration), with the host-aware check. */
    private val trust by lazy {
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(null as KeyStore?)
        android.net.http.X509TrustManagerExtensions(factory.trustManagers.filterIsInstance<X509TrustManager>().first())
    }

    /** The chain as verified for [host]; throws [CertificateException] when it does not verify. */
    private fun verified(chain: Array<X509Certificate>, host: String): List<X509Certificate> =
        // authType "RSA" is not used to check a server chain (Conscrypt ignores it).
        trust.checkServerTrusted(chain, "RSA", host)

    /** The proxy for a connection to [host], only while the node carries that name; null: open it as before. */
    fun proxyFor(host: String?): Proxy? {
        val now = up ?: return null
        if (host == null || host != now.host) return null
        return Proxy(Proxy.Type.HTTP, InetSocketAddress(LOOPBACK, now.node.port))
    }

    /**
     * Brings the node to what the setting and the app's state want. Off the main thread (joining waits for the network).
     * [join] asks `pn_join` as the signed-in person; [check] is one call to the server (PN25), which goes through the
     * tunnel because the node is up by then. True: what waits is sent now (On, or a dead node stopped and the normal
     * route open again: what went into it meanwhile was lost).
     */
    @Synchronized
    fun follow(context: Context, on: Boolean, signedIn: Boolean, serverHost: String, pins: List<String>, check: () -> Reply, join: () -> Reply): Boolean {
        var stopped = false
        val newPins = pins != this.pins
        if (newPins) {
            this.pins = pins
            verifier = pinned(pins)
        }
        when (PrivateNetwork.want(on, library != null, signedIn, Session.isOpen, pins.isNotEmpty())) {
            PrivateNetwork.Want.OFF -> {
                close()
                line = if (on) line else null
                set(if (on) PrivateNetwork.Status.NOT_JOINED else PrivateNetwork.Status.OFF)
            }
            PrivateNetwork.Want.NOT_IN_BUILD -> notJoined(PrivateNetwork.NOT_IN_BUILD_LINE)
            PrivateNetwork.Want.NO_PINS -> notJoined(PrivateNetwork.NO_PINS_LINE)
            PrivateNetwork.Want.JOIN -> if (up == null && waits) {
                line = PrivateNetwork.FAILED
                set(PrivateNetwork.Status.NOT_JOINED)
            } else if (up == null) {
                asks = false
                line = PrivateNetwork.CONNECTING
                set(PrivateNetwork.Status.JOINING)
                val refused = start(context, serverHost, join)
                if (refused == null) {
                    stopped = prove(context, check, proven = false)
                } else {
                    line = refused
                    set(PrivateNetwork.Status.NOT_JOINED)
                }
            } else {
                // PN28: at every follow, by itself: a tunnel that died, or pins that changed, never stay On.
                stopped = prove(context, check, proven = !newPins && status == PrivateNetwork.Status.ON)
            }
        }
        return stopped || status == PrivateNetwork.Status.ON
    }

    /**
     * PN25: On only after [check], one call through the tunnel, was answered. Refused (the certificate, a pin): Not joined
     * with the node kept up. No answer: a failed join, so the node stops where the fallback lets the app work the normal
     * way; it stays up where the calls are held anyway, or where the server was refused before. [proven]: On, with these
     * pins: an answer the app may have given itself (a 401, a 429: nothing sent), or a check that never got its turn behind
     * the app's own transfers, then changes nothing. True: the node was stopped and the normal route is open.
     */
    private fun prove(context: Context, check: () -> Reply, proven: Boolean): Boolean {
        val (now, made) = synchronized(gate) { up to generation }
        if (now == null) return false // locked or wiped meanwhile
        val reply = check()
        when (PrivateNetwork.proof(reply)) {
            PrivateNetwork.Proof.PASSED -> {
                now.refused = false
                synchronized(gate) { if (up === now) waits(context, false) } // a wipe or a refusal since then keeps its own word
                said(now, PrivateNetwork.Status.ON, PrivateNetwork.CONNECTED)
            }
            PrivateNetwork.Proof.REFUSED -> {
                now.refused = true
                synchronized(gate) { if (generation == made) waits(context, true) } // also when locked meanwhile, never after a wipe
                said(now, PrivateNetwork.Status.NOT_JOINED, PrivateNetwork.FAILED)
            }
            PrivateNetwork.Proof.NO_ANSWER -> {
                if (proven && (reply is Reply.Answer || (reply as? Reply.NoConnection)?.reason == NO_TURN)) return false
                said(now, PrivateNetwork.Status.NOT_JOINED, PrivateNetwork.FAILED)
                if (!now.refused && !holdRule() && synchronized(gate) { (up === now).also { if (it) up = null } }) {
                    stop(now.node)
                    changed() // the line's second half: the normal connection is in use
                    return true
                }
            }
        }
        return false
    }

    private fun notJoined(why: String) {
        close()
        line = why
        set(PrivateNetwork.Status.NOT_JOINED)
    }

    /** Null: joined; otherwise the line why not (PN23: a refusal in the app's own words). */
    private fun start(context: Context, serverHost: String, join: () -> Reply): String? {
        val lib = library ?: return PrivateNetwork.FAILED
        val safe = Safe(context)
        val kept = safe.get(JOINED)?.split('\n')?.takeIf { it.size == 2 }
        val made = generation
        started++
        // With a kept node: rejoin with no key. A failed rejoin (the control server removed the idle node): a new key, once.
        for (fresh in if (kept != null) listOf(false, true) else listOf(true)) {
            val joined = if (fresh) {
                join().let { reply ->
                    PrivateNetwork.read(reply) ?: return PrivateNetwork.refusal(reply).also { asks = PrivateNetwork.asks(reply) }
                }
            } else null
            // The kept node goes only once a new join key is here: a refused or lost pn_join keeps it for the next try.
            if (fresh) forgetState(context)
            val control = joined?.controlUrl ?: kept!![0]
            val target = joined?.serverAddress ?: kept!![1]
            val node = try {
                lib.start(dir(context).path, HOSTNAME, control, joined?.key.orEmpty(), PrivateNetwork.target(serverHost), target, SealedStore(safe, made))
            } catch (e: Exception) {
                android.util.Log.w("PrivateLink", "join failed: ${e.javaClass.simpleName}")
                continue
            }
            answerProxy(node) // before the node is used: it answers only for this node, once it is the one up
            // The join's control server and address, sealed before the gate: nothing under the gate takes Session's
            // monitor (Session.lock holds it while it calls [locked], which takes the gate: review b94, 1).
            val wrote = joined == null || safe.put(JOINED, "$control\n$target")
            val held = wrote && synchronized(gate) {
                // Signed out or erased while joining: it leaves. Locked while joining: it stops, its state stays sealed.
                // Session.isOpen only reads the key's state; it takes no monitor of Session's.
                if (generation == made && Session.isOpen) {
                    up = Up(node, serverHost)
                    true
                } else {
                    false
                }
            }
            if (!held) {
                if (generation != made) {
                    safe.remove(JOINED)
                    leave(node)
                    // What the node wrote after the wipe goes too (cleanup 3.60 b); no newer join can run meanwhile: this
                    // runs under the monitor every join takes.
                    forgetState(context)
                    dir(context).deleteRecursively()
                } else {
                    stop(node)
                }
                // Locked while joining: a new key was used, so a new try needs a new fingerprint (Join); wiped: nothing.
                asks = fresh && generation == made
                return PrivateNetwork.FAILED
            }
            return null
        }
        asks = true // the node did not start with a new key (it is used): a new try needs a new fingerprint
        return PrivateNetwork.FAILED
    }

    /**
     * The proxy's password for the app's own connections: only for a proxy question from this phone itself at this port.
     * The address is compared, never the host's text: Android asks with the address's looked-up name, normally
     * "localhost" (`AuthenticatorAdapter`: `proxyAddress.getHostName()`), and passes the address itself as the site.
     */
    private fun answerProxy(node: Running) {
        Authenticator.setDefault(object : Authenticator() {
            override fun getPasswordAuthentication(): PasswordAuthentication? {
                val now = up?.node ?: return null
                if (requestorType != RequestorType.PROXY || requestingSite?.isLoopbackAddress != true || requestingPort != now.port || now !== node) return null
                return PasswordAuthentication(USER, now.secret.toCharArray())
            }
        })
    }

    /** The lock (on the main thread): the node stops on its own thread; its state stays sealed for the next unlock. */
    fun locked() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        set(PrivateNetwork.Status.NOT_JOINED)
        Thread({ stop(was.node) }, "pn-close").start()
    }

    private fun close() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        stop(was.node)
    }

    /**
     * Every wipe (sign-out, the safety sign-out, the key's erase), through [Safe.wipe]: the node is told to leave (best
     * effort, on its own thread: a wipe never waits for the network), its sealed state and its folder go.
     * P323: false when the folder could not be deleted.
     */
    fun wipe(context: Context): Boolean {
        // The joins begun so far, read before the generation changes (review of b98): a join that reads the old
        // generation is counted here or makes the cleanup below stand aside; either way it never loses its state.
        val joinsBefore = started
        val (was, now) = synchronized(gate) {
            generation++
            (up to generation).also { up = null }
        }
        line = null
        kept = false
        waits = false
        prefs(context).edit { remove(HOLD).remove(WAITS) }
        asks = false
        set(PrivateNetwork.Status.OFF)
        forgetState(context)
        val gone = dir(context).deleteRecursively()
        if (was != null) {
            Thread({
                leave(was.node)
                // Whatever the leaving node wrote into its folder goes too (its sealed store refuses writes after the wipe);
                // never when a newer wipe came or a newer join began meanwhile (cleanup 3.60 a): under the monitor every
                // join takes, so none can begin between this check and the removal.
                synchronized(this) {
                    if (generation == now && started == joinsBefore) {
                        forgetState(context)
                        dir(context).deleteRecursively()
                    }
                }
            }, "pn-leave").start()
        }
        return gone
    }

    /** Logged, never thrown: a stop runs on its own thread too, where a throw would end the app. */
    private fun stop(node: Running) {
        runCatching { node.close() }.onFailure { android.util.Log.w("PrivateLink", "stop failed: ${it.javaClass.simpleName}") }
    }

    /** Best effort: the control server removes an idle node by itself. Logged, never thrown (it runs on its own thread). */
    private fun leave(node: Running) {
        runCatching { node.leave() }.onFailure { android.util.Log.w("PrivateLink", "leave failed: ${it.javaClass.simpleName}") }
    }

    private fun forgetState(context: Context) {
        val safe = Safe(context)
        safe.names().filter { it.startsWith(STATE) || it == JOINED }.forEach(safe::remove)
    }

    private fun dir(context: Context) = File(context.noBackupFilesDir, "pn")

    private const val LOOPBACK = "127.0.0.1"
    private const val API = "/api/method/"
    private const val PREFS = "pn"
    private const val HOLD = "hold"
    private const val WAITS = "waits"

    /** [made]: the wipe generation it was made in; after a wipe it writes nothing (a leaving node never writes its key back). */
    private class SealedStore(private val safe: Safe, private val made: Int) : Store {
        override fun read(key: String): ByteArray = safe.get(STATE + key)?.let { Base64.decode(it, Base64.NO_WRAP) } ?: ByteArray(0)
        override fun write(key: String, value: ByteArray): Boolean = generation == made && safe.put(STATE + key, Base64.encodeToString(value, Base64.NO_WRAP))
    }
}
