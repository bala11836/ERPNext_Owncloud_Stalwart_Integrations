package com.example.erp.core

import org.junit.Assert.assertFalse
import org.junit.Test

/** The check of [FaceQueueTest] that reads a class's fields, which only the JVM can do. */
class FaceQueueJvmTest {
    @Test
    fun q7_theRulesNeverKeepThePhotosAddress() {
        // Nothing in the rules reads or keeps the photo's address: only whether there is one.
        assertFalse(QueuedCapture::class.java.declaredFields.any { it.name.contains("photo", ignoreCase = true) && it.type == String::class.java })
    }
}
