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

    @Test
    fun aDecimalIsReadWrittenAndRoundedDigitForDigit() {
        for ((text, shown) in listOf("12.50" to "12.50", "1e3" to "1000", "-0.00" to "0.00", "+7" to "7", ".5" to "0.5", "99999999999999999999999999999999999999999.99" to "99999999999999999999999999999999999999999.99")) {
            assertEquals(text, shown, text.decimalOrNull()!!.toPlainString())
        }
        for (bad in listOf("", " 1", "1 ", "1,000", "12.5.0", "NaN", "0x10", "-", "five")) assertEquals(bad, null, bad.decimalOrNull())
        for ((text, places, shown) in listOf(Triple("0.125", 2, "0.13"), Triple("-0.125", 2, "-0.13"), Triple("2.5", 0, "3"), Triple("-2.5", 0, "-3"), Triple("0.045", 2, "0.05"), Triple("9.995", 2, "10.00"))) {
            assertEquals(text, shown, BigDecimal(text).setScale(places, RoundingMode.HALF_UP).toPlainString())
        }
        assertEquals("100", BigDecimal("100.00").stripTrailingZeros().toPlainString())
        assertEquals("0.1", decimalOf(0.1).toPlainString())
        assertEquals("1.0", decimalOf(1.0).toPlainString())
        assertEquals("0.3", (BigDecimal("0.1").add(BigDecimal("0.2"))).toPlainString())
        assertEquals(0, DECIMAL_ONE.compareTo(BigDecimal("1.000")))
        assertEquals(0, DECIMAL_ZERO.signum())
    }

    @Test
    fun aHalfGoesUpwardsAndAnglesAreJavas() {
        for ((value, whole) in listOf(2.5 to 3L, -2.5 to -2L, 0.49999999999999994 to 0L, -0.5 to 0L, 359.5 to 360L, Double.NaN to 0L)) assertEquals("$value", whole, nearest(value))
        for (step in -3600..3600) {
            assertEquals(Math.toRadians(step / 10.0), radians(step / 10.0), 0.0)
            assertEquals(Math.toDegrees(step / 1000.0), degrees(step / 1000.0), 0.0)
        }
    }

    @Test
    fun aTextBecomesBytesAndBackAndDamagedOnesAreRefused() {
        assertEquals("_-8", base64Url(byteArrayOf(-1, -17)))
        assertEquals("/+8=", base64(byteArrayOf(-1, -17)))
        for (size in 0..100) {
            val bytes = ByteArray(size) { (it * 37 + size).toByte() }
            assertEquals(bytes.toList(), fromBase64(base64(bytes)).toList())
            assertEquals(bytes.toList(), fromBase64Url(base64Url(bytes)).toList())
        }
        assertEquals(listOf<Byte>(-1, -17), fromBase64("/+8").toList()) // the padding may be missing
        for (bad in listOf("/+8=\n", "_-8=", "/", "/+8==", "a b=")) assertThrows(bad, IllegalArgumentException::class.java) { fromBase64(bad) }
        for (bad in listOf("/+8", "_-8\n", "_", "_-8==")) assertThrows(bad, IllegalArgumentException::class.java) { fromBase64Url(bad) }
        assertEquals("a?", "a\u0915".asciiBytes().decodeToString())
        // A half letter pair and bytes that are no UTF-8, as Java's own calls give them.
        for (text in listOf("", "plain", "\u0c05\u0915 \uD83D\uDE00", "\uD83D", "\u0000")) assertEquals(text.toByteArray(Charsets.UTF_8).toList(), text.encodeToByteArray().toList())
        for (bytes in listOf(byteArrayOf(-1), byteArrayOf(-61), byteArrayOf(-32, -128, 65))) assertEquals(String(bytes, Charsets.UTF_8), bytes.decodeToString())
    }

    @Test
    fun aFormsValueIsWrittenAsJavaWritesIt() {
        assertEquals("a+b%2Bc%26d%3D%2F%7E*-._%E0%A4%95", formEncoded("a b+c&d=/~*-._\u0915"))
        assertEquals("a b+c&d=/~*-._\u0915", formDecoded("a+b%2Bc%26d%3D%2F%7E*-._%E0%A4%95"))
        for (bad in listOf("%", "%4", "%zz")) assertThrows(bad, IllegalArgumentException::class.java) { formDecoded(bad) }
    }

    @Test
    fun aWebAddressIsTakenApartStrictly() {
        val web = "https:"
        val uri = URI("$web//user@host.example.net:8443/a%20b?q=1#f")
        assertEquals(listOf("https", "user", "host.example.net", "host.example.net", "/a%20b"), listOf(uri.scheme, uri.rawUserInfo, uri.host, uri.rawAuthority.substringAfter('@').substringBefore(':'), uri.rawPath))
        for (noHost in listOf("$web//a_b.example.net/", "$web//a@b@c/", "$web/x")) assertEquals(noHost, null, runCatching { URI(noHost).host }.getOrNull())
        for (bad in listOf("$web//a b/", "$web//host/<", "$web//[::1/", "$web//host/\\")) assertThrows(bad, URISyntaxException::class.java) { URI(bad) }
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
    fun numbersAreKeptAsTheSameBytes() {
        val floats = floatArrayOf(1f, -0f, Float.MIN_VALUE, 0.1f)
        val bytes = ByteArray(16)
        putLittleEndian(floats, bytes)
        assertEquals(listOf(0, 0, 0x80, 0x3f, 0, 0, 0, 0x80, 1, 0, 0, 0, 0xcd, 0xcc, 0xcc, 0x3d), bytes.map { it.toInt() and 0xff })
        assertEquals(floats.map { it.toRawBits() }, littleEndianFloats(bytes).map { it.toRawBits() })
        val out = ByteArrayOutputStream()
        DataOutputStream(out).use { it.writeInt(258); it.writeLong(-2); it.writeBoolean(true); it.writeUTF("a\u0915") }
        assertEquals(listOf(0, 0, 1, 2, 255, 255, 255, 255, 255, 255, 255, 254, 1, 0, 4, 97, 0xe0, 0xa4, 0x95), out.toByteArray().map { it.toInt() and 0xff })
        assertThrows(IOException::class.java) { DataInputStream(ByteArrayInputStream(ByteArray(3))).readInt() }
    }

    @Test
    fun theDigestsAndCiphersGiveThePublishedAnswers() {
        fun hex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", sha256Hex("abc".encodeToByteArray())) // FIPS 180-2
        assertEquals("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", sha256Hex(ByteArray(0)))
        // RFC 5869, test case 3 (no salt) and its 42 bytes.
        assertEquals(
            hex("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8").toList(),
            hkdfSha256(ByteArray(22) { 0x0b }, ByteArray(0), ByteArray(0), 42).toList(),
        )
        // AES-256-GCM, the GCM specification's test case 14: a zero key, a zero nonce, 16 zero bytes, nothing bound in.
        val sealed = hex("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919")
        assertEquals(ByteArray(16).toList(), openAesGcm(ByteArray(32), ByteArray(12), ByteArray(0), sealed).toList())
        assertThrows(GeneralSecurityException::class.java) { openAesGcm(ByteArray(32), ByteArray(12), byteArrayOf(1), sealed) }
        assertThrows(GeneralSecurityException::class.java) { openAesGcm(ByteArray(32), ByteArray(12), ByteArray(0), sealed.also { it[0] = 0 }) }
        assertEquals(listOf(true, false, false), listOf(sameBytes(byteArrayOf(1), byteArrayOf(1)), sameBytes(byteArrayOf(1), byteArrayOf(2)), sameBytes(byteArrayOf(1), byteArrayOf(1, 1))))
    }
}
