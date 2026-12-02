package com.example.erp.app

import android.content.Context
import android.security.keystore.KeyPermanentlyInvalidatedException
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.WebAuthn
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.ProviderException
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * One test per app row of the path table in `AppKey.kt` (PK15-PK24), against a software chip: the computer has no
 * key store. Only a real phone shows the attestation chain, StrongBox, the fingerprint question and the chip
 * destroying a key when a fingerprint is added.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppKeyTest {
    private val app = RuntimeEnvironment.getApplication()
    private val chip = SoftChip()
    private val key = AppKey(app, chip)
    private val rp = "example.com"
    private val web = "https://$rp"
    private val aaguid = "00112233-4455-6677-8899-aabbccddeeff"
    private var asked = 0

    /** A match: the stand-in for one real fingerprint. */
    private val touch: AskFingerprint = { _, signature, done, onMatch ->
        asked++
        done(onMatch(signature))
    }
    private val cancel: AskFingerprint = { _, _, done, _ ->
        asked++
        done(LockResult.Cancelled)
    }

    @Before
    fun clean() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
    }

    private fun create(user: ByteArray = byteArrayOf(1)) = CreateRequest.own(rp, web, ByteArray(32) { 1 }, user, aaguid)!!
    private fun get(vararg allow: ByteArray) = GetRequest.own(rp, web, ByteArray(32) { 2 }, allow.toList())!!

    private fun make(user: ByteArray = byteArrayOf(1), ask: AskFingerprint = touch): KeyOutcome<Created> {
        var result: KeyOutcome<Created>? = null
        key.makeCredential(create(user), ask) { result = it }
        return result!!
    }

    private fun signIn(request: GetRequest, ask: AskFingerprint = touch): KeyOutcome<com.example.erp.core.Asserted> {
        var result: KeyOutcome<com.example.erp.core.Asserted>? = null
        key.getAssertion(request, ask) { result = it }
        return result!!
    }

    private fun records() = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all

    private fun verify(pair: KeyPair, bytes: ByteArray, signature: ByteArray) =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(bytes) }.verify(signature)

    @Test
    fun pk15AKeyIsMadeWithTheClientDataHashInItsAttestation() {
        val made = (make() as KeyOutcome.Done).value
        val alias = AppKey.PREFIX + WebAuthn.b64url(made.credentialId)
        assertEquals(16, made.credentialId.size)
        assertEquals(setOf(alias), chip.keys.keys)
        assertArrayEquals("the attestation challenge is the client data's hash", create().clientData.hash, chip.challenges[alias])
        assertEquals(WebAuthn.FLAGS_MADE, made.authenticatorData[32])
        assertArrayEquals(WebAuthn.registrationData(rp, create().aaguid, made.credentialId, chip.keys[alias]!!.public as ECPublicKey), made.authenticatorData)
        assertTrue(verify(chip.keys[alias]!!, made.authenticatorData + WebAuthn.sha256(made.clientDataJson!!), made.signature))
        assertEquals(listOf("leaf", "root"), made.chain.map { String(it) })
        assertEquals(mapOf(WebAuthn.b64url(made.credentialId) to "$rp AQ"), records())
    }

    @Test
    fun pk16ACancelledFingerprintLeavesNothingBehind() {
        assertEquals(KeyOutcome.Cancelled, make(ask = cancel))
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
        val missed: AskFingerprint = { _, _, done, _ -> done(LockResult.Trouble("missed")) }
        assertEquals("missed", (make(ask = missed) as KeyOutcome.Trouble).sentence)
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
    }

    @Test
    fun pk17MakingAgainReplacesTheOldKeyOnlyOnceTheNewOneIsMade() {
        val first = (make() as KeyOutcome.Done).value
        assertEquals(KeyOutcome.Cancelled, make(ask = cancel))
        assertEquals("a cancelled new key never costs the old one", 1, chip.keys.size)
        assertTrue(signIn(get()) is KeyOutcome.Done)
        val second = (make() as KeyOutcome.Done).value
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(second.credentialId)), chip.keys.keys)
        assertEquals(KeyOutcome.Gone, signIn(get(first.credentialId)))
    }

    @Test
    fun pk18EachAccountHasItsOwnKey() {
        val a = (make(byteArrayOf(1)) as KeyOutcome.Done).value
        val b = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        assertEquals(2, chip.keys.size)
        val signed = (signIn(get(b.credentialId)) as KeyOutcome.Done).value
        assertArrayEquals(b.credentialId, signed.credentialId)
        assertArrayEquals(byteArrayOf(2), signed.userHandle)
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(b.credentialId)]!!
        assertTrue("signed with b's key", verify(pair, signed.authenticatorData + get().clientData.hash, signed.signature))
        assertArrayEquals(WebAuthn.assertionData(rp), signed.authenticatorData)
        assertArrayEquals(a.credentialId, (signIn(get(a.credentialId)) as KeyOutcome.Done).value.credentialId)
    }

    @Test
    fun pk19NoKeyHereMeansGoneWithoutAFingerprint() {
        assertEquals(KeyOutcome.Gone, signIn(get()))
        make()
        assertEquals("not one the server names", KeyOutcome.Gone, signIn(get(ByteArray(16) { 9 })))
        assertEquals(KeyOutcome.Gone, signIn(GetRequest.own("other.example", "https://" + "other.example", ByteArray(32), emptyList())!!))
        assertEquals("only the making asked", 1, asked)
    }

    @Test
    fun pk20AKeyTheChipDestroyedIsDeletedWithItsRecord() {
        val made = (make() as KeyOutcome.Done).value
        chip.destroyed += AppKey.PREFIX + WebAuthn.b64url(made.credentialId)
        assertEquals(KeyOutcome.Gone, signIn(get()))
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
        assertEquals(1, asked)
    }

    @Test
    fun pk21AChipFaultIsTroubleAndKeepsAKeyAlreadyMade() {
        chip.failMaking = true
        assertEquals(AppKey.NOT_MADE, (make() as KeyOutcome.Trouble).sentence)
        assertTrue(chip.keys.isEmpty())
        chip.failMaking = false
        make()
        chip.failSigning = true
        assertEquals(AppKey.CHIP, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(1, chip.keys.size)
        assertEquals(1, records().size)
    }

    @Test
    fun pk22TwoKeysAndNoNameIsTrouble() {
        make(byteArrayOf(1))
        make(byteArrayOf(2))
        assertEquals(AppKey.MANY, (signIn(get()) as KeyOutcome.Trouble).sentence)
    }

    @Test
    fun pk23SignOutDeletesEveryKeyAlsoOneWithoutARecord() {
        make(byteArrayOf(1))
        make(byteArrayOf(2))
        chip.keys[AppKey.PREFIX + "orphan"] = chip.pair()
        chip.keys["app-lock"] = chip.pair()
        key.forget()
        assertEquals("the lock's own key is PhoneLock's", setOf("app-lock"), chip.keys.keys)
        assertTrue(records().isEmpty())
        // The real wipe paths call it (sign-out and a different person through PhoneLock.forget, the misses and a
        // new fingerprint through erase), and a chip that does not answer still empties the records.
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().putString("x", "y").commit()
        PhoneLock(app).forget()
        assertTrue(records().isEmpty())
        val lock = java.io.File("src/main/kotlin/com/example/erp/app/PhoneLock.kt").readText()
        assertEquals(2, Regex("AppKey\\.forget\\(app\\)").findAll(lock).count())
    }

    @Test
    fun pk24ADamagedRecordSignsNothing() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().putString(WebAuthn.b64url(ByteArray(16)), "$rp not-base64!").commit()
        assertEquals(AppKey.DAMAGED, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(0, asked)
        // A new key for the person clears it.
        make()
        assertEquals(1, records().size)
        assertNull(records()[WebAuthn.b64url(ByteArray(16))])
        assertTrue(signIn(get()) is KeyOutcome.Done)
    }
}

/** A software chip for the computer: the same calls as Android's key store, nothing in hardware. */
private class SoftChip : KeyChip {
    val keys = mutableMapOf<String, KeyPair>()
    val challenges = mutableMapOf<String, ByteArray>()
    val destroyed = mutableSetOf<String>()
    var failMaking = false
    var failSigning = false

    fun pair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    override fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>> {
        if (failMaking) throw ProviderException("the chip failed")
        val pair = pair()
        keys[alias] = pair
        challenges[alias] = challenge.copyOf()
        return pair.public as ECPublicKey to listOf("leaf".toByteArray(), "root".toByteArray())
    }

    override fun signer(alias: String): Signature? {
        if (failSigning) throw ProviderException("the chip failed")
        if (alias in destroyed) throw KeyPermanentlyInvalidatedException()
        return keys[alias]?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it.private) } }
    }

    override fun delete(alias: String) {
        keys.remove(alias)
    }

    override fun aliases(): List<String> = keys.keys.toList()
}
