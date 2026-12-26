package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/** The check of [AppSettingsTest] that reads its list of tests, which only the JVM can do. */
class AppSettingsJvmTest {
    /** Each setting by its server name: B38 has three, and each needs its own test. */
    @Test
    fun everySettingHasItsOwnTest(): Unit = with(AppSettingsTest()) {
        val tested = AppSettingsTest::class.java.declaredMethods.map { it.name }.toSet()
        for (setting in AppSettings.ALL) {
            val name = setting.register.lowercase() + setting.key.split('_').joinToString("") { part -> part.replaceFirstChar { it.uppercaseChar() } }
            assertTrue("no test $name", name in tested)
        }
    }
}
