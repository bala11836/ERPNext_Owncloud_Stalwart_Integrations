package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d (additive): every feature treats both as known. */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        // P302 (#430): 2d87382645f9, the corner points on that main; and 911839bd0a0b on the owner's main a64b2fc5; a merge that drops one from a set fails here.
        for (c in listOf("0a9857c26983", "fd05fb30087d", "2d87382645f9", "911839bd0a0b")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue("2d87382645f9" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("911839bd0a0b" in BoundaryWalk.CORNER_CONTRACTS)
    }
}
