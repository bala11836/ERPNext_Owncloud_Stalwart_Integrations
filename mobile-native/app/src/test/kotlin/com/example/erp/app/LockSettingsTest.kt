package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.KeyLoss
import java.time.Duration
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowSystemClock

/** The fingerprint lock follows the settings in use (B44, B45), not a fixed number. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class LockSettingsTest {
    private val before = SettingsInUse.now

    @After
    fun restore() {
        SettingsInUse.now = before
        Session.lock()
    }

    @Test
    fun awayForTheSetMinutesLocksAndNotBefore() {
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_AWAY_MINUTES, 1)!!
        Session.open(ByteArray(32) { 7 })
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofSeconds(30))
        Session.back()
        assertEquals("30 seconds away: still open", true, Session.isOpen)
        Session.left()
        ShadowSystemClock.advanceBy(Duration.ofSeconds(61))
        Session.back()
        assertEquals("61 seconds away with 1 minute set: locked", false, Session.isOpen)
    }

    @Test
    fun theSetNumberOfMissesErasesTheKey() {
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_MISSES, 3)!!
        val app = RuntimeEnvironment.getApplication()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        val lock = PhoneLock(app)
        assertEquals(false, lock.countMiss())
        assertEquals(false, lock.countMiss())
        assertEquals(null, lock.loss)
        assertEquals("the third miss erases", true, lock.countMiss())
        assertEquals(KeyLoss.MISSES, lock.loss)
    }
}
