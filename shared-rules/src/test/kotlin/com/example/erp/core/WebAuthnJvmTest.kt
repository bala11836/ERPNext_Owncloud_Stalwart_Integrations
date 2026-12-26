package com.example.erp.core

import java.io.File
import java.math.BigInteger
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rows of [WebAuthnTest] that make keys, sign or read files by Java, so they run on the JVM only. */
class WebAuthnJvmTest {
    /** The shared case list, also run against the build's check of erpSignInHost by tests/test_mobile_native.py. */
    @Test
    fun pk1TheSharedHostCasesAgreeWithTheRule(): Unit = with(WebAuthnTest()) {
        val cases = File("src/test/resources/sign-in-hosts.txt").readLines(Charsets.UTF_8).filter { it.isNotBlank() && !it.startsWith("#") }
        assertTrue(cases.size > 20)
        for (case in cases) {
            val (verdict, host) = case.split(' ', limit = 2)
            assertEquals(case, verdict == "ok", WebAuthn.rpIdOk(host))
            assertEquals(case, verdict == "ok", KeyScope.of(host) != null)
        }
    }

    @Test
    fun pk9ThePublicKeyIsCanonicalCoseEc2P256(): Unit = with(WebAuthnTest()) {
        val key = p256().public as ECPublicKey
        val cose = WebAuthn.coseKey(key)
        assertEquals("a5010203262001215820", hexOf(cose.copyOfRange(0, 10)))
        assertEquals("225820", hexOf(cose.copyOfRange(42, 45)))
        assertEquals(77, cose.size)
        @Suppress("UNCHECKED_CAST")
        val map = CborReader(cose).readAll() as Map<Any, Any>
        assertEquals(listOf<Any>(1L, 3L, -1L, -2L, -3L), map.keys.toList())
        assertEquals(2L, map[1L])
        assertEquals(-7L, map[3L])
        assertEquals(1L, map[-1L])
        assertEquals(key, keyOf(cose))
        // A coordinate with leading zero bytes still takes 32 bytes.
        val small = generateSequence { p256().public as ECPublicKey }.take(5000).first { it.w.affineX.bitLength() <= 248 }
        assertEquals(small, keyOf(WebAuthn.coseKey(small)))
        val p384 = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp384r1")) }.generateKeyPair().public as ECPublicKey
        assertRefused { WebAuthn.coseKey(p384) }
    }

    @Test
    fun pk11TheSignaturesVerifyWithJavasOwnCheck(): Unit = with(WebAuthnTest()) {
        val pair = p256()
        val request = create()!!
        // When made: the attestation's signature, with the key read back from the attestation object itself.
        val hash = request.clientData.hash
        val id = ByteArray(16) { 3 }
        val data = WebAuthn.registrationData(request.rpId, request.aaguid, id, pair.public as ECPublicKey)
        val made = Created(id, request.clientData.json, data, sign(pair, WebAuthn.signedBytes(data, hash)), listOf(byteArrayOf(1)))
        @Suppress("UNCHECKED_CAST")
        val obj = CborReader(made.attestationObject).readAll() as Map<Any, Any>
        @Suppress("UNCHECKED_CAST")
        val statement = obj["attStmt"] as Map<Any, Any>
        val authData = obj["authData"] as ByteArray
        val key = keyOf(authData.copyOfRange(55 + 16, authData.size))
        assertTrue(verify(key, authData + WebAuthn.sha256(made.clientDataJson!!), statement["sig"] as ByteArray))
        assertTrue("a changed client data fails", !verify(key, authData + WebAuthn.sha256(made.clientDataJson!! + 0), statement["sig"] as ByteArray))
        // At sign-in.
        val get = GetRequest.own(scope, rp, web, ByteArray(32) { 5 }, emptyList())!!
        val signed = WebAuthn.assertionData(get.rpId, 1)
        assertTrue(verify(key, signed + WebAuthn.sha256(get.clientData.json!!), sign(pair, WebAuthn.signedBytes(signed, get.clientData.hash))))
    }

    /** PK27: written nowhere else in the rules; tests/test_mobile_native.py reads the Android app's code for it too. */
    @Test
    fun pk27SirsAaguidIsWrittenNowhereElse() {
        val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }
        assertEquals(listOf("WebAuthn.kt"), sources.filter { "3afe8bda" in it.readText() }.map { it.name }.toList())
    }

    private fun sign(pair: KeyPair, bytes: ByteArray): ByteArray =
        Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(bytes) }.sign()

    private fun verify(key: ECPublicKey, bytes: ByteArray, signature: ByteArray): Boolean =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(key); update(bytes) }.verify(signature)

    /** The public key back from its COSE form, the way a server reads it. */
    private fun WebAuthnTest.keyOf(cose: ByteArray): ECPublicKey {
        @Suppress("UNCHECKED_CAST")
        val map = CborReader(cose).readAll() as Map<Any, Any>
        val x = map[-2L] as ByteArray
        val y = map[-3L] as ByteArray
        assertEquals(32, x.size)
        assertEquals(32, y.size)
        val params = (p256().public as ECPublicKey).params
        return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(ECPoint(BigInteger(1, x), BigInteger(1, y)), params)) as ECPublicKey
    }
}
