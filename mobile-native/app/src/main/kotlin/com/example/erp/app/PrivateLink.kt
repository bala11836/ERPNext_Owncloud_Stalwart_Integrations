package com.example.erp.app

import android.content.Context
import android.util.Base64
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import java.io.File
import java.net.Authenticator
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy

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
 * ponytail: [library] is null in this build: the node library (gomobile binding of `mobile-native/pn`) is stage 2
 * (its build tool and how the binary ships are not vetted yet). Until then the setting on gives one quiet line and
 * changes nothing. The node runs only while the app is open; no background service (stage 1).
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
        fun start(dir: String, controlUrl: String, joinKey: String, host: String, target: String, store: Store): Running
    }

    @Volatile
    var library: Library? = null

    private class Up(val node: Running, val host: String)

    @Volatile
    private var up: Up? = null

    private val gate = Any()

    /** Changes at every wipe: a join that was on its way across a wipe leaves at once, never stays (sign-out wins). */
    @Volatile
    private var generation = 0

    /** The line for This phone; null: nothing to say (the setting is off). */
    @Volatile
    var line: String? = null
        private set

    private const val STATE = "pn.state."
    private const val JOINED = "pn.joined"
    private const val USER = "pn"

    /** The proxy for a connection to [host], only while the node carries that name; null: open it as before. */
    fun proxyFor(host: String?): Proxy? {
        val now = up ?: return null
        if (host == null || host != now.host) return null
        return Proxy(Proxy.Type.HTTP, InetSocketAddress(LOOPBACK, now.node.port))
    }

    /**
     * Brings the node to what the setting and the app's state want. Off the main thread (joining waits for the network).
     * [join] asks `pn_join` as the signed-in person.
     */
    @Synchronized
    fun follow(context: Context, on: Boolean, signedIn: Boolean, serverHost: String, join: () -> Reply) {
        when (PrivateNetwork.want(on, library != null, signedIn, Session.isOpen)) {
            PrivateNetwork.Want.OFF -> {
                close()
                line = if (on) line else null
            }
            PrivateNetwork.Want.NOT_IN_BUILD -> {
                close()
                line = PrivateNetwork.NOT_IN_BUILD_LINE
            }
            PrivateNetwork.Want.JOIN -> if (up == null) {
                line = PrivateNetwork.CONNECTING
                line = if (start(context, serverHost, join)) PrivateNetwork.CONNECTED else PrivateNetwork.FAILED
            }
        }
    }

    private fun start(context: Context, serverHost: String, join: () -> Reply): Boolean {
        val lib = library ?: return false
        val safe = Safe(context)
        val kept = safe.get(JOINED)?.split('\n')?.takeIf { it.size == 2 }
        val made = generation
        // With a kept node: rejoin with no key. A failed rejoin (the control server removed the idle node): a new key, once.
        for (fresh in if (kept != null) listOf(false, true) else listOf(true)) {
            if (fresh) forgetState(context)
            val joined = if (fresh) PrivateNetwork.read(join()) ?: return false else null
            val control = joined?.controlUrl ?: kept!![0]
            val target = joined?.serverAddress ?: kept!![1]
            val node = try {
                lib.start(dir(context).path, control, joined?.key.orEmpty(), PrivateNetwork.target(serverHost), target, SealedStore(safe))
            } catch (e: Exception) {
                android.util.Log.w("PrivateLink", "join failed: ${e.javaClass.simpleName}")
                continue
            }
            answerProxy(node) // before the node is used: it answers only for this node, once it is the one up
            val held = synchronized(gate) {
                // Signed out or erased while joining: it leaves. Locked while joining: it stops, its state stays sealed.
                // The join's control server and address are kept (sealed) under the same lock, so a wipe never misses them.
                if (generation == made && Session.isOpen && (joined == null || safe.put(JOINED, "$control\n$target"))) {
                    up = Up(node, serverHost)
                    true
                } else {
                    false
                }
            }
            if (!held) {
                if (generation != made) node.leave() else node.close()
                return false
            }
            return true
        }
        return false
    }

    /** The proxy's password for the app's own connections: only for a proxy question from 127.0.0.1 at this port. */
    private fun answerProxy(node: Running) {
        Authenticator.setDefault(object : Authenticator() {
            override fun getPasswordAuthentication(): PasswordAuthentication? {
                val now = up?.node ?: return null
                if (requestorType != RequestorType.PROXY || requestingHost != LOOPBACK || requestingPort != now.port || now !== node) return null
                return PasswordAuthentication(USER, now.secret.toCharArray())
            }
        })
    }

    /** The lock (on the main thread): the node stops on its own thread; its state stays sealed for the next unlock. */
    fun locked() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        Thread({ was.node.close() }, "pn-close").start()
    }

    private fun close() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        was.node.close()
    }

    /**
     * Every wipe (sign-out, the safety sign-out, the key's erase), through [Safe.wipe]: the node is told to leave (best
     * effort, on its own thread: a wipe never waits for the network), its sealed state and its folder go.
     */
    fun wipe(context: Context) {
        val was = synchronized(gate) {
            generation++
            up.also { up = null }
        }
        line = null
        if (was != null) Thread({ runCatching { was.node.leave() }.onFailure { android.util.Log.w("PrivateLink", "leave failed: ${it.javaClass.simpleName}") } }, "pn-leave").start()
        forgetState(context)
        dir(context).deleteRecursively()
    }

    private fun forgetState(context: Context) {
        val safe = Safe(context)
        safe.names().filter { it.startsWith(STATE) || it == JOINED }.forEach(safe::remove)
    }

    private fun dir(context: Context) = File(context.noBackupFilesDir, "pn")

    private const val LOOPBACK = "127.0.0.1"

    private class SealedStore(private val safe: Safe) : Store {
        override fun read(key: String): ByteArray = safe.get(STATE + key)?.let { Base64.decode(it, Base64.NO_WRAP) } ?: ByteArray(0)
        override fun write(key: String, value: ByteArray): Boolean = safe.put(STATE + key, Base64.encodeToString(value, Base64.NO_WRAP))
    }
}
