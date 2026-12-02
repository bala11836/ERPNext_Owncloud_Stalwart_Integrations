package com.example.erp.app

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyPermanentlyInvalidatedException
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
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
 * One test per app row of the path table in `AppKey.kt` (PK15-PK24, PK28-PK33), against a software chip: the computer has no
 * key store. Only a real phone shows the attestation chain, StrongBox, the fingerprint question and the chip
 * destroying a key when a fingerprint is added.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppKeyTest {
    private val app = RuntimeEnvironment.getApplication()
    private val chip = SoftChip()
    private var lockKey = true
    private val rp = "example.com"
    private val web = "https://$rp"
    private val scope = KeyScope.of(rp)!!
    private var scopeInUse: KeyScope? = scope
    private var clock = 7L
    private val key = AppKey(app, chip, lockReady = { lockKey }, scope = { scopeInUse }, now = { clock })
    private var asked = 0
    private val titles = mutableListOf<String>()

    /** A match: the stand-in for one real fingerprint. */
    private val touch: AskFingerprint = { title, signature, done, onMatch ->
        asked++
        titles += title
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

    private fun create(user: ByteArray = byteArrayOf(1), algorithms: List<Long> = listOf(-7L), excluded: List<ByteArray> = emptyList()) =
        CreateRequest.own(scope, rp, web, ByteArray(32) { 1 }, user, algorithms, excluded)!!
    private fun get(vararg allow: ByteArray) = GetRequest.own(scope, rp, web, ByteArray(32) { 2 }, allow.toList())!!

    private fun make(user: ByteArray = byteArrayOf(1), ask: AskFingerprint = touch, request: CreateRequest = create(user)): KeyOutcome<Created> {
        var result: KeyOutcome<Created>? = null
        key.makeCredential(request, ask) { result = it }
        return result!!
    }

    /** Made, and the server took it (the route's upload succeeded). */
    private fun registered(user: ByteArray = byteArrayOf(1)): Created =
        (make(user) as KeyOutcome.Done).value.also { assertTrue(key.confirmed(it.credentialId)) }

    private fun signIn(request: GetRequest, ask: AskFingerprint = touch, title: String = AppKey.SIGN): KeyOutcome<com.example.erp.core.Asserted> {
        var result: KeyOutcome<com.example.erp.core.Asserted>? = null
        key.getAssertion(request, ask, title) { result = it }
        return result!!
    }

    private fun records() = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all

    private fun verify(pair: KeyPair, bytes: ByteArray, signature: ByteArray) =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(bytes) }.verify(signature)

    @Test
    fun pk15AKeyIsMadeWithTheClientDataHashInItsAttestation() {
        val made = (make() as KeyOutcome.Done).value
        val alias = AppKey.PREFIX + WebAuthn.b64url(made.credentialId)
        assertEquals("the contract's 32 random bytes", 32, made.credentialId.size)
        assertEquals(setOf(alias), chip.keys.keys)
        assertArrayEquals("the attestation challenge is the client data's hash", create().clientData.hash, chip.challenges[alias])
        assertEquals(WebAuthn.FLAGS_MADE, made.authenticatorData[32])
        assertArrayEquals(WebAuthn.registrationData(rp, create().aaguid, made.credentialId, chip.keys[alias]!!.public as ECPublicKey), made.authenticatorData)
        assertTrue(verify(chip.keys[alias]!!, made.authenticatorData + WebAuthn.sha256(made.clientDataJson!!), made.signature))
        assertEquals(listOf("leaf", "root"), made.chain.map { String(it) })
        assertEquals("kept as new until the server takes it", mapOf(WebAuthn.b64url(made.credentialId) to "$rp AQ new 7"), records())
        assertTrue(key.confirmed(made.credentialId))
        assertEquals(mapOf(WebAuthn.b64url(made.credentialId) to "$rp AQ"), records())
        assertEquals(listOf(AppKey.MAKE), titles)
        assertTrue("sir's AAGUID", made.authenticatorData.copyOfRange(37, 53).contentEquals(WebAuthn.aaguid(KeyScope.AAGUID)))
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
        // No lock key: nothing is made and no fingerprint asked, so a miss can never erase a lock key that never existed.
        lockKey = false
        asked = 0
        assertEquals(AppKey.NO_LOCK, (make() as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.NO_LOCK, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(0, asked)
        assertTrue(chip.keys.isEmpty())
    }

    @Test
    fun pk17TheOldKeyStaysUntilTheServerTookTheNewOne() {
        val first = registered()
        assertEquals(KeyOutcome.Cancelled, make(ask = cancel))
        assertEquals("a cancelled new key never costs the old one", 1, chip.keys.size)
        // A new key made while the old one exists, and the upload fails: both stay, and the old key still signs.
        val second = (make() as KeyOutcome.Done).value
        assertEquals(2, chip.keys.size)
        assertArrayEquals("the server named only the old key", first.credentialId, (signIn(get(first.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals("no names: the confirmed key, not the new one", first.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        // The route reports the server took it: only now the old key goes.
        assertTrue(key.confirmed(second.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(second.credentialId)), chip.keys.keys)
        assertEquals(KeyOutcome.Gone, signIn(get(first.credentialId)))
        assertArrayEquals(second.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertTrue("an unknown key is not confirmed", !key.confirmed(ByteArray(16) { 9 }))
    }

    @Test
    fun pk18EachAccountHasItsOwnKey() {
        val a = registered(byteArrayOf(1))
        val b = registered(byteArrayOf(2))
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
    fun pk29ANamedNewKeyIsNotProofTheServerEnrolledIt() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value // made, perhaps held by the server, perhaps never enrolled (contract 5.8)
        val both = setOf(a, b).map { AppKey.PREFIX + WebAuthn.b64url(it.credentialId) }.toSet()
        // Both named: the confirmed key signs, both are kept.
        assertArrayEquals(a.credentialId, (signIn(get(a.credentialId, b.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(both, chip.keys.keys)
        // Only the new key named: it signs, nothing is deleted.
        assertArrayEquals(b.credentialId, (signIn(get(b.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(both, chip.keys.keys)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        // Excluded at making through the QR route: AlreadyRegistered, and still nothing confirmed or deleted.
        assertEquals(KeyOutcome.AlreadyRegistered,
            make(request = CreateRequest.fromHybrid(scope, rp, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(b.credentialId))!!))
        assertEquals(both, chip.keys.keys)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        // The route's word that the server accepted B: only now A goes.
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(b.credentialId)), chip.keys.keys)
        assertEquals(KeyOutcome.Gone, signIn(get(a.credentialId)))
    }

    @Test
    fun pk29AnExcludeListTouchesNoKeyOfAnyPerson() {
        val a = registered(byteArrayOf(1))
        val other = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        val before = chip.keys.keys.toSet()
        // The spec refuses when any listed key is held here, whoever's it is, and nothing is confirmed or deleted.
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = create(byteArrayOf(1), excluded = listOf(other.credentialId))))
        assertEquals(before, chip.keys.keys)
        assertEquals("$rp Ag new 7", records()[WebAuthn.b64url(other.credentialId)])
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(a.credentialId) in chip.keys)
    }

    @Test
    fun confirmingRemovesEachOlderRecordBeforeItsKeyAndMarksTheNewKeyLast() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value
        val prefs = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        val seen = mutableListOf<String>()
        chip.onDelete = { alias ->
            seen += "record of the deleted key: " + prefs.getString(alias.removePrefix(AppKey.PREFIX), null)
            seen += "the new key: " + prefs.getString(WebAuthn.b64url(b.credentialId), null)
        }
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(listOf("record of the deleted key: null", "the new key: $rp AQ new 7"), seen)
        assertEquals("$rp AQ", prefs.getString(WebAuthn.b64url(b.credentialId), null))
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(a.credentialId) !in chip.keys)
    }

    @Test
    fun pk30AnotherRelyingPartyIsRefusedBeforeTheChipIsAsked() {
        registered()
        val callsBefore = chip.calls
        val askedBefore = asked
        val other = KeyScope.of("other.example")!!
        val make = make(request = CreateRequest.fromHybrid(other, "other.example", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!)
        assertEquals(AppKey.WRONG_SERVICE, (make as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.WRONG_SERVICE, (signIn(GetRequest.fromHybrid(other, "other.example", ByteArray(32), emptyList())!!) as KeyOutcome.Trouble).sentence)
        val otherAaguid = KeyScope.of(rp, "11111111-2222-3333-4444-555555555555")!!
        assertEquals("another AAGUID than this build's", AppKey.WRONG_SERVICE,
            (make(request = CreateRequest.own(otherAaguid, rp, web, ByteArray(32) { 1 }, byteArrayOf(1), listOf(-7L), emptyList())!!) as KeyOutcome.Trouble).sentence)
        scopeInUse = null
        assertEquals("no sign-in host set", AppKey.WRONG_SERVICE, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.WRONG_SERVICE, (make() as KeyOutcome.Trouble).sentence)
        assertEquals("no chip call", callsBefore, chip.calls)
        assertEquals("no fingerprint asked", askedBefore, asked)
    }

    @Test
    fun pk31AKeyTheServerRefusedIsDiscardedOnlyWhileNew() {
        val a = registered(byteArrayOf(1))
        val other = registered(byteArrayOf(2))
        val made = (make(byteArrayOf(1)) as KeyOutcome.Done).value
        assertTrue(key.discard(made.credentialId))
        assertTrue(!key.discard(made.credentialId))
        assertTrue("a confirmed key is never discarded", !key.discard(a.credentialId))
        assertEquals("the confirmed key and the other person's key stay",
            setOf(a, other).map { AppKey.PREFIX + WebAuthn.b64url(it.credentialId) }.toSet(), chip.keys.keys)
        assertEquals(2, records().size)
    }

    @Test
    fun pk32TheAppsOwnEnrolmentReplacesThePersonsKeyTheServerHolds() {
        val a = registered()
        val b = (make(request = create(excluded = listOf(a.credentialId))) as KeyOutcome.Done).value
        assertEquals("A kept until the server took B", 2, chip.keys.size)
        assertArrayEquals(a.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(b.credentialId)), chip.keys.keys)
        // The QR route keeps the spec's refusal.
        assertEquals(KeyOutcome.AlreadyRegistered,
            make(request = CreateRequest.fromHybrid(scope, rp, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(b.credentialId))!!))
    }

    @Test
    fun pk33SeveralNewKeysOfOnePersonTheNewestSigns() {
        clock = 10
        val first = (make() as KeyOutcome.Done).value
        clock = 20
        val second = (make() as KeyOutcome.Done).value
        assertArrayEquals(second.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals(second.credentialId, (signIn(get(first.credentialId, second.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals("named alone, the older one signs", first.credentialId, (signIn(get(first.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(2, chip.keys.size)
        // New keys of two people: still MANY.
        make(byteArrayOf(2))
        assertEquals(AppKey.MANY, (signIn(get()) as KeyOutcome.Trouble).sentence)
    }

    @Test
    fun pk33AClockSetBackCannotReorderTheNewKeys() {
        clock = 1000
        make()
        clock = 5 // the phone's clock was set back
        val later = (make() as KeyOutcome.Done).value
        assertEquals("$rp AQ new 1001", records()[WebAuthn.b64url(later.credentialId)])
        assertArrayEquals("the last one made signs", later.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
    }

    @Test
    fun pk32AnExcludeListNamingAnotherPersonTooStillRefuses() {
        val a = registered(byteArrayOf(1))
        val other = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        val before = chip.keys.keys.toSet()
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = create(byteArrayOf(1), excluded = listOf(a.credentialId, other.credentialId))))
        assertEquals(before, chip.keys.keys)
    }

    @Test
    fun pk32ThePasskeyServiceRouteKeepsTheSpecsRefusal() {
        val a = registered()
        val supplied = CreateRequest.supplied(scope, rp, web, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(a.credentialId))!!
        assertTrue(!supplied.enrolment)
        assertTrue(create().enrolment)
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = supplied))
        assertEquals(1, chip.keys.size)
    }

    @Test
    fun pk24OldOrBrokenRecordFormsAreDamagedAndNeverSign() {
        val id = WebAuthn.b64url(ByteArray(32) { 3 })
        chip.keys[AppKey.PREFIX + id] = chip.pair()
        val prefs = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        for (broken in listOf("$rp AQ new", "$rp AQ new x", "$rp AQ new 99999999999999999999", "$rp AQ new -5", "$rp AQ ", "$rp AQ new 7 ", "$rp AQ old 7", "$rp  AQ")) {
            prefs.edit().clear().putString(id, broken).commit()
            assertEquals(broken, AppKey.DAMAGED, (signIn(get()) as KeyOutcome.Trouble).sentence)
            assertEquals(broken, AppKey.DAMAGED, (signIn(get(ByteArray(32) { 3 })) as KeyOutcome.Trouble).sentence)
        }
        assertEquals("no fingerprint asked", 0, asked)
    }

    @Test
    fun confirmingAKeyAlreadyConfirmedDeletesNothing() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value
        assertTrue(key.confirmed(a.credentialId))
        assertEquals("B kept", 2, chip.keys.size)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
    }

    @Test
    fun aRecordThatCannotBeRemovedKeepsItsKeyAndStopsTheConfirmation() {
        val flaky = FlakyPrefs(app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE))
        val shaky = AppKey(app, chip, lockReady = { true }, scope = { scope }, now = { clock }, records = flaky)
        var made: KeyOutcome<Created>? = null
        shaky.makeCredential(create(), touch) { made = it }
        val a = (made as KeyOutcome.Done).value
        assertTrue(shaky.confirmed(a.credentialId))
        shaky.makeCredential(create(), touch) { made = it }
        val b = (made as KeyOutcome.Done).value
        flaky.failRemove = true
        assertTrue("stopped", !shaky.confirmed(b.credentialId))
        assertTrue("A's key kept", AppKey.PREFIX + WebAuthn.b64url(a.credentialId) in chip.keys)
        assertEquals("$rp AQ", records()[WebAuthn.b64url(a.credentialId)])
        assertEquals("B still new", "$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        assertTrue(!shaky.discard(b.credentialId))
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(b.credentialId) in chip.keys)
    }

    @Test
    fun aWipeClearsTheRecordsBeforeDeletingTheKeys() {
        registered()
        make(byteArrayOf(2))
        val seen = mutableListOf<Int>()
        chip.onDelete = { seen += records().size }
        key.forget()
        assertEquals("no record left at any key's deletion", listOf(0, 0), seen)
    }

    @Test
    fun pk22TwoKeysAndNoNameIsTrouble() {
        registered(byteArrayOf(1))
        registered(byteArrayOf(2))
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
        // A new key for the person, once the server took it, clears it.
        registered()
        assertEquals(1, records().size)
        assertNull(records()[WebAuthn.b64url(ByteArray(16))])
        assertTrue(signIn(get()) is KeyOutcome.Done)
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppKeyRequestTest {
    private val app = RuntimeEnvironment.getApplication()
    private val chip = SoftChip()
    private val key = AppKey(app, chip, lockReady = { true }, scope = { KeyScope.of("example.com") })
    private val scope = KeyScope.of("example.com")!!
    private var asked = 0
    private val touch: AskFingerprint = { _, signature, done, onMatch ->
        asked++
        done(onMatch(signature))
    }

    @Test
    fun pk28AKeyTheServerAlreadyHoldsOrNoEs256MakesNothing() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        fun make(request: CreateRequest): KeyOutcome<Created> {
            var result: KeyOutcome<Created>? = null
            key.makeCredential(request, touch) { result = it }
            return result!!
        }
        val held = (make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!) as KeyOutcome.Done).value
        assertEquals(1, asked)
        assertEquals(KeyOutcome.AlreadyRegistered, make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(held.credentialId))!!))
        assertEquals(KeyOutcome.NotSupported, make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-257L), emptyList())!!))
        assertTrue("an empty list means ES256 is taken", CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(2), emptyList(), emptyList())!!.takesEs256)
        assertEquals("no fingerprint asked, nothing made", 1, asked)
        assertEquals(1, chip.keys.size)
        // Another key named as registered (from another phone) does not stop this one, and deletes nothing here.
        assertTrue(make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(ByteArray(32) { 5 }))!!) is KeyOutcome.Done)
        assertEquals("the earlier new key is kept until the route confirms one", 2, chip.keys.size)
        assertTrue(chip.keys.containsKey(AppKey.PREFIX + WebAuthn.b64url(held.credentialId)))
    }

    @Test
    fun theQrRoutesQuestionHasItsOwnTitle() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        val titles = mutableListOf<String>()
        val ask: AskFingerprint = { title, signature, done, onMatch ->
            titles += title
            done(onMatch(signature))
        }
        key.makeCredential(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!, ask) {}
        key.getAssertion(GetRequest.fromHybrid(scope, "example.com", ByteArray(32), emptyList())!!, ask, AppKey.SIGN_ON_COMPUTER) {}
        assertEquals(listOf(AppKey.MAKE, "Sign in on the computer"), titles)
    }
}

/** The phone's preferences, with a switch that makes every removal fail to write (a full or broken storage). */
private class FlakyPrefs(private val real: SharedPreferences) : SharedPreferences by real {
    var failRemove = false

    override fun edit(): SharedPreferences.Editor = Editor(real.edit())

    private inner class Editor(private val e: SharedPreferences.Editor) : SharedPreferences.Editor by e {
        private var removing = false

        override fun remove(key: String?): SharedPreferences.Editor = apply {
            removing = true
            e.remove(key)
        }

        override fun commit(): Boolean = if (failRemove && removing) false else e.commit()
    }
}

/** A software chip for the computer: the same calls as Android's key store, nothing in hardware. */
private class SoftChip : KeyChip {
    val keys = mutableMapOf<String, KeyPair>()
    val challenges = mutableMapOf<String, ByteArray>()
    val destroyed = mutableSetOf<String>()
    var failMaking = false
    var failSigning = false
    var calls = 0
    var onDelete: (String) -> Unit = {}

    fun pair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    override fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>> {
        calls++
        if (failMaking) throw ProviderException("the chip failed")
        val pair = pair()
        keys[alias] = pair
        challenges[alias] = challenge.copyOf()
        return pair.public as ECPublicKey to listOf("leaf".toByteArray(), "root".toByteArray())
    }

    override fun signer(alias: String): Signature? {
        calls++
        if (failSigning) throw ProviderException("the chip failed")
        if (alias in destroyed) throw KeyPermanentlyInvalidatedException()
        return keys[alias]?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it.private) } }
    }

    override fun delete(alias: String) {
        onDelete(alias)
        keys.remove(alias)
    }

    override fun aliases(): List<String> = keys.keys.toList()
}
