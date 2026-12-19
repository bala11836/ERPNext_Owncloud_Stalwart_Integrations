package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983 (additive): every feature treats it as known. */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        val c = "0a9857c26983"
        assertTrue(c in SignIn.KNOWN_CONTRACTS)
        assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
        assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
        assertTrue(c in Zones.ZONE_CONTRACTS)
        assertTrue(c in LeaveSend.CONTRACTS)
        assertTrue(c in HrWrites.CONTRACTS)
    }
}
