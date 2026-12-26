package com.example.erp.core.platform

import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

/** Android's half of `platform` beside Java itself, and AES-GCM, which the iPhone's half does not have yet. */
class PlatformJvmTest {
    @Test
    fun aMomentIsJavas() {
        for (zone in listOf("Asia/Kolkata", "UTC", "Europe/London", "America/St_Johns", "Asia/Kathmandu")) {
            for (day in 0L..800L) {
                val ms = 1_790_000_000_123L + day * 43_201_777L
                val there = java.time.Instant.ofEpochMilli(ms).atZone(java.time.ZoneId.of(zone))
                assertEquals(DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(there.truncatedTo(ChronoUnit.SECONDS)), isoWithOffset(ms, ZoneId.of(zone)))
                assertEquals(there.toLocalDateTime(), dateTimeOf(ms, ZoneId.of(zone)))
            }
        }
        val a = parseDateTime("2026-02-28T23:30:00")
        // Read-back compares whole seconds, where both of Java's ways to count minutes agree.
        for (seconds in -7_300L..7_300L step 7) assertEquals(ChronoUnit.MINUTES.between(a, a.plusSeconds(seconds)), minutesBetween(a, a.plusSeconds(seconds)))
    }

    @Test
    fun anglesAreJavas() {
        for (step in -3600..3600) {
            assertEquals(Math.toRadians(step / 10.0), radians(step / 10.0), 0.0)
            assertEquals(Math.toDegrees(step / 1000.0), degrees(step / 1000.0), 0.0)
        }
    }

    @Test
    fun aDamagedTextIsReadAsJavaReadsIt() {
        // A half letter pair and bytes that are no UTF-8, as Java's own calls give them.
        for (text in listOf("", "plain", "\u0c05\u0915 \uD83D\uDE00", "\uD83D", "\u0000")) assertEquals(text.toByteArray(Charsets.UTF_8).toList(), text.encodeToByteArray().toList())
        for (bytes in listOf(byteArrayOf(-1), byteArrayOf(-61), byteArrayOf(-32, -128, 65))) assertEquals(String(bytes, Charsets.UTF_8), bytes.decodeToString())
    }

    @Test
    fun aNumberIsShownTheSameInEveryPhoneLanguage() {
        val before = java.util.Locale.getDefault()
        try {
            for (language in listOf("en-IN", "ar-EG", "de-DE", "tr-TR", "hi-IN-u-nu-deva")) {
                java.util.Locale.setDefault(java.util.Locale.forLanguageTag(language))
                assertEquals(language, "1.3", oneDecimal(1.25))
                assertEquals(language, String.format(java.util.Locale.ROOT, "%.1f", 1234.56), oneDecimal(1234.56))
                assertEquals(language, "1,234.50", twoDecimals(BigDecimal("1234.5")))
                assertEquals(language, "title", "TITLE".lowercase())
                assertEquals(language, "2026-12-05T10:00:00Z", isoUtc(1_796_464_800_000L))
                assertEquals(language, "05 09:07", timeForm("dd HH:mm").format(parseDateTime("2026-12-05T09:07:00")))
            }
        } finally {
            java.util.Locale.setDefault(before)
        }
    }

    @Test
    fun theCipherGivesThePublishedAnswer() {
        fun hex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
        // AES-256-GCM, the GCM specification's test case 14: a zero key, a zero nonce, 16 zero bytes, nothing bound in.
        val sealed = hex("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919")
        assertEquals(ByteArray(16).toList(), openAesGcm(ByteArray(32), ByteArray(12), ByteArray(0), sealed).toList())
        assertThrows(GeneralSecurityException::class.java) { openAesGcm(ByteArray(32), ByteArray(12), byteArrayOf(1), sealed) }
        assertThrows(GeneralSecurityException::class.java) { openAesGcm(ByteArray(32), ByteArray(12), ByteArray(0), sealed.also { it[0] = 0 }) }
    }
}
