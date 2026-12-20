package com.example.erp.core

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * P310: the face engine follows a stricter stored server value, never a looser one than the values fixed before P310
 * (the MD's standing rule; loosening on the phone needs the MD and the owner). One test per value.
 */
class FaceNumbersTest {
    private val base = FaceLimits(0.45, 0.05, 0.30, 0.8, 0.3, 3, 7, 1, 10, 5, 5, 3, 2, 7, 120, 120)

    private fun <T> with(limits: FaceLimits, read: () -> T): T {
        FaceNumbers.stored = limits
        return read()
    }

    @After
    fun reset() {
        FaceNumbers.stored = null
    }

    @Test
    fun nothingStoredIsTheValuesFixedBefore() {
        FaceNumbers.stored = null
        assertEquals(listOf(0.45, 0.05, 0.30), listOf(FaceNumbers.matchLine, FaceNumbers.matchMargin, FaceNumbers.resemblesFloor))
        assertEquals(listOf(3, 7, 1, 10), listOf(FaceNumbers.reregistrationAttempts, FaceNumbers.reregistrationDays, FaceNumbers.reregistrationMinHours, FaceNumbers.attemptWindowMinutes))
    }

    @Test
    fun matchLineOnlyHigher() {
        assertEquals(0.45, with(base.copy(matchLine = 0.40)) { FaceNumbers.matchLine }, 0.0)
        assertEquals(0.50, with(base.copy(matchLine = 0.50)) { FaceNumbers.matchLine }, 0.0)
    }

    @Test
    fun matchMarginOnlyHigher() {
        assertEquals(0.05, with(base.copy(matchMargin = 0.02)) { FaceNumbers.matchMargin }, 0.0)
        assertEquals(0.10, with(base.copy(matchMargin = 0.10)) { FaceNumbers.matchMargin }, 0.0)
    }

    @Test
    fun resemblesFloorOnlyHigherAndNotAboveTheMatchLine() {
        assertEquals(0.30, with(base.copy(resemblesFloor = 0.25)) { FaceNumbers.resemblesFloor }, 0.0) // lower: looser, ignored
        assertEquals(0.40, with(base.copy(resemblesFloor = 0.40)) { FaceNumbers.resemblesFloor }, 0.0) // higher: stricter, used
        assertEquals(0.45, with(base.copy(matchLine = 0.38, resemblesFloor = 0.60)) { FaceNumbers.resemblesFloor }, 0.0) // capped at the match line
    }

    @Test
    fun reregistrationAttemptsOnlyMore() {
        assertEquals(3, with(base.copy(reregistrationAttempts = 2)) { FaceNumbers.reregistrationAttempts })
        assertEquals(4, with(base.copy(reregistrationAttempts = 4)) { FaceNumbers.reregistrationAttempts })
    }

    @Test
    fun reregistrationDaysOnlyFewer() {
        assertEquals(7, with(base.copy(reregistrationDays = 14)) { FaceNumbers.reregistrationDays })
        assertEquals(5, with(base.copy(reregistrationDays = 5)) { FaceNumbers.reregistrationDays })
    }

    @Test
    fun reregistrationMinHoursOnlyMore() {
        assertEquals(1, with(base.copy(reregistrationMinHours = 0)) { FaceNumbers.reregistrationMinHours })
        assertEquals(2, with(base.copy(reregistrationMinHours = 2)) { FaceNumbers.reregistrationMinHours })
    }

    @Test
    fun attemptWindowMinutesOnlyLonger() {
        assertEquals(10, with(base.copy(attemptWindowMinutes = 5)) { FaceNumbers.attemptWindowMinutes })
        assertEquals(15, with(base.copy(attemptWindowMinutes = 15)) { FaceNumbers.attemptWindowMinutes })
    }

    @Test
    fun theRulesSelfTestRunsWithTheFixedValues() {
        FaceNumbers.stored = base.copy(matchLine = 0.6, reregistrationAttempts = 5)
        assertEquals(0.45 to 3, FaceNumbers.asBefore { FaceNumbers.matchLine to FaceNumbers.reregistrationAttempts })
        assertEquals(0.6, FaceNumbers.matchLine, 0.0)
    }
}
