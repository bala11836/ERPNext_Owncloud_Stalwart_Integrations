package com.example.erp.face

import android.content.Context
import com.example.erp.app.Fetched
import com.example.erp.app.Session
import com.example.erp.core.FaceAddon
import com.example.erp.core.FacePhone
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.json.JSONArray
import org.json.JSONObject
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
 * The phone's face part against a pretend server (P135; `core` FacePhone P rows that need the app's parts): every
 * answer shaped exactly as sir's server sends it at ead47fb (face_phone.answer_state, register, download, the short
 * answer of a phone that must wipe), the envelope sealed as face_crypto.seal does, a software key in place of the chip,
 * and the phone's clocks set by the test. Also the face files' download (FaceFiles.runNow) with its own seams.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneFacesTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val b64 = Base64.getEncoder()
    private val day = 86_400_000L

    /** A software key in place of the secure chip: EC P-256, its "chain" is its public key (the server is pretend). */
    private class SoftKey : FaceKey {
        var pair: KeyPair? = null
        var madeRsa = mutableListOf<Boolean>()
        override fun make(context: Context, challenge: ByteArray, rsa: Boolean): List<ByteArray> {
            madeRsa += rsa
            pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            return listOf(pair!!.public.encoded)
        }
        override fun exists() = pair != null
        override fun agree(ephemeral: ByteArray): ByteArray = KeyAgreement.getInstance("ECDH").apply {
            init(pair!!.private)
            doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(ephemeral)), true)
        }.generateSecret()
        override fun unwrap(wrapped: ByteArray): ByteArray = error("not an RSA key")
        var onDelete: () -> Unit = {}
        override fun delete() { onDelete(); pair = null }
    }

    private class Clock(var wall: Long, var up: Long, var boot: Int, var auto: Boolean = true) : FaceClock {
        override fun wall(context: Context) = wall
        override fun up(context: Context) = up
        override fun boot(context: Context) = boot
        override fun autoTime(context: Context) = auto
    }

    private val key = SoftKey()
    private val clock = Clock(100 * 86_400_000L, 1_000, 3)

    @Before
    fun setUp() {
        PhoneFaces.key = key
        PhoneFaces.clock = clock
        Session.open(ByteArray(32) { 7 })
        PhoneFaces.wipe(app)
        app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).edit().clear().commit()
    }

    @After
    fun tearDown() {
        PhoneFaces.onWipe.clear()
        PhoneFaces.beforeRoleWipe.clear()
        PhoneFaces.key = ChipKey
        PhoneFaces.clock = PhoneClock
        PhoneFaces.hookQuietMs = 60_000L
        PhoneFaces.hookCapMs = 600_000L
        FaceFiles.pins = FaceFiles.PINS
        FaceFiles.deleteAll(app)
        Session.lock()
    }

    // ---------- the server's answers, as sir's code at ead47fb shapes them ----------

    private fun state(facePart: Boolean = true, wipe: Boolean = false) = JSONObject()
        .put("face_part", facePart).put("wipe", wipe).put("stop_marking_after_days", 2).put("wipe_after_days", 7)
        .put("server_now", "2026-12-02 10:00:00.123456").put("last_contact", JSONObject.NULL)
        .put("server_now_utc", "2026-12-02T04:30:00+00:00").put("time_zone", "Asia/Kolkata").put("data_epoch", 0)
        .put("settings_version", 4).toString()

    private val limits = JSONObject().put("match_line", 0.45).put("match_margin", 0.05).put("resembles_floor", 0.3)
        .put("live_ok", 0.8).put("live_floor", 0.3).put("reregistration_attempts", 3).put("reregistration_days", 7)
        .put("reregistration_min_hours", 1).put("attempt_window_minutes", 10).put("picks_before_block", 5)
        .put("failed_checks_mark_by_hand", 5).put("hand_marks_before_reregistration", 3).put("days_without_sync_stop", 2)
        .put("days_without_contact_wipe", 7).put("capture_per_hour", 120).put("identify_per_hour", 120).toString()

    private fun phoneAnswer(facePart: Boolean = true, wipe: Boolean = false) = mapOf("phone_state" to state(facePart, wipe), "limits" to limits)

    private fun template(seed: Int): String {
        val b = ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN)
        repeat(512) { b.putFloat((seed * 1000 + it) / 1e6f) }
        return b64.encodeToString(b.array())
    }

    /** One page's sealed content, as face_phone.download builds it. */
    private fun content(workers: List<String>, version: Int = 9, full: Boolean = true, after: String? = null, next: String? = null) = JSONObject()
        .put("version", version).put("since", JSONObject.NULL).put("full", full).put("model_id", "aura-1").put("deletions", JSONArray())
        .put("workers", JSONArray(workers.map { e -> JSONObject().put("employee", e).put("employee_name", "Worker $e").put("registration", JSONArray(listOf(template(1)))).put("adaptive", JSONArray()) }))
        .put("standing", if (after == null) JSONArray() else JSONObject.NULL).put("after", after ?: JSONObject.NULL).put("next", next ?: JSONObject.NULL).toString()

    private fun seal(plain: String, aad: ByteArray): String {
        val eph = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val secret = KeyAgreement.getInstance("ECDH").apply { init(eph.private); doPhase(key.pair!!.public, true) }.generateSecret()
        val k = FacePhone.hkdf(secret, ByteArray(0), "custom_hr face download v1".toByteArray(), 32)
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(k, "AES"), GCMParameterSpec(128, nonce)); updateAAD(aad) }
        return JSONObject().put("format", FacePhone.FORMAT).put("alg", FacePhone.EC).put("ephemeral_public_key", b64.encodeToString(eph.public.encoded))
            .put("nonce", b64.encodeToString(nonce)).put("aad", b64.encodeToString(aad)).put("ciphertext", b64.encodeToString(c.doFinal(plain.toByteArray()))).toString()
    }

    /** A download page's answer as the connection hands it on (every top-level field as text). */
    private fun page(workers: List<String>, phone: String = "FFP-0001", version: Int = 9, after: String? = null, next: String? = null, aadPhone: String = phone): Map<String, String?> =
        phoneAnswer() + mapOf(
            "version" to version.toString(), "full" to "true", "next" to next, "model_id" to "aura-1",
            "workers" to workers.size.toString(), "deletions" to "0",
            "envelope" to seal(content(workers, version, after = after, next = next), FacePhone.aad(aadPhone, version.toLong(), after)),
        )

    /** The server: a reply per method, in order of the calls; [onCall] runs at each call (to play a wipe on the way). */
    private inner class Server {
        val calls = mutableListOf<String>()
        val replies = mutableMapOf<String, ArrayDeque<() -> Reply>>()
        var onCall: (String) -> Unit = {}
        fun on(method: String, vararg r: () -> Reply) { replies.getOrPut(method) { ArrayDeque() }.addAll(r) }
        private val t = Transport { method, _, _ -> calls += method; onCall(method); replies[method]?.removeFirstOrNull()?.invoke() ?: Reply.NoConnection("nothing scripted") }
        val line = FaceLine(t, t, { _, _, _, _, _ -> Fetched.Lost("not here") })
    }

    private fun ok(fields: Map<String, String?>) = { Reply.Answer(200, null, fields) }
    private fun no(status: Int, code: String) = { Reply.Answer(status, "x", mapOf("code" to code)) }
    private val challenge = ok(mapOf("challenge" to b64.encodeToString(ByteArray(32) { 1 }), "expires_in_s" to "600"))
    private val registered = ok(phoneAnswer() + ("phone" to "FFP-0001"))

    /** A registered phone holding the faces of E1 and E2. */
    private fun registeredWithFaces(): Server {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1", "E2"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        return s
    }

    @Test
    fun aPhoneRegistersAndHoldsTheFacesOfItsSites() {
        registeredWithFaces()
        assertEquals("FFP-0001", PhoneFaces.held(app)!!.phone)
        assertTrue(PhoneFaces.markable(app))
        assertEquals(listOf(false), key.madeRsa)
    }

    @Test
    fun aWipeInThePageWipesEvenTheShortAnswer() {
        registeredWithFaces()
        var lastSync = false
        var outbox = false
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> lastSync = true }
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        // The server's exact short answer for a phone that may hold nothing (face_phone.py:622).
        s.on(FacePhone.DOWNLOAD, ok(phoneAnswer(facePart = false, wipe = true) + ("envelope" to null)))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
        assertFalse(key.exists())
        assertTrue("G4: the last sync came first", lastSync)
        assertTrue(outbox)
    }

    @Test
    fun aWipeWhoseRestIsDamagedStillWipes() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(mapOf("phone_state" to JSONObject().put("wipe", true).toString(), "limits" to "{}")))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun aLastPageThatCameButWasNotKeptDropsTheHeldFaces() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        // The last page, sealed for another phone: served (the server marked it delivered), never kept.
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, aadPhone = "FFP-0002")) })
        PhoneFaces.contactNow(app, s.line)
        assertNull("the next download asks for everything", PhoneFaces.faces(app))
        assertNotNull("the registration stays", PhoneFaces.held(app))
    }

    @Test
    fun aLostConnectionBeforeTheLastPageKeepsWhatWasHeld() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, next = "E3")) }, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun aWipeOnTheWayKeepsNothingTheDownloadBrings() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E9"), version = 10)) })
        // Sign-out (or a withdrawal) while the page is on its way: the key goes; give the test key back to seal with.
        s.onCall = { m -> if (m == FacePhone.DOWNLOAD) { val kept = key.pair; PhoneFaces.wipe(app); key.pair = kept } }
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
    }

    @Test
    fun aKeyThatCannotReceiveFacesRegistersAgainWithRsa() {
        registeredWithFaces()
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, no(417, "phone_key_unsupported"), { Reply.Answer(200, null, page(listOf("E1"), version = 10)) })
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true), key.madeRsa)
        assertEquals(setOf("E1"), PhoneFaces.faces(app)!!.workers.keys)
        assertFalse("the waiting captures survive registering again", outbox)
    }

    @Test
    fun aPhoneTheServerForgotOrWhoseKeyIsGoneRegistersAgain() {
        registeredWithFaces()
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, challenge, challenge)
        s.on(FacePhone.REGISTER, registered, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E5"))) }, { Reply.Answer(200, null, page(listOf("E6"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E5"), PhoneFaces.faces(app)!!.workers.keys)
        // The key lost (the chip reset): the next contact makes a new one and registers again.
        key.pair = null
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E6"), PhoneFaces.faces(app)!!.workers.keys)
        assertEquals(3, key.madeRsa.size)
        assertFalse("the waiting captures survive registering again", outbox)
    }

    @Test
    fun aRevokedPhoneWipes() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(403, "phone_revoked"))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertEquals(FacePhone.REVOKED, PhoneFaces.now.value.words)
    }

    @Test
    fun noAnswerForTheDaysWipesWithoutTheKeyOrASignal() {
        registeredWithFaces()
        Session.lock()
        clock.up += 7 * day // the same start of the phone: its running time decides
        clock.wall -= 30 * day // a clock set back changes nothing within one start
        assertTrue(PhoneFaces.wipeIfTooOld(app))
        Session.open(ByteArray(32) { 7 })
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun aClockSetBackAfterARestartWipes() {
        registeredWithFaces()
        clock.boot = 4
        clock.up = 3 * day
        clock.wall += day // one day by the clock, but the phone has run three
        assertFalse(PhoneFaces.markable(app))
        assertTrue("a clock that cannot be trusted wipes (the faces come back with the next download)", PhoneFaces.wipeIfTooOld(app))
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun theTimeAlreadySeenCatchesAClockSetBackAfterARestart() {
        registeredWithFaces()
        clock.up += 4 * day
        PhoneFaces.checkAgeNow(app) // four days seen, not yet seven
        assertNotNull(PhoneFaces.faces(app))
        // Restarted: running for one day, and the clock says only two days since the answer (it must be five or more).
        clock.boot = 4
        clock.up = day
        clock.wall += 2 * day
        PhoneFaces.checkAgeNow(app)
        assertNull(PhoneFaces.faces(app))
        assertEquals("No answer from the server for too long: the faces on this phone were deleted. Connect to get them again.", PhoneFaces.now.value.words)
    }

    @Test
    fun anHonestRestartNeverWipes() {
        registeredWithFaces()
        val min = 60_000L
        clock.boot = 4 // restarted
        clock.up = 10 * min
        clock.wall += 2 * day
        PhoneFaces.checkAgeNow(app) // the screen's start
        clock.up += min
        clock.wall += min
        PhoneFaces.checkAgeNow(app) // the contact's own check, in the same start
        assertNotNull(PhoneFaces.faces(app))
        assertTrue(PhoneFaces.markable(app))
    }

    @Test
    fun aTimeSeenLateInThisStartCountsOnlyTheRunningTimeSinceThen() {
        registeredWithFaces()
        val min = 60_000L
        clock.boot = 4
        clock.up = 2 * 60 * min // two hours after the restart
        clock.wall += 2 * day
        PhoneFaces.checkAgeNow(app)
        clock.up += min
        clock.wall += min
        PhoneFaces.checkAgeNow(app)
        assertNotNull("counting the two hours twice would wipe here", PhoneFaces.faces(app))
        assertTrue(PhoneFaces.markable(app))
    }

    @Test
    fun theSlackNeverAddsUpOverRestartsWithTheClockSetBack() {
        registeredWithFaces()
        val min = 60_000L
        val answeredAt = clock.wall
        var restarts = 0
        // Every morning: restarted, the clock set to one hour after the answer, the app opened within ten minutes.
        while (PhoneFaces.faces(app) != null && restarts < 20) {
            restarts++
            clock.boot += 1
            clock.up = 10 * min
            clock.wall = answeredAt + 60 * min
            PhoneFaces.checkAgeNow(app)
        }
        assertNull("the faces went", PhoneFaces.faces(app))
        assertTrue("within two restarts, not kept for good: $restarts", restarts <= 2)
    }

    @Test
    fun theMarkIsCommittedBeforeAnythingIsDeleted() {
        registeredWithFaces()
        var marked: String? = null
        key.onDelete = { marked = app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).getString("wipe_pending", null) }
        PhoneFaces.wipe(app)
        assertEquals("faces", marked)
        assertNull("and removed last", app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).getString("wipe_pending", null))
    }

    @Test
    fun theFaceFilesStayAtRegisteringAgainAndAtTheSelfWipe() {
        registeredWithFaces()
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertTrue("registering again", files.exists())
        clock.up += 7 * day
        assertTrue(PhoneFaces.wipeIfTooOld(app))
        assertTrue("the self-wipe", files.exists())
    }

    @Test
    fun aContactOfAnEarlierSignInShowsNothing() {
        registeredWithFaces()
        PhoneFaces.now.value = FilesNow(FilesNow.Kind.NONE, "before")
        val s = Server()
        s.on(FacePhone.STATUS, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, FaceLine(s.line.reader, s.line.transport, s.line.fetch) { false })
        assertEquals("before", PhoneFaces.now.value.words)
    }

    @Test
    fun whileTheLastSyncRunsNothingIsMarkedAndTheCardSaysWhy() {
        registeredWithFaces()
        var markable: Boolean? = null
        var words: String? = null
        var signedIn: Boolean? = null
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, same, _ -> markable = PhoneFaces.markable(c); words = PhoneFaces.now.value.words; signedIn = same() }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(false, markable)
        assertEquals("Sending the last attendance captures before face work is removed from this phone", words)
        assertEquals(true, signedIn)
    }

    @Test
    fun aDownloadOnItsWayAtSignOutKeepsNothingAndEndsQuietly() {
        FaceFiles.pins = emptyMap()
        var first = true
        val signOut = { name: String, part: File, size: Long -> if (first) { first = false; FaceFiles.deleteAll(app) }; whole(name, part, size) }
        val now = FaceFiles.runNow(app, files(signOut), false, Env())
        assertEquals(FilesNow.Kind.NONE, now.kind)
        assertEquals("", now.words)
        assertTrue(FaceFiles.kept(app).isEmpty())
    }

    @Test
    fun aClockSetByHandAfterARestartWipes() {
        registeredWithFaces()
        clock.auto = false
        clock.up += 60_000 // the same start: the running time decides, the setting does not matter
        assertTrue(PhoneFaces.markable(app))
        clock.boot = 4
        clock.up = 60_000
        assertFalse(PhoneFaces.markable(app))
        assertTrue(PhoneFaces.wipeIfTooOld(app))
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun hoursNeverCheckedThenARestartWithTheClockSetBackReachTheLimit() {
        registeredWithFaces()
        clock.auto = false // the person set the clock by hand
        clock.boot = 4
        clock.up = 10 * 60_000L
        PhoneFaces.checkAgeNow(app) // the first check after the restart
        clock.up += 20 * 3_600_000L // many hours with no check
        clock.boot = 5
        clock.up = 10 * 60_000L
        clock.wall -= day // and the clock set back
        PhoneFaces.checkAgeNow(app)
        assertNull("the limit was reached", PhoneFaces.faces(app))
    }

    @Test
    fun nothingIsSentForASignInThatEnded() {
        registeredWithFaces()
        val s = Server()
        PhoneFaces.contactNow(app, FaceLine(s.line.reader, s.line.transport, s.line.fetch) { false })
        assertEquals("not one call", emptyList<String>(), s.calls)
    }

    @Test
    fun nothingIsMarkedWhileAHookRunsPastTheCap() {
        PhoneFaces.hookQuietMs = 100
        PhoneFaces.hookCapMs = 200
        registeredWithFaces()
        val running = java.util.concurrent.CountDownLatch(1)
        var markableDuring: Boolean? = null
        var markableAfterCap: Boolean? = null
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, _, progress ->
            markableDuring = PhoneFaces.markable(c)
            // Runs on past the cap; the interrupt at the cap is ignored on purpose.
            repeat(20) { progress(); try { Thread.sleep(50) } catch (_: InterruptedException) {} }
            markableAfterCap = PhoneFaces.markable(c)
            running.countDown()
        }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertFalse("wiped once the cap passed", PhoneFaces.markable(app))
        running.await(5, java.util.concurrent.TimeUnit.SECONDS)
        assertEquals("not markable while the hook runs", false, markableDuring)
        assertEquals("not markable after the cap", false, markableAfterCap)
    }

    @Test
    fun aWipeCutShortIsDoneAgain() {
        registeredWithFaces()
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        // A sign-out's wipe cut short: done again, the face files too (N5).
        app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).edit().putString("wipe_pending", "all").commit()
        PhoneFaces.checkAgeNow(app)
        assertNull(PhoneFaces.faces(app))
        assertFalse(files.exists())
        assertFalse(app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).contains("wipe_pending"))
    }

    @Test
    fun aWriterWithAnOlderTokenWritesNothingAfterAWipe() {
        val token = PhoneFaces.wipeToken()
        assertEquals("written", PhoneFaces.unlessWiped(token) { "written" })
        PhoneFaces.wipe(app)
        assertNull(PhoneFaces.unlessWiped(token) { "written" })
        assertEquals("written", PhoneFaces.unlessWiped(PhoneFaces.wipeToken()) { "written" })
    }

    @Test
    fun aLastSyncWithoutProgressIsNotWaitedForAndOneWithProgressIs() {
        PhoneFaces.hookQuietMs = 200
        PhoneFaces.hookCapMs = 5_000
        registeredWithFaces()
        var finished = false
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, progress -> repeat(12) { Thread.sleep(50); progress() }; finished = true }
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> Thread.sleep(3_000) }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        val began = System.nanoTime()
        PhoneFaces.contactNow(app, s.line)
        val took = (System.nanoTime() - began) / 1_000_000
        assertTrue("the one that reported progress for 600 ms (beyond the 200 ms quiet limit) finished", finished)
        assertTrue("the silent one was given up after its quiet time: $took ms", took < 2_500)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun aLastSyncIsStoppedWaitingForAtTheCapEvenWithProgress() {
        PhoneFaces.hookQuietMs = 200
        PhoneFaces.hookCapMs = 500
        registeredWithFaces()
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, progress -> repeat(100) { Thread.sleep(50); progress() } }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        val began = System.nanoTime()
        PhoneFaces.contactNow(app, s.line)
        assertTrue((System.nanoTime() - began) / 1_000_000 < 2_500)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun registeringAgainIsRefusedAfterAWipeDuringTheContact() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, challenge)
        s.onCall = { m -> if (m == FacePhone.STATUS) PhoneFaces.wipe(app) }
        PhoneFaces.contactNow(app, s.line)
        assertFalse("no new registration after the wipe", FacePhone.CHALLENGE in s.calls)
        assertNull(PhoneFaces.held(app))
    }

    @Test
    fun registeringAgainKeepsTheSelfWipeClock() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertNull("the faces went with the registration", PhoneFaces.faces(app))
        clock.up += 7 * day
        assertTrue("the clock of the last answer still counts", PhoneFaces.wipeIfTooOld(app))
    }

    @Test
    fun theFaceFilesGoAtSignOutButStayAtAWithdrawal() {
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        FaceKit.withdraw(app)
        assertTrue(files.exists())
        FaceKit.forget(app)
        assertFalse(files.exists())
    }

    @Test
    fun noWipeRightAfterInstall() {
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.wipeIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun aThrowingHookNeverStopsTheWipeAndTheLastSyncComesFirst() {
        registeredWithFaces()
        val order = mutableListOf<String>()
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> order += "last sync"; error("the outbox failed") }
        PhoneFaces.onWipe += { order += "outbox wiped"; error("this one failed too") }
        PhoneFaces.onWipe += { order += "second wipe hook" }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf("last sync", "outbox wiped", "second wipe hook"), order)
        assertNull(PhoneFaces.faces(app))
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun aLockBetweenPagesStopsTheContact() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, next = "E3")) }, { Reply.Answer(200, null, page(listOf("E4"), version = 10, after = "E3")) })
        s.onCall = { m -> if (m == FacePhone.DOWNLOAD) Session.lock() }
        PhoneFaces.contactNow(app, s.line)
        assertEquals("one page asked, then the lock stopped it", 1, s.calls.count { it == FacePhone.DOWNLOAD })
        Session.open(ByteArray(32) { 7 })
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun registeringAgainWithRsaAfterTheRegisterRefusesTheKey() {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge, challenge)
        s.on(FacePhone.REGISTER, no(417, "phone_key_unsupported"), registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true), key.madeRsa)
        assertNotNull(PhoneFaces.faces(app))
        // A full wipe (sign-out, another person) asks the chip anew; registering again keeps RSA.
        PhoneFaces.wipe(app)
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true, false), key.madeRsa)
    }

    @Test
    fun nothingIsRegisteredWhileTheAppIsLocked() {
        Session.lock()
        val s = Server()
        PhoneFaces.contactNow(app, s.line)
        assertEquals(emptyList<String>(), s.calls)
        assertTrue(key.madeRsa.isEmpty())
    }

    // ---------- the face files (FaceFiles.runNow) ----------

    private class Env(var free: Long = 10_000_000_000, var online: Boolean = true, var metered: Boolean = false) : FilesEnv {
        override fun free(dir: File) = free
        override fun online(context: Context) = online
        override fun metered(context: Context) = metered
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
    private val bodies = FaceAddon.ENGINE.associateWith { "file $it".toByteArray() }

    private fun manifest(extra: Map<String, ByteArray> = emptyMap()): Map<String, String?> {
        val rows = JSONArray()
        for ((n, b) in bodies + extra) rows.put(JSONObject().put("name", n).put("kind", "face").put("version", "1").put("size", b.size).put("sha256", sha(b)).put("required", true))
        return mapOf("face_part" to "true", "files" to rows.toString())
    }

    private fun files(fetch: (String, File, Long) -> Fetched, fields: Map<String, String?> = manifest()): FaceLine {
        val t = Transport { _, _, _ -> Reply.Answer(200, null, fields) }
        return FaceLine(t, t, { _, args, part, size, _ -> fetch(args["name"]!!, part, size) })
    }

    private val whole = { name: String, part: File, _: Long -> part.writeBytes(bodies.getValue(name)); Fetched.Whole }

    @Test
    fun filesAreFetchedCheckedAndKept() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files(whole), mobileData = false, Env())
        assertEquals(FilesNow.Kind.READY, now.kind)
        assertTrue(FaceFiles.ready(app))
        assertEquals(bodies.getValue("strangers.bin").size, FaceFiles.raw(app, "strangers.bin").size)
        assertTrue("kept apart from the record", File(FaceFiles.dir(app), "files/strangers.bin").exists())
    }

    @Test
    fun aFileWithAnotherSumIsDeletedNotKept() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files({ _, part, size -> part.writeBytes(ByteArray(size.toInt())); Fetched.Whole }), false, Env())
        assertEquals(FaceAddon.DAMAGED, now.words)
        assertFalse(FaceFiles.ready(app))
    }

    @Test
    fun tooLittleSpaceOrMobileDataStopsBeforeAnything() {
        FaceFiles.pins = emptyMap()
        var asked = 0
        val counting = { name: String, part: File, size: Long -> asked++; whole(name, part, size) }
        assertTrue(FaceFiles.runNow(app, files(counting), false, Env(free = 1)).words.startsWith("The face files need"))
        assertEquals(FilesNow.Kind.ASK_DATA, FaceFiles.runNow(app, files(counting), false, Env(metered = true)).kind)
        assertEquals(0, asked)
        assertEquals("the person chose mobile data", FilesNow.Kind.READY, FaceFiles.runNow(app, files(counting), true, Env(metered = true)).kind)
    }

    @Test
    fun aRangeRefusedIsAskedOnceMoreFromTheStartThenStops() {
        FaceFiles.pins = emptyMap()
        var refusals = 1
        val once = { name: String, part: File, size: Long -> if (refusals-- > 0) Fetched.RangeRefused else whole(name, part, size) }
        assertEquals(FilesNow.Kind.READY, FaceFiles.runNow(app, files(once), false, Env()).kind)
        FaceFiles.deleteAll(app)
        assertEquals(FaceAddon.DAMAGED, FaceFiles.runNow(app, files({ _, _, _ -> Fetched.RangeRefused }), false, Env()).words)
    }

    @Test
    fun aMoveToMobileDataAfterTheFirstFileStopsAndAsks() {
        FaceFiles.pins = emptyMap()
        val env = Env()
        var asked = 0
        val switching = { name: String, part: File, size: Long -> asked++; env.metered = true; whole(name, part, size) }
        val now = FaceFiles.runNow(app, files(switching), false, env)
        assertEquals(FilesNow.Kind.ASK_DATA, now.kind)
        assertEquals(1, asked)
        assertTrue(now.done > 0)
    }

    @Test
    fun aWholeThatIsShortIsDamaged() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files({ _, part, _ -> part.writeBytes("x".toByteArray()); Fetched.Whole }), false, Env())
        assertEquals(FaceAddon.DAMAGED, now.words)
    }

    @Test
    fun aPartOfAnOlderFileIsNeverContinued() {
        FaceFiles.pins = emptyMap()
        val parts = File(FaceFiles.dir(app), "parts").apply { mkdirs() }
        val old = File(parts, "${"0".repeat(64)}.part").apply { writeText("older file") }
        val started = mutableListOf<Long>()
        FaceFiles.runNow(app, files({ name, part, size -> started += part.length(); whole(name, part, size) }), false, Env())
        assertFalse(old.exists())
        assertTrue("every file asked from its own start", started.all { it == 0L })
    }

    @Test
    fun aFileNoLongerListedIsDeleted() {
        FaceFiles.pins = emptyMap()
        val old = mapOf("old.bin" to "old".toByteArray())
        FaceFiles.runNow(app, files({ name, part, _ -> part.writeBytes((bodies + old).getValue(name)); Fetched.Whole }, manifest(old)), false, Env())
        assertTrue(FaceFiles.kept(app).containsKey("old.bin"))
        assertEquals(FilesNow.Kind.READY, FaceFiles.runNow(app, files(whole), false, Env()).kind)
        assertFalse(FaceFiles.kept(app).containsKey("old.bin"))
        assertFalse(File(FaceFiles.dir(app), "files/old.bin").exists())
    }
}
