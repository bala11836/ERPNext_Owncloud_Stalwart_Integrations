package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d, P310 45c1662f4a50 (additive) and P310 merged with the owner's main 6fb98e0d2abf: every feature treats them as known. */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        for (c in listOf("0a9857c26983", "fd05fb30087d", "45c1662f4a50", "6fb98e0d2abf")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue(NewFaces.server("6fb98e0d2abf")) // P290's list is on the merged main
        assertTrue("6fb98e0d2abf" in NewFaces.CONTRACTS)
    }
}
