package com.example.erp.core

import org.junit.Assert.assertArrayEquals
import org.junit.Test

/** Reads a file with Java, so it does not run for the iPhone. */
class AuthFlowJvmTest {
    @Test
    fun fl21_thePageOfTheTestsIsTheFileByteForByte() =
        assertArrayEquals(java.io.File("src/test/resources/consent-page.html").readBytes(), CONSENT_PAGE.toByteArray(Charsets.UTF_8))
}
