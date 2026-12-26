package com.example.erp.core

import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.SecureRandom
import java.security.spec.ECGenParameterSpec
import java.security.spec.MGF1ParameterSpec
import java.security.spec.X509EncodedKeySpec
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import javax.crypto.spec.SecretKeySpec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rows of [FacePhoneTest] that seal a page as the server does and open it, so they run on the JVM only. */
class FacePhoneJvmTest {
    /** The server's side (face_crypto.seal) for an EC phone key. */
    private fun FacePhoneTest.sealEc(plain: ByteArray, phonePublic: ByteArray, aad: ByteArray): Map<String, Any?> {
        val gen = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }
        val eph = gen.generateKeyPair()
        val agree = KeyAgreement.getInstance("ECDH").apply { init(eph.private); doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(phonePublic)), true) }
        val key = FacePhone.hkdf(agree.generateSecret(), ByteArray(0), "custom_hr face download v1".toByteArray(), 32)
        return mapOf("format" to FacePhone.FORMAT, "alg" to FacePhone.EC, "ephemeral_public_key" to b64.encodeToString(eph.public.encoded)) + gcm(key, plain, aad)
    }

    private fun FacePhoneTest.gcm(key: ByteArray, plain: ByteArray, aad: ByteArray): Map<String, Any?> {
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce)); updateAAD(aad) }
        return mapOf("nonce" to b64.encodeToString(nonce), "aad" to b64.encodeToString(aad), "ciphertext" to b64.encodeToString(c.doFinal(plain)))
    }

    private val ecPhone = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
    private val agree = { eph: ByteArray ->
        KeyAgreement.getInstance("ECDH").apply { init(ecPhone.private); doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(eph)), true) }.generateSecret()
    }
    private val noRsa = { _: ByteArray -> error("not an RSA phone") }

    /** A page's answer as the connection hands it on, with its opened content as JSON text keyed "CONTENT". */
    private fun FacePhoneTest.pageFields(c: Map<String, Any?>, after: String? = null, aad: ByteArray = FacePhone.aad(phone, (c["version"] as Number).toLong(), after)): Pair<Map<String, String?>, FacePhoneTest.Json> {
        val plain = "CONTENT".toByteArray()
        val env = sealEc(plain, ecPhone.public.encoded, aad)
        val fields = phoneFields + mapOf(
            "version" to c["version"].toString(), "full" to c["full"].toString(), "next" to c["next"] as String?,
            "model_id" to c["model_id"] as String, "workers" to (c["workers"] as List<*>).size.toString(),
            "deletions" to (c["deletions"] as List<*>).size.toString(), "envelope" to "ENV",
        )
        return fields to json(envelope = env).also { it.table["CONTENT"] = c }
    }

    /** One page through every check: read, opened, the content read and fitted. */
    private fun FacePhoneTest.through(c: Map<String, Any?>, after: String? = null, first: FacePage? = null, aad: ByteArray? = null): FacePage? {
        val (fields, j) = if (aad == null) pageFields(c, after) else pageFields(c, after, aad)
        val page = FacePhone.page(fields, j) ?: return null
        val opened = FacePhone.open(page.envelope!!, FacePhone.aad(phone, page.version, after), agree, noRsa) ?: return null
        @Suppress("UNCHECKED_CAST")
        val read = FacePhone.content(j(String(opened)) as Map<String, Any?>) ?: return null
        return read.takeIf { FacePhone.fits(it, page, after, first) }
    }

    @Test
    fun p11_aPageIsOpenedWithThePhonesKeyAndMustNameThisPhone(): Unit = with(FacePhoneTest()) {
        val page = through(content())!!
        assertEquals(9L, page.version)
        assertEquals("Worker E1", page.workers.single().name)
        assertEquals(512, page.workers.single().templates.single().size)
        assertNull("sealed for another phone", through(content(), aad = FacePhone.aad("FFP-0002", 9, null)))
        assertNull("sealed for another page", through(content(), aad = FacePhone.aad(phone, 9, "E5")))
        assertNull("sealed for another version", through(content(), aad = FacePhone.aad(phone, 8, null)))
    }

    @Test
    fun p11_anRsaPhoneUnwrapsTheContentKey(): Unit = with(FacePhoneTest()) {
        val rsa = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val oaep = OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT)
        val key = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val wrapped = Cipher.getInstance("RSA/ECB/OAEPPadding").apply { init(Cipher.ENCRYPT_MODE, rsa.public, oaep) }.doFinal(key)
        val aad = FacePhone.aad(phone, 9, null)
        val env = FacePhone.envelope(mapOf("format" to FacePhone.FORMAT, "alg" to FacePhone.RSA, "wrapped_key" to b64.encodeToString(wrapped)) + gcm(key, "hello".toByteArray(), aad))!!
        val unwrap = { w: ByteArray -> Cipher.getInstance("RSA/ECB/OAEPPadding").apply { init(Cipher.DECRYPT_MODE, rsa.private, oaep) }.doFinal(w) }
        assertArrayEquals("hello".toByteArray(), FacePhone.open(env, aad, { error("not EC") }, unwrap))
    }

    @Test
    fun p12_aDamagedEnvelopeOrContentDropsTheDownload(): Unit = with(FacePhoneTest()) {
        val aad = FacePhone.aad(phone, 9, null)
        val good = sealEc("x".toByteArray(), ecPhone.public.encoded, aad)
        assertNotNull(FacePhone.envelope(good))
        assertNull("another format", FacePhone.envelope(good + ("format" to "v2")))
        assertNull("another algorithm", FacePhone.envelope(good + ("alg" to "A128")))
        assertNull("a nonce of 8 bytes", FacePhone.envelope(good + ("nonce" to b64.encodeToString(ByteArray(8)))))
        assertNull("no key", FacePhone.envelope(good - "ephemeral_public_key"))
        val changed = (good["ciphertext"] as String).let { c -> (if (c[0] == 'A') "B" else "A") + c.drop(1) }
        assertNull("a changed byte", FacePhone.open(FacePhone.envelope(good + ("ciphertext" to changed))!!, aad, agree, noRsa))
        assertNull("the content missing a field", FacePhone.content(content() - "model_id"))
        assertNull("a worker twice", FacePhone.content(content(workers = listOf(worker("E1"), worker("E1")))))
        assertNull("a worker without a name field of text", FacePhone.content(content(workers = listOf(worker("E1") + ("employee_name" to 3)))))
        // b68: an employee ID or name longer than 140 is damaged (the phone keeps them; core HeldFaces).
        assertNull("a name too long", FacePhone.content(content(workers = listOf(worker("E1") + ("employee_name" to "n".repeat(141))))))
        assertNull("an ID too long", FacePhone.content(content(workers = listOf(worker("E".repeat(141)) + ("employee_name" to null)))))
        assertNotNull("140 is fine", FacePhone.content(content(workers = listOf(worker("E1") + ("employee_name" to "n".repeat(140))))))
        // The content fits its answer and the pages before it, or the download is dropped.
        val (fields, j) = pageFields(content())
        val page = FacePhone.page(fields, j)!!
        val read = FacePhone.content(content())!!
        assertTrue(FacePhone.fits(read, page, null, null))
        assertFalse("another version", FacePhone.fits(FacePhone.content(content(version = 8))!!, page, null, null))
        assertFalse("another next", FacePhone.fits(FacePhone.content(content(next = "E9"))!!, page, null, null))
        assertFalse("another worker count", FacePhone.fits(FacePhone.content(content(workers = emptyList()))!!, page, null, null))
        assertFalse("the first page without its standing", FacePhone.fits(FacePhone.content(content(standing = null))!!, page, null, null))
        val second = FacePhone.content(content(after = "E1", standing = null))!!
        val (f2, j2) = pageFields(content(after = "E1", standing = null), after = "E1")
        assertTrue(FacePhone.fits(second, FacePhone.page(f2, j2)!!, "E1", read))
        assertFalse("a later page of another model", FacePhone.fits(FacePhone.content(content(after = "E1", standing = null, model = "aura-2"))!!, FacePhone.page(f2, j2)!!.copy(modelId = "aura-2"), "E1", read))
        assertFalse("a later page with standing", FacePhone.fits(FacePhone.content(content(after = "E1"))!!, FacePhone.page(f2, j2)!!, "E1", read))
        // The answer itself.
        assertNull("no envelope field at all", FacePhone.page(fields - "envelope", j))
        assertNull("no next field at all", FacePhone.page(fields - "next", j))
        assertNull("full not a yes or no", FacePhone.page(fields + ("full" to "1"), j))
        assertNull("a version that is not a number", FacePhone.page(fields + ("version" to "9.0"), j))
    }

    @Test
    fun p13_noEnvelopeChangesNothingButTheState(): Unit = with(FacePhoneTest()) {
        // The server's exact answer for a phone that may hold nothing: the state, the limits and `envelope: null`.
        val short = phoneFields + ("envelope" to null)
        val j = json(s = state + ("wipe" to true) + ("face_part" to false))
        assertTrue("the state is read first, and says wipe", FacePhone.answer(short, j)!!.state.mustWipe)
        assertNull("never a page", FacePhone.page(short, j))
        val (fields, jj) = pageFields(content())
        assertNull(FacePhone.page(fields + ("envelope" to null), jj)!!.envelope)
        assertTrue(FacePhone.movesOn(null, "E1"))
        assertTrue(FacePhone.movesOn("E1", "E2"))
        assertFalse("a next that does not move on", FacePhone.movesOn("E2", "E2"))
        assertFalse("case is not order until the owner answers", FacePhone.movesOn("emp-2", "EMP-2"))
        assertTrue(FacePhone.movesOn("emp-2", "EMP-3"))
    }
}
