package com.example.erp.app.hybrid

import android.os.Looper
import com.example.erp.app.KeyOutcome
import com.example.erp.core.Asserted
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.hybrid.Channel
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import com.example.erp.core.hybrid.Noise
import java.io.DataInputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.util.Base64
import java.util.Collections
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Ignore
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * One sign-in on a computer on the phone's side ([HybridRun]) against a pretend relay on this computer and a simulated
 * computer (the core's own initiator): the whole sign-in, a made key discarded when its answer never reached the
 * computer, one sign-in at a time and the gate opening again, Back during a stuck connect ending at once, not a code.
 * The key, the Bluetooth advert and the clock are pretend; the camera and the phone are never touched.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HybridRunTest {
    private val site = "login.example.org"
    private val scope = KeyScope.of(site)!!
    private val runs = mutableListOf<HybridRun>()

    @After
    fun stopAll() {
        runs.forEach { it.stop() }
        waitFor { true }
        com.example.erp.core.hybrid.Gate.leave() // a failed test must not leave the gate shut for the next
    }

    /** Lets the main thread run what was posted, until [done] holds (10 s at most). */
    private fun waitFor(done: () -> Boolean) {
        val until = System.currentTimeMillis() + 10_000
        while (System.currentTimeMillis() < until) {
            shadowOf(Looper.getMainLooper()).idle()
            if (done()) return
            Thread.sleep(20)
        }
        shadowOf(Looper.getMainLooper()).idle()
        assertTrue("waited 10 s", done())
    }

    // ---- the simulated computer ------------------------------------------------------------------------------

    private class Computer {
        val identity = Hybrid.newKeyPair()
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        private val ephemeral = Hybrid.newKeyPair()
        private lateinit var noise: Noise
        lateinit var channel: Channel

        /** The QR code, CBOR written by hand: map(2) {0: compressed point, 1: secret}. */
        val qrText: String
            get() {
                val key = identity.public as ECPublicKey
                val x = Hybrid.uncompressed(key).copyOfRange(1, 33)
                val data = byteArrayOf(0xa2.toByte(), 0, 0x58, 33, if (key.w.affineY.testBit(0)) 3 else 2) + x + byteArrayOf(1, 0x50) + secret
                val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
                return "FIDO:/" + data.toList().chunked(7).joinToString("") { chunk ->
                    val n = java.nio.ByteBuffer.wrap((chunk + List(8 - chunk.size) { 0.toByte() }).toByteArray()).order(java.nio.ByteOrder.LITTLE_ENDIAN).long
                    n.toString().padStart(if (chunk.size == 7) 17 else tail[chunk.size], '0')
                }
            }

        fun hear(advert: ByteArray): ByteArray {
            val plain = Hybrid.readAdvert(Hybrid.eidKey(secret), advert)!!
            noise = Noise(identity.public as ECPublicKey, Hybrid.psk(secret, plain))
            return noise.start(ephemeral)
        }

        fun finish(answer: ByteArray) {
            channel = noise.finish(answer, ephemeral, identity.private)
        }
    }

    private fun text(s: String) = byteArrayOf((0x60 + s.length).toByte()) + s.toByteArray()

    /** getAssertion {1: rpId, 2: hash}. */
    private fun signRequest(rpId: String = site) = byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte(), 0xa2.toByte(), 1) + text(rpId) + byteArrayOf(2, 0x58, 32) + ByteArray(32) { 8 }

    /** makeCredential {1: hash, 2: {id}, 3: {id}, 4: [{alg: -7, type}]}. */
    private fun makeRequest() = byteArrayOf(1, Hybrid.CMD_MAKE_CREDENTIAL.toByte(), 0xa4.toByte(), 1, 0x58, 32) + ByteArray(32) { 6 } +
        byteArrayOf(2, 0xa1.toByte()) + text("id") + text(site) + byteArrayOf(3, 0xa1.toByte()) + text("id") + byteArrayOf(0x41, 5) +
        byteArrayOf(4, 0x81.toByte(), 0xa2.toByte()) + text("alg") + byteArrayOf(0x26) + text("type") + text("public-key")

    // ---- the pretend relay -----------------------------------------------------------------------------------

    private class Relay(val answers: Boolean = true) : AutoCloseable {
        val server = ServerSocket(0, 1, InetAddress.getLoopbackAddress())
        @Volatile
        var socket: Socket? = null
        lateinit var input: DataInputStream
        lateinit var output: OutputStream

        /** Accepts the phone and answers its upgrade (or never does, [answers] false). */
        fun accept() {
            server.soTimeout = 10_000 // no wait without a limit
            val s = server.accept().also { socket = it }
            s.soTimeout = 10_000
            input = DataInputStream(s.getInputStream())
            output = s.getOutputStream()
            val lines = mutableListOf<String>()
            val line = StringBuilder()
            while (true) {
                val c = input.read()
                if (c < 0) return
                if (c == '\n'.code) {
                    if (line.toString() == "\r") break
                    lines += line.toString().trimEnd('\r')
                    line.setLength(0)
                } else line.append(c.toChar())
            }
            if (!answers) return
            val key = lines.first { it.startsWith("Sec-WebSocket-Key: ") }.removePrefix("Sec-WebSocket-Key: ")
            val accept = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray()))
            output.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: $accept\r\n" +
                "Sec-WebSocket-Protocol: fido.cable\r\nX-Cable-Routing-Id: 0a0b0c\r\n\r\n").toByteArray())
        }

        fun send(payload: ByteArray) {
            val head = if (payload.size < 126) byteArrayOf(0x82.toByte(), payload.size.toByte()) else byteArrayOf(0x82.toByte(), 126, (payload.size shr 8).toByte(), payload.size.toByte())
            output.write(head + payload)
            output.flush()
        }

        /** The next binary message from the phone, unmasked. */
        fun receive(): ByteArray {
            while (true) {
                val first = input.readUnsignedByte()
                val second = input.readUnsignedByte()
                val length = when (val low = second and 0x7f) {
                    126 -> input.readUnsignedShort()
                    127 -> input.readLong().toInt()
                    else -> low
                }
                val mask = ByteArray(4).also { input.readFully(it) }
                val payload = ByteArray(length).also { input.readFully(it) }
                if (first and 0x0f == 2) return ByteArray(length) { (payload[it].toInt() xor mask[it % 4].toInt()).toByte() }
            }
        }

        override fun close() {
            socket?.close()
            server.close()
        }
    }

    private class Pretend(val relay: Relay) {
        val states: MutableList<RunState> = Collections.synchronizedList(mutableListOf())
        @Volatile
        var advert: ByteArray? = null
        var makeDone: ((KeyOutcome<Created>) -> Unit)? = null
        val discarded: MutableList<ByteArray> = Collections.synchronizedList(mutableListOf())
        val created = Created(ByteArray(16) { 3 }, null, ByteArray(148) { 1 }, byteArrayOf(7), listOf(byteArrayOf(8)))
        val parts = RunParts(
            make = { _: CreateRequest, done -> makeDone = done },
            sign = { _: GetRequest, done -> done(KeyOutcome.Done(Asserted(ByteArray(16) { 4 }, null, ByteArray(37), byteArrayOf(9), byteArrayOf(2)))) },
            discard = { id -> discarded += id; true },
            relay = { raw, path ->
                raw.connect(InetSocketAddress(InetAddress.getLoopbackAddress(), relay.server.localPort), 5_000)
                RelaySocket.open(raw, "relay.test", path)
            },
            announce = { data, _ -> advert = data; {} },
        )

        fun ended(): RunState.Ended? = states.toList().filterIsInstance<RunState.Ended>().firstOrNull()
    }

    private fun start(computer: Computer, pretend: Pretend): HybridRun? =
        HybridRun.start(scope, computer.qrText, pretend.parts) { pretend.states += it }?.also { runs += it }

    /** Up to the agreed channel: the relay answers, the computer hears the advert and shakes hands. */
    private fun connected(computer: Computer, pretend: Pretend) {
        val accepted = Thread { pretend.relay.accept() }.apply { isDaemon = true }.also { it.start() }
        assertNotNull(start(computer, pretend))
        accepted.join(5_000)
        waitFor { pretend.advert != null }
        pretend.relay.send(computer.hear(pretend.advert!!))
        computer.finish(pretend.relay.receive())
        computer.channel.open(pretend.relay.receive()) // the post-handshake message
    }

    @Test
    fun aWholeSignInEndsDoneAfterTheComputersShutdown() {
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            relay.send(computer.channel.seal(signRequest()))
            // The fingerprint question runs on the main thread: let it run before reading the answer.
            waitFor { RunState.Answered in pretend.states }
            val answer = computer.channel.open(relay.receive())
            assertEquals(1, answer[0].toInt())
            assertEquals(Hybrid.STATUS_OK, answer[1].toInt())
            relay.send(computer.channel.seal(byteArrayOf(Hybrid.FRAME_SHUTDOWN.toByte())))
            waitFor { pretend.ended() != null }
            assertTrue(pretend.ended()!!.done)
            assertEquals(HybridWords.SIGNED, pretend.ended()!!.sentence)
            assertTrue(pretend.discarded.isEmpty())
        }
    }

    @Test
    fun aMadeKeyWhoseAnswerNeverReachedTheComputerIsDiscarded() {
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            relay.send(computer.channel.seal(makeRequest()))
            waitFor { pretend.makeDone != null }
            relay.close() // the connection is lost while the fingerprint question is open
            waitFor { pretend.ended() != null }
            assertFalse(pretend.ended()!!.done)
            pretend.makeDone!!(KeyOutcome.Done(pretend.created)) // the fingerprint matched too late
            waitFor { pretend.discarded.isNotEmpty() }
            assertArrayEquals(pretend.created.credentialId, pretend.discarded.single())
        }
    }

    @Test
    fun oneSignInAtATimeBackEndsAStuckConnectAtOnceAndTheGateOpensAgain() {
        Relay(answers = false).use { relay -> // the relay takes the connection and never answers its upgrade
            val first = Pretend(relay)
            val accepted = Thread { relay.accept() }.apply { isDaemon = true }.also { it.start() }
            val run = start(Computer(), first)
            assertNotNull(run)
            accepted.join(5_000)
            // A second code while the first is open: refused, the first goes on.
            val second = Pretend(relay)
            assertNull(start(Computer(), second))
            waitFor { second.ended() != null }
            assertEquals(HybridWords.BUSY, second.ended()!!.sentence)
            assertNull(first.ended())
            // Back: ended within a second or two, not after the connect's own time limit.
            val asked = System.currentTimeMillis()
            run!!.stop()
            waitFor { first.ended() != null }
            assertTrue("Back took ${System.currentTimeMillis() - asked} ms", System.currentTimeMillis() - asked < 3_000)
            assertEquals(HybridWords.CANCELLED, first.ended()!!.sentence)
            // The gate is open again for a new code.
            Relay(answers = false).use { other ->
                val third = Pretend(other)
                Thread { other.accept() }.apply { isDaemon = true }.start()
                assertNotNull(start(Computer(), third))
            }
        }
    }

    /** Fails until b19's per-key counter is merged and wired (the seam [EVEN_COUNTER_WIRED]; cleanup 2.66 (i)). */
    @Ignore("until b19's AppKey counter (nextEven) is merged: sir's contract p173, even counter on this route, no tablet key")
    @Test
    fun aComputerSignInUsesAnEvenCounterAndNeverATabletKey() {
        assertTrue("the QR route signs with nextEven() and refuses a tablet key", EVEN_COUNTER_WIRED)
    }

    @Test
    fun anythingButASignInCodeEndsAtOnce() {
        Relay().use { relay ->
            val pretend = Pretend(relay)
            assertNull(HybridRun.start(scope, "https-free text", pretend.parts) { pretend.states += it })
            assertEquals(HybridWords.NOT_A_CODE, pretend.ended()!!.sentence)
        }
    }
}
