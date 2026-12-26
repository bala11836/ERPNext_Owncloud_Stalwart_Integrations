package com.example.erp.core.platform

import kotlin.io.encoding.Base64
import kotlin.math.abs

// The iPhone's half of `core/platform/Text.kt`.

/** Only English is ever written; the phone's language is never asked. */
class Locale private constructor() {
    internal companion object {
        val ENGLISH = Locale()
    }
}

val ENGLISH: Locale = Locale.ENGLISH

/** The letters a kept text is written in, with the way to read them. */
class Charset internal constructor(private val name: String, internal val read: (ByteArray) -> String) {
    fun name(): String = name
    override fun equals(other: Any?): Boolean = other is Charset && name == other.name
    override fun hashCode(): Int = name.hashCode()
    override fun toString(): String = name
}

val UTF_8: Charset = Charset("UTF-8") { it.decodeToString() }
private val ASCII = Charset("US-ASCII") { bytes -> eachByte(bytes) { if (it < 0x80) it.toChar() else '\uFFFD' } }
private val LATIN = Charset("ISO-8859-1") { bytes -> eachByte(bytes) { it.toChar() } }

/** 0x80 to 0x9F of windows-1252; everything else is as in ISO-8859-1. */
private const val WINDOWS_HIGH = "\u20AC\uFFFD\u201A\u0192\u201E\u2026\u2020\u2021\u02C6\u2030\u0160\u2039\u0152\uFFFD\u017D\uFFFD\uFFFD\u2018\u2019\u201C\u201D\u2022\u2013\u2014\u02DC\u2122\u0161\u203A\u0153\uFFFD\u017E\u0178"
private val WINDOWS = Charset("windows-1252") { bytes -> eachByte(bytes) { if (it in 0x80..0x9f) WINDOWS_HIGH[it - 0x80] else it.toChar() } }
private val CHARSETS = mapOf(
    "utf-8" to UTF_8, "utf8" to UTF_8, "us-ascii" to ASCII, "ascii" to ASCII,
    "iso-8859-1" to LATIN, "iso8859-1" to LATIN, "latin1" to LATIN, "windows-1252" to WINDOWS, "cp1252" to WINDOWS,
)

private inline fun eachByte(bytes: ByteArray, letter: (Int) -> Char): String = CharArray(bytes.size) { letter(bytes[it].toInt() and 0xff) }.concatToString()

/** An [IllegalArgumentException] for a name that is none, or that this phone does not know: the four above are known here. */
fun charsetNamed(name: String): Charset = CHARSETS[name.lowercase()] ?: throw IllegalArgumentException("Unknown charset")

/** [bytes] read as [charset]; what does not fit it becomes the replacement letter. */
fun textOf(bytes: ByteArray, charset: Charset): String = charset.read(bytes)

/** One byte per letter; a letter outside ASCII becomes `?` (a pair for one letter: one `?`). */
fun String.asciiBytes(): ByteArray {
    val out = ByteArrayOutputStream(length)
    forEachIndexed { i, c -> if (!(c.isLowSurrogate() && i > 0 && this[i - 1].isHighSurrogate())) out.write(if (c.code < 0x80) c.code else '?'.code) }
    return out.toByteArray()
}

private const val STANDARD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
private const val FOR_URLS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"

/** Standard Base64 with padding. */
fun base64(bytes: ByteArray): String = Base64.Default.encode(bytes)

/** An [IllegalArgumentException] for anything but standard Base64, also for a line break in it; the padding may be missing. */
fun fromBase64(text: String): ByteArray = decoded(text, STANDARD)

private val WITHOUT_PADDING = Base64.UrlSafe.withPadding(Base64.PaddingOption.ABSENT)

/** Base64 for web addresses (`-` and `_`), without padding. */
fun base64Url(bytes: ByteArray): String = WITHOUT_PADDING.encode(bytes)

/** An [IllegalArgumentException] for anything but Base64 for web addresses; the padding may be missing. */
fun fromBase64Url(text: String): ByteArray = decoded(text, FOR_URLS)

/** Java's rules, not Kotlin's stricter ones, so both phones take and refuse the same texts: bits left over at the end are not looked at. */
private fun decoded(text: String, letters: String): ByteArray {
    val body = text.trimEnd('=')
    val padding = text.length - body.length
    val whole = body.length % 4
    require(whole != 1 && (padding == 0 || (whole != 0 && whole + padding == 4))) { "Not Base64" }
    val out = ByteArray(body.length / 4 * 3 + if (whole == 0) 0 else whole - 1)
    var bits = 0
    var n = 0
    body.forEachIndexed { i, c ->
        val value = letters.indexOf(c)
        require(value >= 0) { "Not Base64" }
        bits = (bits shl 6) or value
        if (i % 4 != 0) out[n++] = (bits shr (6 - 2 * (i % 4))).toByte()
    }
    return out
}

/** A half letter pair becomes `?`, as in Java's own bytes. */
private fun utf8(text: String): ByteArray {
    val whole = StringBuilder(text.length)
    text.forEachIndexed { i, c ->
        val paired = (c.isHighSurrogate() && text.getOrNull(i + 1)?.isLowSurrogate() == true) || (c.isLowSurrogate() && text.getOrNull(i - 1)?.isHighSurrogate() == true)
        whole.append(if (c.isSurrogate() && !paired) '?' else c)
    }
    return whole.toString().encodeToByteArray()
}

/** A form's value: a space becomes `+`, everything but letters, digits and `.-*_` becomes `%XX` of its UTF-8 bytes. */
fun formEncoded(value: String): String = buildString {
    for (b in utf8(value)) {
        val c = (b.toInt() and 0xff).toChar()
        when {
            c == ' ' -> append('+')
            c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' || c in ".-*_" -> append(c)
            else -> append('%').append(c.code.toString(16).uppercase().padStart(2, '0'))
        }
    }
}

/** The reverse of [formEncoded]; an [IllegalArgumentException] for a broken `%XX`. */
fun formDecoded(text: String): String = buildString {
    var i = 0
    while (i < text.length) {
        if (text[i] != '%') {
            append(if (text[i] == '+') ' ' else text[i])
            i++
            continue
        }
        val bytes = ByteArrayOutputStream()
        while (i < text.length && text[i] == '%') {
            require(i + 2 < text.length && text[i + 1].isHex() && text[i + 2].isHex()) { "A broken %XX" }
            bytes.write(text.substring(i + 1, i + 3).toInt(16))
            i += 3
        }
        append(bytes.toByteArray().decodeToString())
    }
}

internal fun Char.isHex() = this in '0'..'9' || this in 'a'..'f' || this in 'A'..'F'

/** `12.5`: one decimal and a point, a half away from zero. */
fun oneDecimal(value: Double): String = rounded(value, 1)

/** `1,234.50`: two decimals, a comma for each thousand. */
fun twoDecimals(value: BigDecimal): String {
    val plain = value.halfUp(2)
    val whole = plain.removePrefix("-").substringBefore('.')
    val grouped = whole.reversed().chunked(3).joinToString(",").reversed()
    return (if (plain.startsWith("-")) "-" else "") + grouped + "." + plain.substringAfter('.')
}

private fun BigDecimal.halfUp(places: Int): String = setScale(places, RoundingMode.HALF_UP).toPlainString()

private fun rounded(value: Double, places: Int): String = when {
    value.isNaN() -> "NaN"
    value.isInfinite() -> if (value > 0) "Infinity" else "-Infinity"
    // The sign of a small number stays when its digits round away, as Java writes it (-0.0).
    else -> (if (value < 0 || 1 / value < 0) "-" else "") + decimalOf(abs(value)).halfUp(places)
}
