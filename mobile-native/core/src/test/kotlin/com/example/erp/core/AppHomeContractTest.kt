package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d (additive): every feature treats both as known. */
class AppHomeContractTest {
    // P315 reports e48a71ca195e (on the owner's main a64b2fc5), 43c4b34fe2cb (on 399fd2dd) and 0d1b73eaf3e8 (with `site`, on 08b55513), additive: also known everywhere, and by face registration and site times.
    @Test fun theOneStepSheetContractIsKnownEverywhere() {
        for (c in listOf("e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8")) for (set in listOf(SignIn.KNOWN_CONTRACTS, AdminPhone.ADMIN_CONTRACTS, BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS, LeaveSend.CONTRACTS, HrWrites.CONTRACTS, HrRequests.CONTRACTS, NewFaces.CONTRACTS, FenceTimes.CONTRACTS)) {
            assertTrue(c in set)
        }
        for (c in listOf("43c4b34fe2cb", "0d1b73eaf3e8")) for (set in listOf(SheetReview.CONTRACTS, SignIn.KNOWN_CONTRACTS)) {
            assertTrue(c in set)
        }
    }

    @Test fun theAppHomeContractIsKnownEverywhere() {
        for (c in listOf("0a9857c26983", "fd05fb30087d")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
    }
}
