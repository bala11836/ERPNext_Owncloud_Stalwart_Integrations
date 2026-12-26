package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

/** The rows of [CoreTest] about Java's language data, so they run on the JVM only (the iPhone's half never asks for a language). */
class CoreJvmTest {
    /** P363: "22-Dec-26" is the default, with fixed English three-letter months whatever the phone's language. */
    @Test
    fun p363_theDefaultDateIs22Dec26OnEveryPhone(): Unit = with(CoreTest()) {
        assertEquals("dd-MMM-yy", AppSettings.DEFAULTS.dateFormat)
        val before = java.util.Locale.getDefault()
        try {
            for (tag in listOf("en-IN", "en-GB", "hi-IN", "te-IN", "de-DE", "ar-EG")) {
                java.util.Locale.setDefault(java.util.Locale.forLanguageTag(tag))
                Format.use("no such format", "24h") // an unknown value: the default
                assertEquals(tag, "22-Dec-26", Format.date(java.time.LocalDate.of(2026, 12, 22)))
                Format.use("dd-MMM-yy", "24h")
                assertEquals(tag, "22-Dec-26", Format.date(java.time.LocalDate.of(2026, 12, 22)))
                assertEquals(tag, "01-Sep-26", Format.date(java.time.LocalDate.of(2026, 9, 1)))
                assertEquals("without the year", "01-Sep 08:57", Format.dayTime(java.time.LocalDateTime.of(2026, 9, 1, 8, 57)))
                Format.use("d MMM yyyy", "24h")
                assertEquals(tag, "1 Sep 2026", Format.date(java.time.LocalDate.of(2026, 9, 1)))
            }
        } finally {
            java.util.Locale.setDefault(before)
            Format.use("dd-MMM-yy", "24h")
        }
    }

    /** P363: the month names are the app's own list: British data says "Sept", German "Dez.". Fails without the list. */
    @Test
    fun p363_theMonthNamesNeverComeFromLanguageData(): Unit = with(CoreTest()) {
        val sept = java.time.LocalDate.of(2026, 9, 1)
        val dec = java.time.LocalDate.of(2026, 12, 22)
        for (locale in listOf(java.util.Locale.UK, java.util.Locale.GERMANY)) {
            assertEquals("$locale", "01-Sep-26", Format.pattern("dd-MMM-yy", locale).format(sept))
            assertEquals("$locale", "22-Dec-26", Format.pattern("dd-MMM-yy", locale).format(dec))
        }
        // Another year is written whole in a time too ("30 Dec 2025" kind of line).
        assertEquals("22-Dec-1926, 08:57", Format.dateTime(LocalDateTime.of(1926, 12, 22, 8, 57), LocalDateTime.of(2026, 12, 22, 9, 0)))
    }
}
