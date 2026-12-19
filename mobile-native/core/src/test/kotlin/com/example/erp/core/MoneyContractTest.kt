package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** #361 (P238) merged with the owner's main 462bbf62 reports 04853b047267 (additive): every feature treats it as known. */
class MoneyContractTest {
    @Test fun theMoneyMergeContractIsKnownEverywhere() {
        val c = "04853b047267"
        assertTrue(c in SignIn.KNOWN_CONTRACTS)
        assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
        assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
        assertTrue(c in Zones.ZONE_CONTRACTS)
        assertTrue(c in LeaveSend.CONTRACTS)
        assertTrue(c in HrWrites.CONTRACTS)
    }
}
