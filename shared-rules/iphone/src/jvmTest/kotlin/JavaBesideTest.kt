package com.example.erp.core.platform

import com.example.erp.core.Character
import com.example.erp.core.codePointCount
import com.example.erp.core.offsetByCodePoints
import java.time.ZoneOffset
import java.util.Locale as JavaLocale
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * The iPhone's half of `platform` is written again in Kotlin; here it stands beside the Java classes Android uses, over many made-up
 * values and damaged texts. Both must give the same answer, and refuse the same texts. Runs on the JVM, with the iPhone's half in it.
 */
class JavaBesideTest {
    private val any = java.util.Random(26)
    private fun <T> List<T>.one(): T = this[any.nextInt(size)]

    /** What [read] says about [text]: its answer, or only that it refused. */
    private fun said(read: () -> Any?): String = try {
        "" + read()
    } catch (e: Exception) {
        "refused"
    }

    /** [text] with one letter gone, twice or changed. */
    private fun damaged(text: String): String {
        val i = any.nextInt(text.length)
        return when (any.nextInt(3)) {
            0 -> text.removeRange(i, i + 1)
            1 -> text.substring(0, i) + text[i] + text.substring(i)
            else -> text.replaceRange(i, i + 1, "0123456789-+:.TZ eE/%?#@&= ,".toList().one().toString())
        }
    }

    private fun decimalText(): String {
        val digits = (0..any.nextInt(24)).map { '0' + any.nextInt(10) }.joinToString("")
        val at = any.nextInt(digits.length + 1)
        return listOf("", "-", "+").one() + digits.substring(0, at) + (if (at < digits.length || any.nextBoolean()) "." else "") + digits.substring(at) + listOf("", "", "", "e3", "E-7", "e+12").one()
    }

    @Test
    fun decimalsAreJavasDigitForDigit() {
        for (n in 0 until 20_000) {
            val a = decimalText()
            val b = decimalText()
            val (x, y) = BigDecimal(a) to BigDecimal(b)
            val (p, q) = java.math.BigDecimal(a) to java.math.BigDecimal(b)
            val places = any.nextInt(12) - 3
            val what = "$a $b $places"
            assertEquals(what, p.toString(), x.toString())
            assertEquals(what, p.toPlainString(), x.toPlainString())
            assertEquals(what, listOf(p.signum(), p.scale(), p.toLong(), p.toInt()), listOf(x.signum(), x.scale(), x.toLong(), x.toInt()))
            assertEquals(what, p.add(q).toString(), x.add(y).toString())
            assertEquals(what, p.subtract(q).toString(), x.subtract(y).toString())
            assertEquals(what, p.multiply(q).toString(), x.multiply(y).toString())
            assertEquals(what, listOf(p.negate().toString(), p.abs().toString()), listOf(x.negate().toString(), x.abs().toString()))
            assertEquals(what, p.compareTo(q), x.compareTo(y))
            assertEquals(what, p == q, x == y)
            assertEquals(what, p.stripTrailingZeros().toString(), x.stripTrailingZeros().toString())
            assertEquals(what, p.toBigInteger().toString(), x.toBigInteger().toPlainString())
            assertEquals(what, p.movePointLeft(places + 3).toString(), x.movePointLeft(places + 3).toString())
            for ((mine, javas) in listOf(RoundingMode.DOWN to java.math.RoundingMode.DOWN, RoundingMode.CEILING to java.math.RoundingMode.CEILING, RoundingMode.HALF_UP to java.math.RoundingMode.HALF_UP)) {
                assertEquals("$what $mine", p.setScale(places, javas).toString(), x.setScale(places, mine).toString())
            }
            assertEquals(what, said { p.setScale(places).toString() }, said { x.setScale(places).toString() })
            assertEquals(what, p.toDouble(), x.toDouble(), 0.0)
            assertEquals(what, String.format(JavaLocale.US, "%,.2f", p), twoDecimals(x))
        }
    }

    @Test
    fun aTextIsADecimalForBothOrForNeither() {
        for (n in 0 until 50_000) damaged(decimalText()).let { assertEquals(it, it.toBigDecimalOrNull()?.toString(), it.decimalOrNull()?.toString()) }
        for (text in listOf("", " ", "+", "-", ".", "1.", ".1", "1e", "e1", "1e+", "1e99999999999", "NaN", "0x1", "1_000", "--1", "1.2.3")) assertEquals(text, text.toBigDecimalOrNull()?.toString(), text.decimalOrNull()?.toString())
    }

    @Test
    fun aDoublesDigitsAreJavas() {
        for (n in 0 until 20_000) {
            val value = if (n % 100 == 0) Double.fromBits(any.nextLong() and (1L shl 62).inv()) else listOf(any.nextGaussian() * 1000, any.nextInt(100_000) / 100.0, any.nextInt(2000) / 20.0 - 50).one()
            assertEquals("$value", java.math.BigDecimal(value).toString(), BigDecimal(value).toString())
            assertEquals("$value", java.math.BigDecimal.valueOf(value).toString(), decimalOf(value).toString())
            assertEquals("$value", String.format(JavaLocale.ENGLISH, "%.1f", value), oneDecimal(value))
            assertEquals("$value", Math.round(value), nearest(value))
            assertEquals("$value", Math.toRadians(value), radians(value), 0.0)
            assertEquals("$value", Math.toDegrees(value), degrees(value), 0.0)
        }
        for (value in listOf(0.0, -0.0, 0.05, 0.25, -0.04, Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY)) {
            assertEquals("$value", String.format(JavaLocale.ENGLISH, "%.1f", value), oneDecimal(value))
            assertEquals("$value", Math.round(value), nearest(value))
        }
        for (value in listOf(0.49999999999999994, 2.5, -2.5, 1e300, -1e300, 4503599627370497.5)) assertEquals("$value", Math.round(value), nearest(value))
    }

    @Test
    fun daysAreCountedAndWrittenAsJavaDoes() {
        for (day in (-800_000L..800_000L step 37) + (20_000L..22_000L)) {
            val (mine, javas) = LocalDate.ofEpochDay(day) to java.time.LocalDate.ofEpochDay(day)
            assertEquals(javas.toString(), mine.toString())
            assertEquals(day, mine.toEpochDay())
            assertEquals(javas.lengthOfMonth(), mine.lengthOfMonth())
            assertEquals(java.time.YearMonth.from(javas).plusMonths(day % 50).toString(), YearMonth.from(mine).plusMonths(day % 50).toString())
        }
        assertEquals(java.time.LocalDate.MAX.toString(), LAST_DATE.toString())
        assertEquals(java.time.LocalDateTime.MAX.toString(), LAST_DATE_TIME.toString())
    }

    /** Each reader with a text it takes. */
    private val readers: List<Triple<String, (String) -> Any?, (String) -> Any?>> = listOf(
        Triple("2028-02-29", { parseDate(it) }, { java.time.LocalDate.parse(it) }),
        Triple("+12028-02-29", { parseDate(it) }, { java.time.LocalDate.parse(it) }),
        Triple("23:59:58.12", { parseTime(it) }, { java.time.LocalTime.parse(it) }),
        Triple("08:05", { parseTime(it) }, { java.time.LocalTime.parse(it) }),
        Triple("2026-12-05T10:00:30.123456", { parseDateTime(it) }, { java.time.LocalDateTime.parse(it) }),
        Triple("2026-12-05T10:00", { parseDateTime(it) }, { java.time.LocalDateTime.parse(it) }),
        Triple("2026-12-31T23:59:59.5Z", { parseInstant(it) }, { java.time.Instant.parse(it) }),
        Triple("2026-12-31T24:00:00Z", { parseInstant(it) }, { java.time.Instant.parse(it) }),
        Triple("2026-12-05T15:30:00.25+05:30", { parseOffsetTimeMs(it) }, { java.time.OffsetDateTime.parse(it).toInstant().toEpochMilli() }),
        Triple("2026-12-05T10:00Z", { parseOffsetTimeMs(it) }, { java.time.OffsetDateTime.parse(it).toInstant().toEpochMilli() }),
        Triple("Sat, 05 Dec 2026 10:00:00 GMT", { parseHttpDateMs(it) }, { java.time.ZonedDateTime.parse(it, java.time.format.DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() }),
        Triple("5 Dec 2026 10:00 +0530", { parseHttpDateMs(it) }, { java.time.ZonedDateTime.parse(it, java.time.format.DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() }),
        Triple("2027-02-28 10:00:00", { parseDateTime(it, timeForm("yyyy-MM-dd HH:mm:ss")) }, { java.time.LocalDateTime.parse(it, java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss", JavaLocale.ENGLISH)) }),
    )

    @Test
    fun aTimeIsReadOrRefusedAsJavaDoes() {
        for ((text, mine, javas) in readers) {
            assertEquals(text, said { javas(text) }, said { mine(text) })
            for (n in 0 until 20_000) {
                val bad = damaged(text).let { if (n % 3 == 0 && it.isNotEmpty()) damaged(it) else it }
                val answer = said { mine(bad) }
                // A server's date in a sloppy form (a year `026`) is taken by Java only: the iPhone's half is stricter there.
                if (answer != "refused" || " 2026 " !in text) assertEquals(bad, said { javas(bad) }, answer)
            }
        }
    }

    @Test
    fun aMomentStandsOnEveryClockAsInJava() {
        // Zones with clock changes, a change of half an hour, changes in the other half of the year, and a day that never was (Apia, 2011).
        for (name in listOf("Asia/Kolkata", "UTC", "Europe/London", "America/St_Johns", "Asia/Kathmandu", "Australia/Lord_Howe", "Pacific/Apia", "America/New_York")) {
            val (zone, javas) = ZoneId.of(name) to java.time.ZoneId.of(name)
            for (n in 0 until 6_000) {
                val ms = 1_262_304_000_000L + n * 104_729_333L
                val there = java.time.Instant.ofEpochMilli(ms).atZone(javas)
                assertEquals("$name $ms", there.toLocalDateTime().toString(), dateTimeOf(ms, zone).toString())
                assertEquals("$name $ms", java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(there.truncatedTo(java.time.temporal.ChronoUnit.SECONDS)), isoWithOffset(ms, zone))
            }
            // Every quarter of an hour of the wall clock around each change: the hour that is jumped over and the one that comes twice.
            var at = java.time.Instant.parse("2010-01-01T00:00:00Z")
            repeat(30) {
                val change = javas.rules.nextTransition(at) ?: return@repeat
                at = change.instant
                for (quarter in -12L..12L) {
                    val wall = change.dateTimeBefore.plusMinutes(15 * quarter)
                    assertEquals("$name $wall", wall.atZone(javas).toInstant().toString(), LocalDateTime.parse(wall.toString()).atZone(zone).toInstant().toString())
                }
            }
        }
    }

    @Test
    fun aTimeIsMovedAndCountedAsJavaDoes() {
        for (n in 0 until 20_000) {
            val a = java.time.LocalDateTime.ofEpochSecond(any.nextInt().toLong() * 2, any.nextInt(3) * 499_999_999, ZoneOffset.UTC)
            val b = a.plusSeconds(any.nextInt(400_000) - 200_000L).withNano(any.nextInt(2) * 7)
            val (x, y) = LocalDateTime.parse(a.toString()) to LocalDateTime.parse(b.toString())
            assertEquals(java.time.temporal.ChronoUnit.MINUTES.between(a.withNano(0), b.withNano(0)), minutesBetween(x.withNano(0), y.withNano(0)))
            assertEquals("$a $b", java.time.Duration.between(a, b).seconds, secondsBetween(x, y))
            assertEquals("$a $b", java.time.Duration.between(a, b).toMinutes(), minutesBetween(x, y))
            assertEquals("$a $b", java.time.Duration.between(a.toInstant(ZoneOffset.UTC), b.toInstant(ZoneOffset.UTC)).toMillis(), millisBetween(x.atZone(ZoneId.UTC).toInstant(), y.atZone(ZoneId.UTC).toInstant()))
            assertEquals(java.time.temporal.ChronoUnit.DAYS.between(a.toLocalDate(), b.toLocalDate()), daysBetween(x.toLocalDate(), y.toLocalDate()))
            assertEquals(a.toEpochSecond(ZoneOffset.UTC), x.wallSeconds())
            assertEquals(a.minusDays(3).plusHours(5).plusNanos(1_500_000_000).toString(), x.minusDays(3).plusHours(5).plusNanos(1_500_000_000).toString())
            assertEquals(a.compareTo(b).coerceIn(-1, 1), x.compareTo(y).coerceIn(-1, 1))
        }
    }

    @Test
    fun aTimeIsWrittenAsJavaWritesItInEnglish() {
        for (pattern in listOf("HH:mm", "h:mm a", "dd MMMM yyyy", "EEE d", "d MMMM", "MMMM yyyy", "yyyy-MM-dd HH:mm:ss", "dd-MM-yy", "d/MM/yyyy", "dd.MM.yyyy")) {
            val (mine, javas) = timeForm(pattern) to java.time.format.DateTimeFormatter.ofPattern(pattern, JavaLocale.ENGLISH)
            for (n in 0 until 500) {
                val at = java.time.LocalDateTime.of(2026, 1, 1, 0, 7, 9).plusMinutes(n * 1_111L)
                assertEquals(pattern, javas.format(at), mine.format(LocalDateTime.parse(at.toString())))
            }
        }
    }

    /** Java takes an address with a literal IPv6 host; the iPhone's half refuses it, which is stricter and meant. */
    @Test
    fun aWebAddressIsTakenApartOrRefusedAsJavaDoes() {
        val web = "https:"
        val whole = listOf(
            "$web//host.example.net/a/b?q=1#f", "$web//user@host.example.net:8443/a%20b?q=1", "$web//host.example.net", "$web//a_b.example.net/x", "$web//10.0.0.1:80/", "$web//1.2.3.256/",
            "$web//host.example.net:/", "$web//-a.example.net/", "$web//a-.example.net/", "$web//host.example.net./", "$web//@host.example.net/", "$web//a@b@c/", "$web/x", "$web///x", "mailto:a@example.net", "/a/b", "a/b?c", "?q", "#f", "",
            "//host.example.net/x", "$web//h\u00f6st.example.net/", "$web//host.example.net/\u00fc", "$web//host.example.net:99999999999/", "HTTPS://Host.Example.Net/",
        )
        fun parts(u: java.net.URI) = listOf(u.scheme, u.rawAuthority, u.rawUserInfo, u.host, u.port, u.rawPath, u.rawQuery, u.rawFragment, u.toString())
        fun parts(u: URI) = listOf(u.scheme, u.rawAuthority, u.rawUserInfo, u.host, u.port, u.rawPath, u.rawQuery, u.rawFragment, u.toString())
        fun beside(text: String) {
            if ('[' !in text) assertEquals(text, said { parts(java.net.URI(text)) }, said { parts(URI(text)) })
        }
        whole.forEach(::beside)
        for (text in whole.filter { it.isNotEmpty() }) repeat(5_000) { beside(damaged(text)) }
        val base = "$web//host.example.net/api/v3/flows/x/"
        for (link in listOf("", "y", "../y/", "./y", "/z", "?q=1", "#f", "//other.example.net/a", "$web//third.example.net/", "../../../../y", "a//b", "..", ".", "y/../z?q#f")) {
            assertEquals(link, said { java.net.URI(base).resolve(link) }, said { URI(base).resolve(link) })
        }
    }

    @Test
    fun textsAndBytesAreJavas() {
        for (n in 0 until 20_000) {
            val bytes = ByteArray(any.nextInt(40)).also(any::nextBytes)
            assertEquals(java.util.Base64.getEncoder().encodeToString(bytes), base64(bytes))
            assertEquals(java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(bytes), base64Url(bytes))
            if (bytes.isNotEmpty()) {
                val text = damaged(base64(bytes))
                assertEquals(text, said { java.util.Base64.getDecoder().decode(text).toList() }, said { fromBase64(text).toList() })
                assertEquals(text, said { java.util.Base64.getUrlDecoder().decode(text).toList() }, said { fromBase64Url(text).toList() })
            }
            val words = String(CharArray(any.nextInt(12)) { listOf('a', ' ', '%', '+', '&', '/', '\u00e9', '\u0915', '\ud83d', '\ude00', '\u0000').one() })
            assertEquals(java.net.URLEncoder.encode(words, "UTF-8"), formEncoded(words))
            // Java also takes `%+a` for a letter; the iPhone's half refuses it, which is stricter and meant.
            if ("%+" !in words) assertEquals(words, said { java.net.URLDecoder.decode(words, "UTF-8") }, said { formDecoded(words) })
            assertEquals(words, words.toByteArray(Charsets.US_ASCII).toList(), words.asciiBytes().toList())
            for (charset in listOf("UTF-8", "us-ascii", "ISO-8859-1", "windows-1252")) assertEquals(charset, String(bytes, java.nio.charset.Charset.forName(charset)), textOf(bytes, charsetNamed(charset)))
            val out = java.io.ByteArrayOutputStream().also { java.io.DataOutputStream(it).run { writeUTF(words); writeLong(n * -7L); writeDouble(n / 3.0); writeFloat(n / 7f); writeBoolean(n % 2 == 0) } }.toByteArray()
            assertArrayEquals(out, ByteArrayOutputStream().also { DataOutputStream(it).run { writeUTF(words); writeLong(n * -7L); writeDouble(n / 3.0); writeFloat(n / 7f); writeBoolean(n % 2 == 0) } }.toByteArray())
            assertEquals(words, DataInputStream(ByteArrayInputStream(out)).readUTF())
            assertEquals(words, (words as java.lang.String).codePointCount(0, words.length), words.codePointCount(0, words.length))
            assertEquals(words, (words as java.lang.String).offsetByCodePoints(0, words.codePointCount(0, words.length) / 2), words.offsetByCodePoints(0, words.codePointCount(0, words.length) / 2))
        }
    }

    @Test
    fun theDigestsStepsAreJavas() {
        for (n in 0 until 300) {
            val (a, b) = ByteArray(any.nextInt(130)).also(any::nextBytes) to ByteArray(any.nextInt(3)).also(any::nextBytes)
            assertEquals(java.security.MessageDigest.isEqual(a, b), sameBytes(a, b))
            assertEquals(true, sameBytes(a, a.copyOf()))
            assertEquals(java.security.MessageDigest.getInstance("SHA-256").digest(a).joinToString("") { "%02x".format(it) }, sha256Hex(a))
            val number = java.math.BigInteger(1, a)
            assertEquals(listOf(number.signum(), number.bitLength(), number.toByteArray().toList()), BigInteger(1, a).let { listOf(it.signum(), it.bitLength(), it.toByteArray().toList()) })
        }
    }

    /** Keys Java makes are on the curve, keys of two other curves and any two numbers are not (`PointTest` has the fixed cases). */
    @Test
    fun aKeyIsOnP256WhenJavasNumbersAre() {
        fun onIt(x: java.math.BigInteger, y: java.math.BigInteger) = onP256(ECPublicKey(BigInteger(1, x.toByteArray()), BigInteger(1, y.toByteArray())))
        fun point(curve: String) = java.security.KeyPairGenerator.getInstance("EC").run {
            initialize(java.security.spec.ECGenParameterSpec(curve))
            generateKeyPair().public as java.security.interfaces.ECPublicKey
        }
        val p = (point("secp256r1").params.curve.field as java.security.spec.ECFieldFp).p
        repeat(100) {
            val w = point("secp256r1").w
            val what = "${w.affineX} ${w.affineY}"
            assertEquals(what, true, onIt(w.affineX, w.affineY))
            assertEquals(what, true, onIt(w.affineX, p - w.affineY))
            assertEquals(what, false, onIt(w.affineX, w.affineY.flipBit(any.nextInt(256))))
            assertEquals(what, false, onIt(w.affineX.flipBit(any.nextInt(256)), w.affineY))
            assertEquals(what, false, onIt(w.affineX + p, w.affineY))
            assertEquals(what, false, onIt(java.math.BigInteger(256, any), java.math.BigInteger(256, any)))
        }
        for (other in listOf("secp384r1", "secp521r1")) repeat(5) { point(other).w.let { assertEquals("$other $it", false, onIt(it.affineX, it.affineY)) } }
    }

    /** Beyond U+FFFF: marks, invisible and private letters by Java's own number, everything else as one kind; newer letters than this Java knows are left out. */
    @Test
    fun theKindsOfRareLettersAreJavas() {
        for (cp in 0x10000..0x10ffff) {
            val javas = java.lang.Character.getType(cp)
            if (javas == 0 || cp == 0x1171e) continue // 1171E: a mark of another kind since a later Unicode than this Java's
            assertEquals(cp.toString(16), if (javas in listOf(6, 7, 8, 16, 18)) javas else 28, Character.getType(cp))
        }
        for (cp in 0..0xffff) {
            assertEquals(cp.toString(16), java.lang.Character.getType(cp), Character.getType(cp))
            assertEquals(cp.toString(16), java.lang.Character.isWhitespace(cp), Character.isWhitespace(cp))
            assertEquals(cp.toString(16), java.lang.Character.isSpaceChar(cp), Character.isSpaceChar(cp))
        }
    }
}
