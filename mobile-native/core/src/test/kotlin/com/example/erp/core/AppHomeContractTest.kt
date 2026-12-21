package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d (additive): every feature treats both as known; so P313's 490ec160f0ec (20 Dec 2026) and b1d0ba18307e (21 Dec 2026, on the owner's main 08b55513) and 72a591ce189d (21 Dec 2026, on the owner's main a08b3f49 with #430; additive). */
class AppHomeContractTest {
    // P315 reports e48a71ca195e (on the owner's main a64b2fc5), 43c4b34fe2cb (on 399fd2dd) 0d1b73eaf3e8 (with `site`, on 08b55513) e793d4c20318 (merged with 8bcfa2bb, #447 + #452) 670cb2b9816b (the #457 review's docstring) and af5aaa1d110a (merged with 6e64c2fc, #460), additive: also known everywhere, and by face registration and site times.
    @Test fun theOneStepSheetContractIsKnownEverywhere() {
        for (c in listOf("e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a")) for (set in listOf(SignIn.KNOWN_CONTRACTS, AdminPhone.ADMIN_CONTRACTS, BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS, LeaveSend.CONTRACTS, HrWrites.CONTRACTS, HrRequests.CONTRACTS, NewFaces.CONTRACTS, FenceTimes.CONTRACTS)) {
            assertTrue(c in set)
        }
        for (c in listOf("0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a")) for (set in listOf(SheetReview.CONTRACTS, SignIn.KNOWN_CONTRACTS)) {
            assertTrue(c in set)
        }
    }

    @Test fun theAppHomeContractIsKnownEverywhere() {
        // P302 (#430): 2d87382645f9, the corner points on that main; fe2180b24980 on the owner's main 399fd2dd; and 1311a1388d16 with the crossing sentence on e91e0b61; 6798e23f5201 and b931936690b6, P316 merged with the owner's mains 02b4f654 and 8bcfa2bb; a merge that drops one from a set fails here.
        for (c in listOf("0a9857c26983", "fd05fb30087d", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "af5aaa1d110a")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue("2d87382645f9" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("fe2180b24980" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1311a1388d16" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("6798e23f5201" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("72a591ce189d" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("b931936690b6" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("e793d4c20318" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("670cb2b9816b" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("af5aaa1d110a" in BoundaryWalk.CORNER_CONTRACTS)
        // The servers that take `cause` with Reject (P316), and the merge with P315.
        for (c in listOf("6798e23f5201", "b931936690b6", "af5aaa1d110a")) assertTrue(c in Exceptions.CAUSE_CONTRACTS)
        // The sets that start later (from fe2180b24980): new faces, fence times and HR requests keep every value since
        // (2d87382645f9 was never theirs), P315's merged values included.
        for (c in listOf("fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a")) {
            assertTrue(c in NewFaces.CONTRACTS)
            assertTrue(c in FenceTimes.CONTRACTS)
            assertTrue(c in HrRequests.CONTRACTS)
        }
    }
}
