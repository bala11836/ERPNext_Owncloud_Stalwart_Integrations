package com.example.erp.core

// Letters beyond U+FFFF are two places of a text; these are Java's names for reading them, which the shared rules use.

internal fun String.codePointAt(i: Int): Int =
    if (this[i].isHighSurrogate() && i + 1 < length && this[i + 1].isLowSurrogate()) paired(this[i], this[i + 1]) else this[i].code

internal fun CharSequence.codePointBefore(i: Int): Int =
    if (this[i - 1].isLowSurrogate() && i > 1 && this[i - 2].isHighSurrogate()) paired(this[i - 2], this[i - 1]) else this[i - 1].code

private fun paired(high: Char, low: Char): Int = 0x10000 + ((high.code - 0xd800) shl 10) + (low.code - 0xdc00)

/** All its letters by their numbers. */
internal fun String.letterNumbers(): List<Int> = buildList {
    var i = 0
    while (i < this@letterNumbers.length) add(this@letterNumbers.codePointAt(i).also { i += Character.charCount(it) })
}

internal fun String.codePointCount(from: Int, to: Int): Int = substring(from, to).letterNumbers().size

/** The place [count] letters after [from] ([count] is never below zero in the rules). */
internal fun String.offsetByCodePoints(from: Int, count: Int): Int {
    require(count >= 0) { "only forwards" }
    var i = from
    repeat(count) {
        if (i >= length) throw IndexOutOfBoundsException("beyond the text")
        i += Character.charCount(codePointAt(i))
    }
    return i
}

/** Java's kinds of letters, by Java's numbers. */
internal object Character {
    const val UNASSIGNED: Byte = 0
    const val NON_SPACING_MARK: Byte = 6
    const val ENCLOSING_MARK: Byte = 7
    const val COMBINING_SPACING_MARK: Byte = 8
    const val SPACE_SEPARATOR: Byte = 12
    const val LINE_SEPARATOR: Byte = 13
    const val PARAGRAPH_SEPARATOR: Byte = 14
    const val CONTROL: Byte = 15
    const val FORMAT: Byte = 16
    const val PRIVATE_USE: Byte = 18
    const val SURROGATE: Byte = 19
    const val OTHER_SYMBOL: Byte = 28

    /** In Java's order; no kind has the number 17. */
    private val KINDS = "Cn Lu Ll Lt Lm Lo Mn Me Mc Nd Nl No Zs Zl Zp Cc Cf -- Co Cs Pd Ps Pe Pc Po Sm Sc Sk So Pi Pf".split(' ').withIndex().associate { (i, code) -> code to i }

    /** Beyond U+FFFF, where Kotlin has no kinds, every letter, number and sign that can be seen is [OTHER_SYMBOL]. */
    fun getType(cp: Int): Int = if (cp <= 0xffff) KINDS.getValue(cp.toChar().category.code) else HighKinds.of(cp)
    fun getType(c: Char): Int = getType(c.code)

    fun isSpaceChar(cp: Int): Boolean = getType(cp).let { it == SPACE_SEPARATOR.toInt() || it == LINE_SEPARATOR.toInt() || it == PARAGRAPH_SEPARATOR.toInt() }
    fun isWhitespace(cp: Int): Boolean = cp in 0x9..0xd || cp in 0x1c..0x1f || (isSpaceChar(cp) && cp != 0xa0 && cp != 0x2007 && cp != 0x202f)
    fun isISOControl(c: Char): Boolean = c.code <= 0x1f || c.code in 0x7f..0x9f
    fun isHighSurrogate(c: Char): Boolean = c.isHighSurrogate()
    fun isValidCodePoint(cp: Int): Boolean = cp in 0..0x10ffff
    fun charCount(cp: Int): Int = if (cp >= 0x10000) 2 else 1
    fun toChars(cp: Int): CharArray = if (cp < 0x10000) charArrayOf(cp.toChar()) else charArrayOf((0xd800 + ((cp - 0x10000) shr 10)).toChar(), (0xdc00 + ((cp - 0x10000) and 0x3ff)).toChar())
}
