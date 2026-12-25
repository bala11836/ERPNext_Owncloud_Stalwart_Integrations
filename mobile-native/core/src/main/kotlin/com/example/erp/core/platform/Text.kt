package com.example.erp.core.platform

import java.net.URLDecoder
import java.net.URLEncoder
import java.util.Base64

// Texts as bytes, Base64, web addresses and numbers written for reading: the one place in the rules that names `java.net`,
// `java.util.Base64`, `Locale` and `Charset` (docs/kmp-core-map.md).

/** Only for the forms whose words are always English; upper and lower case never follow the phone's language. */
typealias Locale = java.util.Locale

val ENGLISH: Locale = Locale.ENGLISH

/**
 * A web address, taken apart strictly (RFC 2396). Sign-in, chat and the private network decide by its host, so an iPhone's
 * half must refuse every address this one refuses.
 */
typealias URI = java.net.URI
typealias URISyntaxException = java.net.URISyntaxException

typealias Charset = java.nio.charset.Charset

val UTF_8: Charset = Charsets.UTF_8

/** An [IllegalArgumentException] for a name that is none, or that this phone does not know. */
fun charsetNamed(name: String): Charset = Charset.forName(name)

/** [bytes] read as [charset]; what does not fit it becomes the replacement letter. */
fun textOf(bytes: ByteArray, charset: Charset): String = String(bytes, charset)

/** One byte per letter; a letter outside ASCII becomes `?`. */
fun String.asciiBytes(): ByteArray = toByteArray(Charsets.US_ASCII)

/** Standard Base64 with padding. */
fun base64(bytes: ByteArray): String = Base64.getEncoder().encodeToString(bytes)

/** An [IllegalArgumentException] for anything but standard Base64, also for a line break in it; the padding may be missing. */
fun fromBase64(text: String): ByteArray = Base64.getDecoder().decode(text)

private val URL_ENCODER = Base64.getUrlEncoder().withoutPadding()

/** Base64 for web addresses (`-` and `_`), without padding. */
fun base64Url(bytes: ByteArray): String = URL_ENCODER.encodeToString(bytes)

/** An [IllegalArgumentException] for anything but Base64 for web addresses; the padding may be missing. */
fun fromBase64Url(text: String): ByteArray = Base64.getUrlDecoder().decode(text)

/** A form's value: a space becomes `+`, everything but letters, digits and `.-*_` becomes `%XX` of its UTF-8 bytes. */
fun formEncoded(value: String): String = URLEncoder.encode(value, "UTF-8")

/** The reverse of [formEncoded]; an [IllegalArgumentException] for a broken `%XX`. */
fun formDecoded(text: String): String = URLDecoder.decode(text, "UTF-8")

/** A new random UUID in its usual written form. */
fun newUuid(): String = java.util.UUID.randomUUID().toString()

/** `12.5`: one decimal and a point, a half away from zero. */
fun oneDecimal(value: Double): String = String.format(ENGLISH, "%.1f", value)

/** `1,234.50`: two decimals, a comma for each thousand. */
fun twoDecimals(value: BigDecimal): String = String.format(Locale.US, "%,.2f", value)
