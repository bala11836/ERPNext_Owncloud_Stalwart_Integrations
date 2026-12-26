package com.example.erp.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Base64
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * One test per row of the path table in FacePhone.kt (P rows). Top-level fields come as text, as the connection hands
 * them on; nested objects as plain values, as the app's JSON reader gives them. The envelope is sealed here exactly as
 * the server's `face_crypto.seal` does (EC: an ephemeral P-256 key, ECDH, HKDF-SHA256; RSA: OAEP with SHA-256 and
 * MGF1-SHA-1), and opened with a software key in place of the phone's secure chip.
 */
class FacePhoneTest {
    internal val b64 = Base64.getEncoder()
    private fun hex(s: String) = ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }

    /** Exactly as the owner's `face_phone.answer_state` sends it at ead47fb (face_offline.phone_state, handshake.clock and
     *  data_epoch, app_settings.settings_version): the types of every field as the JSON reader gives them. */
    internal val state = mapOf<String, Any?>(
        "face_part" to true, "wipe" to false, "stop_marking_after_days" to 2, "wipe_after_days" to 7,
        "server_now" to "2026-12-02 10:00:00.123456", "last_contact" to null, "server_now_utc" to "2026-12-02T04:30:00+00:00",
        "time_zone" to "Asia/Kolkata", "data_epoch" to 0, "settings_version" to 4,
    )
    private val limits = mapOf<String, Any?>(
        "match_line" to 0.45, "match_margin" to 0.05, "resembles_floor" to 0.3, "live_ok" to 0.8, "live_floor" to 0.3,
        "reregistration_attempts" to 3, "reregistration_days" to 7, "reregistration_min_hours" to 1, "attempt_window_minutes" to 10,
        "picks_before_block" to 5, "failed_checks_mark_by_hand" to 5, "hand_marks_before_reregistration" to 3,
        "days_without_sync_stop" to 2, "days_without_contact_wipe" to 7, "capture_per_hour" to 120, "identify_per_hour" to 120,
    )

    /** The app's JSON reader, here a table from the placeholder texts to plain values. */
    internal class Json(vararg pairs: Pair<String, Any?>) : (String) -> Any? {
        val table = mutableMapOf(*pairs)
        override fun invoke(text: String): Any? = table[text]
    }

    internal fun json(s: Map<String, Any?> = state, l: Map<String, Any?> = limits, envelope: Map<String, Any?>? = null) =
        Json("STATE" to s, "LIMITS" to l, "ENV" to envelope)

    internal val phoneFields = mapOf("phone_state" to "STATE", "limits" to "LIMITS")

    @Test
    fun p1_theStateAndTheServersLimitsAreRead() {
        val a = FacePhone.answer(phoneFields, json())!!
        assertTrue(a.state.facePart)
        assertFalse(a.state.mustWipe)
        assertEquals("4", a.state.settingsVersion)
        assertEquals("the restore marker is a whole number on the server", "0", a.state.dataEpoch)
        assertEquals("1796200000", FacePhone.state(state + ("data_epoch" to 1796200000L))!!.dataEpoch)
        assertEquals("a last contact as the server writes it", "2026-12-02 09:58:01.5", FacePhone.state(state + ("last_contact" to "2026-12-02 09:58:01.5"))!!.lastContact)
        assertEquals("no time zone set", null, FacePhone.state(state + ("time_zone" to null))!!.timeZone)
        assertEquals(0.45, a.limits.matchLine, 0.0)
        assertEquals(5, a.limits.failedChecksMarkByHand)
        assertEquals("a whole number written as a double", 7, FacePhone.limits(limits + ("reregistration_days" to 7.0))!!.reregistrationDays)
    }

    @Test
    fun p2_aDamagedStateOrLimitsIsUnreadable() {
        for (key in state.keys.filter { it in setOf("face_part", "wipe", "stop_marking_after_days", "wipe_after_days") }) {
            assertNull(key, FacePhone.answer(phoneFields, json(s = state - key)))
            assertNull(key, FacePhone.answer(phoneFields, json(s = state + (key to "x"))))
        }
        assertNull(FacePhone.answer(phoneFields, json(s = state + ("server_now" to 5))))
        assertNull("a restore marker that is not a whole number", FacePhone.answer(phoneFields, json(s = state + ("data_epoch" to 1.5))))
        assertNull(FacePhone.answer(phoneFields, json(s = state + ("settings_version" to true))))
        for (key in limits.keys) {
            assertNull(key, FacePhone.answer(phoneFields, json(l = limits - key)))
            assertNull(key, FacePhone.answer(phoneFields, json(l = limits + (key to "1"))))
        }
        assertNull("a match line above 1", FacePhone.limits(limits + ("match_line" to 1.5)))
        assertNull("not a whole number", FacePhone.limits(limits + ("picks_before_block" to 2.5)))
        assertNull("zero days", FacePhone.limits(limits + ("days_without_contact_wipe" to 0)))
        assertNull("no limits at all", FacePhone.answer(mapOf("phone_state" to "STATE"), json()))
    }

    @Test
    fun p2a_aWipeIsReadEvenWhenTheRestIsDamaged() {
        assertTrue(FacePhone.saysWipe(phoneFields, json(s = mapOf("wipe" to true))))
        assertTrue(FacePhone.saysWipe(phoneFields, json(s = mapOf("face_part" to false, "wipe_after_days" to "x"))))
        assertFalse(FacePhone.saysWipe(phoneFields, json()))
        assertFalse("no state at all", FacePhone.saysWipe(emptyMap(), json()))
    }

    @Test
    fun p3_wipeOrNoFacePartWipes() {
        assertTrue(FacePhone.answer(phoneFields, json(s = state + ("wipe" to true)))!!.state.mustWipe)
        assertTrue(FacePhone.answer(phoneFields, json(s = state + ("face_part" to false)))!!.state.mustWipe)
    }

    private val day = 86_400_000L
    private val min = 60_000L

    @Test
    fun p4_noAnswerForTheDaysLocksWithoutAConnection() {
        // Too old: the app hides and locks the faces (PhoneFacesTest), it never deletes them for the days alone.
        assertFalse(FacePhone.contactTooOld(7 * day - 1, 7))
        assertTrue(FacePhone.contactTooOld(7 * day, 7))
        // Within one start the running time decides; the network's time is not even asked.
        val same = FacePhone.sinceAnswer(1_000, 5, 8 * day + 1_000, 5, 0, 5, 1_000, 10 * day) { error("not asked") }
        assertEquals(8 * day, same.ms)
        assertFalse(same.locked)
        // After a restart: the network's time against the server's time of the answer.
        val net = FacePhone.sinceAnswer(9 * day, 5, min, 6, 0, 5, 9 * day, 10 * day) { 18 * day }
        assertEquals(8 * day, net.ms)
        assertFalse(net.locked)
        // The time proven is never less: a network time before the answer's (a server clock ahead) takes nothing away.
        assertEquals(2 * day + min, FacePhone.sinceAnswer(9 * day, 5, min, 6, 2 * day, 5, 9 * day, 10 * day) { 9 * day }.ms)
    }

    @Test
    fun p5_afterARestartWithoutATrustedNowOnlyTheTimeProvenCountsAndItIsLocked() {
        // Restarted, no network time: locked, and only the running time of this start is proven.
        val none = FacePhone.sinceAnswer(5 * day, 5, 3 * day, 6, 0, 5, 5 * day, 10 * day) { null }
        assertTrue(none.locked)
        assertEquals(3 * day, none.ms)
        // No server time of the answer: the network's time has nothing to be measured against, and is not asked.
        assertTrue(FacePhone.sinceAnswer(5 * day, 5, min, 6, 0, 5, 5 * day, null) { error("not asked") }.locked)
        // Seen earlier in this start (10 minutes in): only the running time since then is added.
        assertEquals(2 * day + 2 * min, FacePhone.sinceAnswer(5 * day, 5, 12 * min, 6, 2 * day, 6, 10 * min, null) { null }.ms)
        // Seen in an earlier start: the whole running time of this one.
        assertEquals(2 * day + 3 * min, FacePhone.sinceAnswer(5 * day, 5, 3 * min, 6, 2 * day, 5, 0, null) { null }.ms)
        // The start count unknown: every check is "after a restart": locked without a trusted now, never deleted for it.
        val unknown = FacePhone.sinceAnswer(1_000, -1, 1_000 + min, -1, 0, -1, 1_000, null) { null }
        assertTrue(unknown.locked)
        assertEquals(min, unknown.ms)
        assertFalse(FacePhone.sinceAnswer(1_000, -1, 1_000 + min, -1, 0, -1, 1_000, 10 * day) { 10 * day + min }.locked)
    }

    @Test
    fun p5_aStartCountSetBackAfterARestartIsNotBelievedAgainstTheTimeLastSeen() {
        // SF-1: answered in start 5; a check saw start 6; then the count reads 5 again (set back over adb): locked.
        val faked = FacePhone.sinceAnswer(1_000, 5, 3 * day, 5, 2 * day, 6, day, null) { null }
        assertTrue(faked.locked)
        assertFalse(faked.oneStart)
        assertEquals("the time seen plus this start's whole running time", 5 * day, faked.ms)
        // The count equal and the running time before the one last seen: another start, locked.
        assertTrue(FacePhone.sinceAnswer(1_000, 5, 2 * min, 5, 2 * day, 5, 10 * min, null) { null }.locked)
        // The count equal and the last check in it too: one start, but all the running time already seen still counts.
        val counted = FacePhone.sinceAnswer(1_000, 5, 2 * day, 5, 5 * day, 5, 2 * day - min, null) { error("not asked") }
        assertFalse(counted.locked)
        assertTrue(counted.oneStart)
        assertEquals(5 * day + min, counted.ms)
        // An honest phone within one start: the same as before, checked or not.
        assertEquals(4 * day, FacePhone.sinceAnswer(1_000, 5, 4 * day + 1_000, 5, 3 * day, 5, 3 * day + 1_000, null) { error("not asked") }.ms)
        assertEquals(4 * day, FacePhone.sinceAnswer(1_000, 5, 4 * day + 1_000, 5, 0, 5, 1_000, null) { error("not asked") }.ms)
    }

    @Test
    fun theServersTimeOfTheAnswerIsRead() {
        assertEquals(1_796_185_800_000, FacePhone.utcMs("2026-12-02T04:30:00+00:00"))
        assertEquals(1_796_185_800_123, FacePhone.utcMs("2026-12-02T10:00:00.123456+05:30"))
        assertNull(FacePhone.utcMs("2026-12-02 04:30:00"))
        assertNull(FacePhone.utcMs(null))
        assertNull("a year too far for milliseconds (ArithmeticException), never a crash", FacePhone.utcMs("+999999999-12-31T23:59:59Z"))
        // N3: the same plausible window as the sign-in's server time (2020 to 2200): outside it is no time at all.
        assertNull(FacePhone.utcMs("1970-01-01T00:00:00+00:00"))
        assertNull(FacePhone.utcMs("2019-12-31T23:59:59+00:00"))
        assertNull(FacePhone.utcMs("2200-01-01T00:00:01+00:00"))
        assertEquals(SignIn.serverTimeMs("2026-12-02T04:30:00+00:00"), FacePhone.utcMs("2026-12-02T04:30:00+00:00"))
    }

    @Test
    fun p6_aChallengeIs32BytesOfBase64() {
        val good = b64.encodeToString(ByteArray(32) { it.toByte() })
        assertEquals(32, FacePhone.challenge(mapOf("challenge" to good, "expires_in_s" to "600"))!!.size)
        assertNull(FacePhone.challenge(mapOf("challenge" to b64.encodeToString(ByteArray(31)), "expires_in_s" to "600")))
        assertNull(FacePhone.challenge(mapOf("challenge" to "not base64!", "expires_in_s" to "600")))
        assertNull(FacePhone.challenge(mapOf("challenge" to good.trimEnd('='), "expires_in_s" to "600")))
        assertNull(FacePhone.challenge(mapOf("challenge" to good)))
        assertNull(FacePhone.challenge(mapOf("challenge" to good, "expires_in_s" to "0")))
    }

    @Test
    fun p7_registeringKeepsThePhonesRecord() {
        val args = FacePhone.registerArgs("device-0123456789ab", listOf(byteArrayOf(1, 2), byteArrayOf(3)), "req-0123456789abcdef")!!
        assertEquals("[\"AQI=\",\"Aw==\"]", args["chain"])
        assertEquals("req-0123456789abcdef", args["request_id"])
        assertNull("no chain", FacePhone.registerArgs("device-0123456789ab", emptyList(), "req-0123456789abcdef"))
        assertNull("more than 10", FacePhone.registerArgs("device-0123456789ab", List(11) { byteArrayOf(1) }, "req-0123456789abcdef"))
        assertNull("a bad device ID", FacePhone.registerArgs("short", listOf(byteArrayOf(1)), "req-0123456789abcdef"))
        val (phone, answer) = FacePhone.registered(phoneFields + ("phone" to "FFP-0001"), json())!!
        assertEquals("FFP-0001", phone)
        assertTrue(answer.state.facePart)
        assertNull(FacePhone.registered(phoneFields, json()))
    }

    @Test
    fun p8_aRevokedPhoneWipes() {
        assertTrue(FacePhone.wipeCode("phone_revoked"))
        assertTrue(FacePhone.wipeCode("face_part_not_granted"))
        assertFalse(FacePhone.wipeCode("phone_not_attested"))
        assertEquals(FacePhone.REVOKED, FacePhone.refusal("phone_revoked"))
    }

    @Test
    fun p9_p10_everyRefusalHasItsSentence() {
        val codes = listOf("phone_not_attested", "phone_key_unsupported", "phone_not_registered", "challenge_expired", "attestation_not_configured", "attestation_list_stale", "face_part_not_granted", "not_allowed", "limit_reached", "request_id_mismatch", "in_progress")
        val sentences = codes.map { FacePhone.refusal(it) }
        assertEquals("each its own", codes.size, sentences.toSet().size)
        assertFalse(sentences.any { s -> codes.any { it in s } })
        assertTrue(FacePhone.refusal("phone_not_attested").contains("hardware check"))
    }

    // ---------- the download ----------

    internal val phone = "FFP-0001"
    private fun template(seed: Int): String {
        val b = ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN)
        repeat(512) { b.putFloat((seed * 1000 + it) / 1e6f) }
        return b64.encodeToString(b.array())
    }

    internal fun worker(e: String, seed: Int = 1) = mapOf("employee" to e, "employee_name" to "Worker $e", "registration" to listOf(template(seed)), "adaptive" to emptyList<String>())

    internal val standing = mapOf<String, Any?>(
        "employee" to "E1", "attempts" to 1, "attempts_needed" to 3, "reregistration_open" to false, "next_counts_at" to null,
        "next_counts_in_minutes" to null, "reregistration_earliest_at" to null, "first_attempt_at" to "2026-12-01 09:00:00",
        "picks" to 0, "picks_limit" to 5, "pick_blocked" to false, "failed_checks_recent" to 2, "failed_checks_limit" to 5,
        "mark_by_hand" to false, "hand_marks" to 0, "hand_marks_limit" to 3, "reregistration_by_hand_marks" to false,
        "reregistration_requested" to false,
    )

    internal fun content(version: Long = 9, full: Boolean = true, workers: List<Map<String, Any?>> = listOf(worker("E1")), deletions: List<String> = emptyList(), standing: List<Any?>? = listOf(this.standing), after: String? = null, next: String? = null, model: String = "aura-1") =
        // The JSON reader gives small whole numbers as Int, as the server's JSON (face_phone.download) holds them.
        mapOf("version" to version.toInt(), "since" to null, "full" to full, "model_id" to model, "deletions" to deletions, "workers" to workers, "standing" to standing, "after" to after, "next" to next)

    @Test
    fun p14_aTemplateIs2048BytesOfFiniteNumbers() {
        assertEquals(512, FacePhone.template(template(1))!!.size)
        assertNull(FacePhone.template(b64.encodeToString(ByteArray(2044))))
        val nan = ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN).apply { putFloat(0, Float.NaN) }.array()
        assertNull(FacePhone.template(b64.encodeToString(nan)))
        assertNull(FacePhone.content(content(workers = listOf(worker("E1") + ("adaptive" to listOf("AAAA"))))))
    }

    private fun page(c: Map<String, Any?>) = FacePhone.content(c)!!

    @Test
    fun p15_aFullDownloadHoldsExactlyItsWorkers_ownSitesOnly() {
        val held = FaceSet(5, "aura-1", mapOf("E1" to page(content()).workers.single(), "E7" to page(content(workers = listOf(worker("E7")))).workers.single()), emptyMap())
        // The person's sites changed: the server sends everything of the new sites only, and E7 (another site) goes.
        val set = FacePhone.apply(held, listOf(page(content(workers = listOf(worker("E1"), worker("E2")))), page(content(workers = listOf(worker("E3")), after = "E2", standing = null))))!!
        assertEquals(listOf("E1", "E2", "E3"), set.workers.keys.toList())
        assertEquals(9L, set.version)
        // Standing is kept only for workers this phone holds.
        val withOther = FacePhone.apply(null, listOf(page(content(standing = listOf(standing, standing + ("employee" to "E99"))))))!!
        assertEquals(setOf("E1"), withOther.standing.keys)
    }

    @Test
    fun p16_anUpdateDeletesFirstThenReplaces() {
        val old = page(content(workers = listOf(worker("E1", seed = 1), worker("E2")))).workers.associateBy { it.employee }
        val held = FaceSet(5, "aura-1", old, emptyMap())
        val set = FacePhone.apply(held, listOf(page(content(full = false, deletions = listOf("E2"), workers = listOf(worker("E1", seed = 2), worker("E4"))))))!!
        assertEquals(setOf("E1", "E4"), set.workers.keys)
        assertEquals((2000 + 0) / 1e6f, set.workers.getValue("E1").templates.single()[0], 0f)
    }

    @Test
    fun p17_anUpdateOfAnotherModelIsDropped() {
        val held = FaceSet(5, "aura-1", emptyMap(), emptyMap())
        assertNull(FacePhone.apply(held, listOf(page(content(full = false, model = "aura-2")))))
        assertNotNull("a full one of the new model is taken", FacePhone.apply(held, listOf(page(content(full = true, model = "aura-2")))))
    }

    @Test
    fun p18_standingIsReadStrictly() {
        val s = FacePhone.standing(standing)!!
        assertEquals(2, s.failedChecksRecent)
        assertNull(FacePhone.standing(standing - "pick_blocked"))
        assertNull(FacePhone.standing(standing + ("attempts" to "1")))
        // face_standing's own answer comes as text, top level.
        val text = standing.mapValues { (_, v) -> v?.toString() }
        assertEquals(s, FacePhone.standingAnswer(text))
        assertEquals("a numeric employee ID stays an ID", "1001", FacePhone.standingAnswer(text + ("employee" to "1001"))!!.employee)
        assertNull(FacePhone.standingAnswer(text + ("picks" to "x")))
        assertNull(FacePhone.standingAnswer(text + ("mark_by_hand" to "yes")))
    }

    @Test
    fun hkdfIsRfc5869() {
        val ikm = ByteArray(22) { 0x0b }
        assertArrayEquals(
            hex("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"),
            FacePhone.hkdf(ikm, ByteArray(13) { it.toByte() }, ByteArray(10) { (0xf0 + it).toByte() }, 42),
        )
        assertArrayEquals(hex("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8"), FacePhone.hkdf(ikm, ByteArray(0), ByteArray(0), 42))
    }
}
