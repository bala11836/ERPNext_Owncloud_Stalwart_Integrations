package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d (additive): every feature treats both as known; so P313's 490ec160f0ec (20 Dec 2026) and b1d0ba18307e (21 Dec 2026, on the owner's main 08b55513; additive). */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        for (c in listOf("0a9857c26983", "fd05fb30087d", "490ec160f0ec", "b1d0ba18307e")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
    }
}
