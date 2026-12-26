package com.example.erp.core

import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rows of [AttendanceTest] that make a key and sign with it by Java, so they run on the JVM only. */
class AttendanceJvmTest {
    /**
     * CI-2 (the owner, 6 Dec): the server decodes `signed` and verifies over the prefix and those JSON bytes, for every signed
     * document (the prefix names the kind). A signature over the ASCII of `signed` (the old rule) must never verify.
     */
    @Test
    fun o31_ci2_theKeySignsThePrefixAndTheDecodedJsonBytes_neverTheAsciiOfSigned(): Unit = with(AttendanceTest()) {
        val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        fun sign(bytes: ByteArray) = Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(bytes) }.sign()
        fun verifies(bytes: ByteArray, signature: ByteArray) =
            Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(bytes) }.verify(signature)
        val checkIn = Attendance.signed("a@example.com", Attendance.checkInFields("SITE-A", inside, photo, "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1")))!!
        // The boundary document's own JSON, with a letter outside ASCII so its UTF-8 bytes matter.
        val boundary = Base64.getUrlEncoder().withoutPadding().encodeToString("""{"site":"Café-1"}""".toByteArray(Charsets.UTF_8))
        for ((prefix, signed) in listOf(Attendance.CHECK_IN_PREFIX to checkIn, "unformat-boundary-v1\n" to boundary)) {
            val signature = sign(Attendance.signatureInput(signed, prefix)!!)
            assertTrue(prefix, verifies(prefix.toByteArray(Charsets.UTF_8) + Base64.getUrlDecoder().decode(signed), signature))
            assertFalse("$prefix: never the ASCII of `signed`", verifies((prefix + signed).toByteArray(Charsets.US_ASCII), signature))
        }
        // Only `signed` as written here: no padding, nothing outside base64url, no stray bits.
        for (bad in listOf("eyJhIjoxfQ==", "eyJhIjoxfQ+", "eyJhIjoxfR", "not base64!")) assertNull(bad, Attendance.signatureInput(bad))
        assertNotNull(Attendance.signatureInput("eyJhIjoxfQ"))
    }
}
