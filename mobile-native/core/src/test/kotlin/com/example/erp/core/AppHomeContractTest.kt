package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d, P310 45c1662f4a50 (additive) and P310 merged with the owner's mains 6fb98e0d2abf, 274a0b14753c and 3318ed07602a: every feature treats them as known, and so do P313's 490ec160f0ec, b1d0ba18307e and 72a591ce189d (additive). */
class AppHomeContractTest {
    @Test fun theAppHomeContractIsKnownEverywhere() {
        // P302 (#430): 2d87382645f9, the corner points on that main; fe2180b24980 on the owner's main 399fd2dd; and 1311a1388d16 with the crossing sentence on e91e0b61; 6798e23f5201 and b931936690b6, P316 merged with the owner's mains 02b4f654 and 8bcfa2bb; 6dbc54010b83 and 21970997e75f, P298 on P302, and 3140ae79b584, P298 merged with the owner's main 6e7fe5b7, and 18bc581c5304 with the map download's headers, 5612f99a564c with the upload only from the private side; a merge that drops one from a set fails here.
        for (c in listOf("0a9857c26983", "fd05fb30087d", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "2d87382645f9", "fe2180b24980", "1311a1388d16", "1c7fd88a7909", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "bfb2db5c9d8d", "6798e23f5201", "b931936690b6", "dc89fc661a31", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue(NewFaces.server("6fb98e0d2abf")) // P290's list is on the merged main
        assertTrue("6fb98e0d2abf" in NewFaces.CONTRACTS)
        assertTrue(NewFaces.server("274a0b14753c") && FenceTimes.server("274a0b14753c"))
        assertTrue(NewFaces.server("3318ed07602a") && FenceTimes.server("3318ed07602a") && HrRequests.server("3318ed07602a")) // and #391's HR requests on 399fd2dd // P290's list and P288's fence calls are on 83b6feab
        assertTrue("2d87382645f9" in BoundaryWalk.CORNER_CONTRACTS)
        // P298 on P302: 6dbc54010b83 carries the corner points too.
        assertTrue("6dbc54010b83" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("21970997e75f" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("fe2180b24980" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1311a1388d16" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1c7fd88a7909" in BoundaryWalk.CORNER_CONTRACTS) // P310 merged with the owner's main e72aa193
        assertTrue(NewFaces.server("1c7fd88a7909") && FenceTimes.server("1c7fd88a7909") && HrRequests.server("1c7fd88a7909"))
        assertTrue("1c7fd88a7909" in NewFaces.CONTRACTS && "1c7fd88a7909" in FenceTimes.CONTRACTS && "1c7fd88a7909" in HrRequests.CONTRACTS)
        assertTrue("72a591ce189d" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("bfb2db5c9d8d" in BoundaryWalk.CORNER_CONTRACTS) // P310 merged with the owner's main 8bcfa2bb
        assertTrue(NewFaces.server("bfb2db5c9d8d") && FenceTimes.server("bfb2db5c9d8d") && HrRequests.server("bfb2db5c9d8d"))
        assertTrue("bfb2db5c9d8d" in NewFaces.CONTRACTS && "bfb2db5c9d8d" in FenceTimes.CONTRACTS && "bfb2db5c9d8d" in HrRequests.CONTRACTS)
        assertTrue("6798e23f5201" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("b931936690b6" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("6798e23f5201" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("b931936690b6" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("3140ae79b584" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("3140ae79b584" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("18bc581c5304" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("18bc581c5304" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("5612f99a564c" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("5612f99a564c" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("dc89fc661a31" in BoundaryWalk.CORNER_CONTRACTS && "dc89fc661a31" in Exceptions.CAUSE_CONTRACTS) // P310 merged with the owner's main 6e64c2fc
        assertTrue(NewFaces.server("dc89fc661a31") && FenceTimes.server("dc89fc661a31") && HrRequests.server("dc89fc661a31"))
        assertTrue("95a2582b83b6" in BoundaryWalk.CORNER_CONTRACTS && "95a2582b83b6" in Exceptions.CAUSE_CONTRACTS) // P298 merged with the owner's main 9fdbc5a1
        assertTrue("29eb5338091d" in BoundaryWalk.CORNER_CONTRACTS && "29eb5338091d" in Exceptions.CAUSE_CONTRACTS) // P298: the drawing's corner cap before the request log
        assertTrue("b71032abb88e" in BoundaryWalk.CORNER_CONTRACTS && "b71032abb88e" in Exceptions.CAUSE_CONTRACTS) // P298: a non-list drawing refused before the request log
        // The sets that start later (from fe2180b24980): new faces, fence times and HR requests keep every value since.
        for (c in listOf("fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "dc89fc661a31", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e")) {
            assertTrue(c in NewFaces.CONTRACTS)
            assertTrue(c in FenceTimes.CONTRACTS)
            assertTrue(c in HrRequests.CONTRACTS)
        }
    }
}
