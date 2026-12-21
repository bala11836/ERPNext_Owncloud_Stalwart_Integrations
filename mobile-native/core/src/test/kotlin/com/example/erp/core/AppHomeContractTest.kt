package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d (additive): every feature treats both as known; so P313's 490ec160f0ec (20 Dec 2026) and b1d0ba18307e (21 Dec 2026, on the owner's main 08b55513) and 72a591ce189d (21 Dec 2026, on the owner's main a08b3f49 with #430; additive). */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        // P302 (#430): 2d87382645f9, the corner points on that main; fe2180b24980 on the owner's main 399fd2dd; and 1311a1388d16 with the crossing sentence on e91e0b61; 6798e23f5201 and b931936690b6, P316 merged with the owner's mains 02b4f654 and 8bcfa2bb; 6dbc54010b83 and 21970997e75f, P298 on P302, and 3140ae79b584, P298 merged with the owner's main 6e7fe5b7, and 18bc581c5304 with the map download's headers, 5612f99a564c with the upload only from the private side; a merge that drops one from a set fails here.
        for (c in listOf("0a9857c26983", "fd05fb30087d", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue("2d87382645f9" in BoundaryWalk.CORNER_CONTRACTS)
        // P298 on P302: 6dbc54010b83 carries the corner points too.
        assertTrue("6dbc54010b83" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("21970997e75f" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("fe2180b24980" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1311a1388d16" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("6798e23f5201" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("72a591ce189d" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("b931936690b6" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("6798e23f5201" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("b931936690b6" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("3140ae79b584" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("3140ae79b584" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("18bc581c5304" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("18bc581c5304" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("5612f99a564c" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("5612f99a564c" in Exceptions.CAUSE_CONTRACTS)
        // The sets that start later (from fe2180b24980): new faces, fence times and HR requests keep every value since.
        for (c in listOf("fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "3140ae79b584", "18bc581c5304", "5612f99a564c")) {
            assertTrue(c in NewFaces.CONTRACTS)
            assertTrue(c in FenceTimes.CONTRACTS)
            assertTrue(c in HrRequests.CONTRACTS)
        }
    }
}
