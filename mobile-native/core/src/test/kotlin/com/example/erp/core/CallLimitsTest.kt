package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of `CallLimits`' path table. */
class CallLimitsTest {
    @Test
    fun l1AReadAFormOrASignInStepHasTheReadLimit() {
        assertEquals(20_000L, CallLimits.READ_MS)
        assertEquals(CallLimits.READ_MS, CallLimits.totalMs(SignIn.BOOTSTRAP, save = false))
        assertEquals(CallLimits.READ_MS, CallLimits.totalMs(SignIn.REVOKE, save = false))
        assertEquals("a step of the app's own sign-in", CallLimits.READ_MS, CallLimits.totalMs("", save = false))
    }

    @Test
    fun l2ASaveHasTheSaveLimit() {
        assertEquals(60_000L, CallLimits.SAVE_MS)
        assertEquals(CallLimits.SAVE_MS, CallLimits.totalMs("custom_hr.api.self_check_in", save = true))
    }

    @Test
    fun l5AMailRequestHasTheMailLimit() {
        assertEquals(40_000L, CallLimits.MAIL_MS)
        assertEquals(CallLimits.MAIL_MS, CallLimits.totalMs(CallLimits.MAIL, save = false))
    }

    @Test
    fun l4TheTokenEndpointHasTheSaveLimit() {
        assertEquals(CallLimits.SAVE_MS, CallLimits.totalMs(SignIn.TOKEN, save = false))
    }

    @Test
    fun l3TheFaceDownloadsPagesHaveNoTotalLimit() {
        assertNull(CallLimits.totalMs(FacePhone.DOWNLOAD, save = true))
        assertNull(CallLimits.totalMs(FacePhone.DOWNLOAD, save = false))
    }

    @Test
    fun l6AFileHasALimitScaledByItsSizeWithACap() {
        assertEquals(CallLimits.FILE_BASE_MS, CallLimits.fileMs(0))
        assertEquals(CallLimits.FILE_BASE_MS, CallLimits.fileMs(-5))
        assertEquals(CallLimits.FILE_BASE_MS + 1_000, CallLimits.fileMs(CallLimits.FILE_BYTES_PER_S))
        assertEquals(CallLimits.FILE_BASE_MS + 1_024_000, CallLimits.fileMs(32L * 1_048_576))
        assertEquals(CallLimits.FILE_CAP_MS, CallLimits.fileMs(Long.MAX_VALUE))
    }
}
