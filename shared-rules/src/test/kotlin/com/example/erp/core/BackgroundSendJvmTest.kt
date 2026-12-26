package com.example.erp.core

import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.time.LocalDateTime
import java.util.Base64
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The row of [BackgroundSendTest] that makes a key and signs with it by Java, so it runs on the JVM only. */
class BackgroundSendJvmTest {
    /**
     * b97: an offline check-out kept as the screen keeps it (its fields, the late document, the key's signature over the
     * prefix and that document's bytes, both late fields inside `payload`) is sent by the job, and what leaves verifies
     * as the owner's `_late_check` verifies it.
     */
    @Test
    fun b97_theJobSendsALateSignedCheckOut(): Unit = with(BackgroundSendTest()) {
        val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val fields = Attendance.offlineCheckOutFields("FAE-1", PlaceRead.Fix(17.0, 78.0, 8.0, LocalDateTime.of(2026, 12, 6, 17, 55)), "req-0000000000000002", -3, LocalDateTime.of(2026, 12, 6, 18, 0))
        val document = BackgroundSend.lateSigned(LateSave.SELF_CHECK_OUT, fields, me)!!
        val signature = Signature.getInstance("SHA256withECDSA").run {
            initSign(pair.private)
            update(Attendance.signatureInput(document, LateSave.SELF_CHECK_OUT.prefix)!!)
            sign()
        }
        val item = checkOut().copy(args = Attendance.payload(fields + BackgroundSend.lateFields(document, signature)))
        assertTrue(BackgroundSend.may(item, me))
        val server = BackgroundSendTest.Server(Attendance.CHECK_OUT to ok("name" to "FAE-1"))
        val r = run(listOf(item), server)
        assertEquals(Outcome.SAVED, r.answers.single().outcome)
        val payload = server.calls.single { it.first == Attendance.CHECK_OUT }.second.getValue("payload")!!
        fun field(name: String) = Regex("\"$name\":\"([A-Za-z0-9_-]+)\"").find(payload)!!.groupValues[1]
        assertEquals(document, field(BackgroundSend.LATE_SIGNED))
        val raw = Base64.getUrlDecoder().decode(field(BackgroundSend.LATE_SIGNED))
        val verifier = Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update("unformat-late-self-check-out-v1\n".toByteArray() + raw) }
        assertTrue("prefix, newline, the exact bytes of late_signed", verifier.verify(Base64.getUrlDecoder().decode(field(BackgroundSend.LATE_SIGNATURE))))
        val json = String(raw, Charsets.UTF_8)
        for (needed in listOf("\"request_id\":\"req-0000000000000002\"", "\"offline\":true", "\"device_captured_at\":\"", "\"user\":\"$me\"", "\"photo_sha256\":null")) assertTrue(needed, needed in json)
    }
}
