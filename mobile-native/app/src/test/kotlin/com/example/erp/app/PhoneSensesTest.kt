package com.example.erp.app

import android.location.Location
import android.location.LocationManager
import android.os.Looper
import android.os.SystemClock
import com.example.erp.core.NoPlace
import com.example.erp.core.PlaceRead
import java.time.Duration
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * b101 (the Samsung indoors, 12 Dec 2026): location on, allowed, the phone itself had a fix, yet the app asked only the
 * satellites and said "No location yet". The place is read from the fused provider, or satellites and network at once.
 * Made-up numbers only; no real place.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneSensesTest {
    private val context = RuntimeEnvironment.getApplication()
    private val manager = context.getSystemService(LocationManager::class.java)
    private val shadow = shadowOf(manager)
    private val answers = mutableListOf<PlaceRead>()

    @Before
    fun on() {
        shadow.setLocationEnabled(true)
        shadow.setProviderEnabled(LocationManager.GPS_PROVIDER, true)
        shadow.setProviderEnabled(LocationManager.NETWORK_PROVIDER, true)
    }

    private fun fix(provider: String, accuracy: Float? = 15f, ageMs: Long = 0, mock: Boolean = false) = Location(provider).apply {
        latitude = 10.0
        longitude = 20.0
        accuracy?.let { this.accuracy = it }
        elapsedRealtimeNanos = SystemClock.elapsedRealtimeNanos() - ageMs * 1_000_000
        isMock = mock
    }

    private fun read() = readPlace(context) { answers += it }

    private fun settle(ms: Long = 0) = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ms))

    @Test
    fun gpsSilentWhileTheNetworkAnswers_theNetworkFixIsTaken() {
        read()
        settle()
        assertTrue("no answer before a fix", answers.isEmpty())
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 14f))
        settle()
        val place = answers.single() as PlaceRead.Fix
        assertEquals(14.0, place.accuracyM, 0.0)
        assertFalse(place.mock)
        settle(30_000)
        assertEquals("one answer only", 1, answers.size)
    }

    @Test
    fun theFusedProviderIsAskedWhenThePhoneHasIt() {
        shadow.setProviderEnabled(LocationManager.FUSED_PROVIDER, true)
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.FUSED_PROVIDER, accuracy = 14f))
        settle()
        assertEquals(14.0, (answers.single() as PlaceRead.Fix).accuracyM, 0.0)
    }

    @Test
    fun locationOnButNoFixInTime_isNoFixNotLocationOff() {
        read()
        settle(20_000)
        assertEquals(PlaceRead.Missing(NoPlace.NO_FIX), answers.single())
    }

    @Test
    fun locationOff_isLocationOff() {
        shadow.setLocationEnabled(false)
        read()
        assertEquals(PlaceRead.Missing(NoPlace.LOCATION_OFF), answers.single())
    }

    @Test
    fun aMadeUpFixIsStillMarked() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, mock = true))
        settle()
        assertTrue((answers.single() as PlaceRead.Fix).mock)
    }

    @Test
    fun aFixWithoutAccuracyIsNeverExact() {
        read()
        settle()
        shadow.simulateLocation(fix(LocationManager.GPS_PROVIDER, accuracy = null))
        settle()
        assertEquals(100_000.0, (answers.single() as PlaceRead.Fix).accuracyM, 0.0)
    }

    @Test
    fun aRecentStoredFixIsTaken_anOldOneOrOneWithoutAccuracyIsNot() {
        shadow.setLastKnownLocation(LocationManager.NETWORK_PROVIDER, fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = 5_000))
        read()
        assertEquals(20.0, (answers.single() as PlaceRead.Fix).accuracyM, 0.0)
        answers.clear()
        // Old, or without an accuracy: ignored; the phone is asked afresh. (15 s: past the platform's own 10 s reuse here.)
        shadow.setLastKnownLocation(LocationManager.NETWORK_PROVIDER, fix(LocationManager.NETWORK_PROVIDER, accuracy = 20f, ageMs = 120_000))
        shadow.setLastKnownLocation(LocationManager.GPS_PROVIDER, fix(LocationManager.GPS_PROVIDER, accuracy = null, ageMs = 15_000))
        read()
        settle()
        assertNull(answers.firstOrNull())
        shadow.simulateLocation(fix(LocationManager.NETWORK_PROVIDER, accuracy = 9f))
        settle()
        assertEquals(9.0, (answers.single() as PlaceRead.Fix).accuracyM, 0.0)
    }
}
