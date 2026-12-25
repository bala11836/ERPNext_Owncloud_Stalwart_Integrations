package com.example.erp.app

import android.content.Context
import android.hardware.biometrics.BiometricManager
import android.os.Looper
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.fragment.app.FragmentActivity
import com.example.erp.core.CreateRequest
import com.example.erp.core.KeyScope
import java.security.InvalidAlgorithmParameterException
import java.security.Security
import java.security.UnrecoverableKeyException
import java.util.concurrent.CountDownLatch
import javax.crypto.spec.SecretKeySpec
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowBiometricManager

/**
 * What the app says about the phone's secure chip is what the check of the key's making ([ChipKey.asAsked]) says: on
 * This phone, and in the sentence when no key was made. The key store is played ([PlayedKeyStore]); a real chip is
 * only on a real phone.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class KeyTruthTest {
    @get:Rule
    val compose = createComposeRule()

    private val app = RuntimeEnvironment.getApplication()
    private val chipSentence = "This phone cannot keep the app's key safely, so the app cannot be used on it. Tell your admin."

    @Before
    fun aPhoneWithItsFingerprintSaved() {
        PlayedKeyStore.readers.clear()
        PlayedKeyStore.install()
        Shadow.extract<ShadowBiometricManager>(app.getSystemService(BiometricManager::class.java)).setCanAuthenticate(true)
    }

    @After
    fun restore() {
        PlayedKeyStore.keys.clear()
        PlayedKeyStore.info = null
        PlayedKeyStore.refuses = null
        PlayedKeyStore.unreadable = null
        PlayedKeyStore.gate = null
        PlayedKeyStore.readers.clear()
        Security.removeProvider(PhoneLock.STORE)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
    }

    /** A key as asked in everything except where it lives: [level] says chip or software. */
    private fun keyInfo(level: Int): KeyInfo {
        val made = KeyInfo::class.java.declaredConstructors.first().apply { isAccessible = true }
        val info = made.newInstance(*made.parameterTypes.map { type ->
            when {
                type == Boolean::class.javaPrimitiveType -> false
                type == Int::class.javaPrimitiveType -> 0
                type == Long::class.javaPrimitiveType -> 0L
                type == String::class.java -> "k"
                type.isArray -> java.lang.reflect.Array.newInstance(type.componentType!!, 0)
                else -> null
            }
        }.toTypedArray()) as KeyInfo
        fun set(name: String, value: Any) = KeyInfo::class.java.getDeclaredField(name).apply { isAccessible = true }.set(info, value)
        val chip = level != KeyProperties.SECURITY_LEVEL_SOFTWARE
        set("mSecurityLevel", level)
        set("mInsideSecureHardware", chip)
        set("mUserAuthenticationRequired", true)
        set("mUserAuthenticationType", KeyProperties.AUTH_BIOMETRIC_STRONG)
        set("mUserAuthenticationRequirementEnforcedBySecureHardware", chip)
        set("mInvalidatedByBiometricEnrollment", true)
        return info
    }

    private fun holds(level: Int) {
        PlayedKeyStore.keys[PhoneLock.ALIAS] = SecretKeySpec(ByteArray(32) { 9 }, "AES")
        PlayedKeyStore.info = keyInfo(level)
    }

    private fun count(words: String) = compose.onAllNodes(hasText(words, substring = true)).fetchSemanticsNodes().size

    /** This phone, drawn, once its "Secure chip" line says [line]. */
    private fun saysOfTheChip(line: String) {
        draw()
        compose.waitUntil(10_000) { count(line) == 1 }
        assertEquals("the checking is over", 0, count("Checking this phone."))
    }

    private fun draw() {
        val check = checkPhone(app)
        assertTrue("only the fingerprint decides this one", check.usable)
        compose.setContent { ErpTheme(com.example.erp.core.Palettes.LIGHT) { PhoneScreen(check, "Test Phone", "0.1.0") } }
    }

    private val good = "This phone can keep a fingerprint-locked key."
    private val notKnown = "The app does not know yet whether this phone can keep a fingerprint-locked key."
    private val noAnswer = "The phone's secure chip did not answer. Restart the phone and try again."
    private val noKey = "Not known yet. The app finds out when it makes your key."

    private fun aKeyInTheChipIsOk(level: Int) {
        holds(level)
        saysOfTheChip("Built into the processor.")
        assertEquals("the sensor, the chip and Android", 3, count("OK"))
        assertEquals(1, count(good))
    }

    @Test
    fun thisPhoneSaysOkForAKeyInTheProcessorsChip() = aKeyInTheChipIsOk(KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT)

    @Test
    fun thisPhoneSaysOkForAKeyInStrongBox() = aKeyInTheChipIsOk(KeyProperties.SECURITY_LEVEL_STRONGBOX)

    /** A key that was accepted and reads weaker later; a phone without a chip never gets this far ([afterTheRefusalThisPhoneSaysThatItIsNotKnownYet]). */
    @Test
    fun thisPhoneSaysThatAKeyIsNotInTheChip() {
        holds(KeyProperties.SECURITY_LEVEL_SOFTWARE)
        saysOfTheChip("This phone does not keep your key safely. Tell your admin.")
        assertEquals(1, count("Failed"))
        assertEquals(1, count("This phone cannot keep a fingerprint-locked key safely."))
        assertEquals("never the good word beside it", 0, count(good))
    }

    /** Only making a key shows it: the page says so, makes none, and leaves the lock's file alone. */
    private fun withoutAKey() {
        saysOfTheChip(noKey)
        assertEquals(1, count(notKnown))
        assertEquals(0, count(good))
        assertTrue(PlayedKeyStore.keys.isEmpty())
        assertTrue(app.getSharedPreferences("lock", Context.MODE_PRIVATE).all.isEmpty())
    }

    @Test
    fun withoutAKeyThisPhoneSaysThatItIsNotKnownYetAndMakesNone() = withoutAKey()

    /** What a phone without a secure chip shows: its weak key is deleted when it is made, so there is none to read. */
    @Test
    fun afterTheRefusalThisPhoneSaysThatItIsNotKnownYet() {
        PlayedKeyStore.info = keyInfo(KeyProperties.SECURITY_LEVEL_SOFTWARE)
        assertEquals(chipSentence, lockKeyRefused())
        withoutAKey()
    }

    /** Android's store says a destroyed key (a new fingerprint) this way, without a cause. */
    @Test
    fun aDestroyedKeyIsNoKey() {
        PlayedKeyStore.unreadable = UnrecoverableKeyException("User changed or deleted their auth credentials")
        withoutAKey()
    }

    private fun saysThatItDidNotAnswer() {
        saysOfTheChip(noAnswer)
        assertEquals(1, count(notKnown))
        assertEquals(0, count(good) + count(noKey))
    }

    @Test
    fun aKeyStoreThatRefusesIsNeverOk() {
        PlayedKeys.fresh() // refuses to give a key out
        saysThatItDidNotAnswer()
    }

    /** Android 12 and later say every passing fault of the store this way, with the fault as its cause: a key is there. */
    @Test
    fun aFaultOfTheKeyStoreIsNotCalledNoKey() {
        holds(KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT)
        PlayedKeyStore.unreadable = UnrecoverableKeyException("Failed to obtain information about key").apply { initCause(IllegalStateException("busy")) }
        saysThatItDidNotAnswer()
    }

    /** What the start page and every return to the app read ([checkPhone]) asks the key store for no key. */
    @Test
    fun theStartOfTheAppDoesNotReadTheKey() {
        holds(KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT)
        assertTrue(checkPhone(app).usable)
        assertTrue("${PlayedKeyStore.readers}", PlayedKeyStore.readers.isEmpty())
    }

    @Test
    fun theKeyIsReadBesideTheMainThreadAndThePageSaysSoMeanwhile() {
        holds(KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT)
        val gate = CountDownLatch(1)
        PlayedKeyStore.gate = gate
        draw()
        compose.waitForIdle()
        assertTrue("the line and the note", count("Checking this phone.") == 2)
        assertEquals("nothing is said before it is known", 0, count(good) + count("Built into the processor."))
        gate.countDown()
        compose.waitUntil(10_000) { count(good) == 1 }
        assertEquals(0, count("Checking this phone."))
        assertTrue(PlayedKeyStore.readers.isNotEmpty() && Looper.getMainLooper().thread !in PlayedKeyStore.readers)
    }

    private fun lockKeyRefused(): String {
        var result: LockResult? = null
        PhoneLock(app).make(Robolectric.buildActivity(FragmentActivity::class.java).get()) { result = it }
        assertTrue("no key is left behind", PlayedKeyStore.keys.isEmpty())
        return (result as LockResult.Trouble).sentence
    }

    private fun signInKeyRefused(): String {
        val scope = KeyScope.of("example.com")!!
        val request = CreateRequest.own(scope, "example.com", "https://" + "example.com", ByteArray(32) { 1 }, byteArrayOf(1), listOf(-7L), emptyList())!!
        var result: KeyOutcome<*>? = null
        AppKey(app, KeystoreChip(app), lockReady = { true }, owner = { null }, scope = { scope })
            .makeCredential(request, { _, _, _, _ -> error("no fingerprint is asked") }) { result = it }
        return (result as KeyOutcome.Trouble).sentence
    }

    @Test
    fun withoutASecureChipTheRefusalSaysSoAndNotTheFingerprint() {
        PlayedKeyStore.info = keyInfo(KeyProperties.SECURITY_LEVEL_SOFTWARE)
        assertEquals(chipSentence, lockKeyRefused())
        assertEquals(chipSentence, signInKeyRefused())
    }

    @Test
    fun withoutASavedFingerprintTheRefusalStillSendsToTheSettings() {
        PlayedKeyStore.refuses = InvalidAlgorithmParameterException("At least one biometric must be enrolled")
        assertEquals("This phone could not lock a key to your fingerprint, so no key was made. Check that your fingerprint is saved in the phone's Settings.", lockKeyRefused())
        assertEquals("This phone could not lock a sign-in key to your fingerprint, so no key was made. Check that your fingerprint is saved in the phone's Settings.", signInKeyRefused())
    }

    /** A chip key whose certificate is missing: refused as before, and not said to be the chip's fault. */
    @Test
    fun aChipKeyWithoutItsCertificateKeepsTheOldSentence() {
        PlayedKeyStore.info = keyInfo(KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT)
        assertNotEquals(chipSentence, signInKeyRefused())
    }
}
