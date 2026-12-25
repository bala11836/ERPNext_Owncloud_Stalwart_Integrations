package com.example.erp.core.platform

import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

/** The answers an iPhone's half of `platform` must give too: fixed texts, and Java itself beside them. */
class PlatformTest {
    private val india = ZoneId.of("Asia/Kolkata")

    @Test
    fun aMomentReadsTheSameInIndiaAndWhereTheClocksChange() {
        // Month end and leap day: 29 Feb 2028 18:29:59.999 UTC is still the 29th in India, one millisecond later 1 March.
        val end = java.time.Instant.parse("2028-02-29T18:29:59.999Z").toEpochMilli()
        assertEquals("2028-02-29T23:59:59+05:30", isoWithOffset(end, india))
        assertEquals("2028-03-01T00:00:00+05:30", isoWithOffset(end + 1, india))
        assertEquals("2028-02-29T18:29:59Z", isoUtc(end))
        assertEquals("1969-12-31T23:59:59Z", isoUtc(-1)) // before 1970: cut down, never towards zero
        assertEquals(dateOf(2028, 2, 29), dateTimeOf(end, india).toLocalDate())
        for (zone in listOf("Asia/Kolkata", "UTC", "Europe/London", "America/St_Johns", "Asia/Kathmandu")) {
            for (day in 0L..800L) {
                val ms = 1_790_000_000_123L + day * 43_201_777L
                val there = java.time.Instant.ofEpochMilli(ms).atZone(java.time.ZoneId.of(zone))
                assertEquals(DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(there.truncatedTo(ChronoUnit.SECONDS)), isoWithOffset(ms, ZoneId.of(zone)))
                assertEquals(there.toLocalDateTime(), dateTimeOf(ms, ZoneId.of(zone)))
            }
        }
    }

    @Test
    fun aDateThatDoesNotExistIsRefused() {
        assertEquals(dateOf(2028, 2, 29), parseDate("2028-02-29"))
        for (bad in listOf("2027-02-29", "2027-04-31", "2027-13-01", "27-01-01", "", "2027-1-1")) assertThrows(bad, DateTimeParseException::class.java) { parseDate(bad) }
        for (bad in listOf("24:00:01", "8:00", "")) assertThrows(bad, DateTimeParseException::class.java) { parseTime(bad) }
        assertThrows(DateTimeParseException::class.java) { parseDateTime("2026-12-05 10:00:00") }
        assertThrows(DateTimeParseException::class.java) { parseInstant("2026-12-05T10:00:00") }
        assertThrows(ArithmeticException::class.java) { parseOffsetTimeMs("+999999999-12-31T23:59:59Z") }
    }

    @Test
    fun theServersFormsAreRead() {
        val ten = OffsetDateTime.parse("2026-12-05T10:00:00Z").toInstant().toEpochMilli()
        assertEquals(ten, parseOffsetTimeMs("2026-12-05T15:30:00+05:30"))
        assertEquals(ten, parseHttpDateMs("Sat, 05 Dec 2026 10:00:00 GMT"))
        assertEquals(dateTimeOf(ten, india), parseHttpDate("Sat, 05 Dec 2026 10:00:00 GMT", india))
        assertEquals(parseDateTime("2026-12-05T15:30:00"), parseDateTime("2026-12-05 15:30:00", timeForm("yyyy-MM-dd HH:mm:ss")))
    }

    @Test
    fun whatLiesBetweenIsCountedTowardsZero() {
        val a = parseDateTime("2026-02-28T23:30:00")
        for (seconds in -7_300L..7_300L step 7) {
            val b = a.plusSeconds(seconds)
            assertEquals(seconds, secondsBetween(a, b))
            // Read-back compares whole seconds, where both of Java's ways to count minutes agree.
            assertEquals(ChronoUnit.MINUTES.between(a, b), minutesBetween(a, b))
        }
        assertEquals(1, daysBetween(dateOf(2027, 2, 28), dateOf(2027, 3, 1)))
        assertEquals(2, daysBetween(dateOf(2028, 2, 28), dateOf(2028, 3, 1)))
        assertEquals(-366, daysBetween(dateOf(2029, 1, 1), dateOf(2028, 1, 1)))
    }
}
