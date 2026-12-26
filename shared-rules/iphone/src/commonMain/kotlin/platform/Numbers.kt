package com.example.erp.core.platform

import kotlin.math.PI
import kotlin.math.floor

// The iPhone's half of `core/platform/Numbers.kt`: Java's exact decimals written again in plain Kotlin, digit for digit
// (`JavaBesideTest` compares them with Java's own). Money is never a floating-point number.

/** Only the ways the rules round. */
enum class RoundingMode { DOWN, CEILING, HALF_UP }

/** [digits] without leading zeros ("0" for zero), times ten to the power of minus [scale]. */
// ponytail: digits as text and schoolbook sums, quick enough for amounts of a few dozen digits; whole-number limbs if it ever shows in a profile.
class BigDecimal private constructor(private val negative: Boolean, private val digits: String, private val scale: Int) : Number(), Comparable<BigDecimal> {
    private constructor(other: BigDecimal) : this(other.negative, other.digits, other.scale)

    /** Java's own grammar (`-12.50`, `.5`, `1e3`) with the digits 0 to 9; a [NumberFormatException] for anything else. */
    constructor(text: String) : this(read(text))
    constructor(value: Int) : this(read(value.toString()))
    constructor(value: Long) : this(read(value.toString()))

    /** The double's exact value (0.1 has 55 decimals), as Java gives it. */
    constructor(value: Double) : this(exact(value))

    fun signum(): Int = if (digits == "0") 0 else if (negative) -1 else 1
    fun scale(): Int = scale
    fun negate(): BigDecimal = of(!negative, digits, scale)
    fun abs(): BigDecimal = of(false, digits, scale)

    fun add(other: BigDecimal): BigDecimal {
        val to = maxOf(scale, other.scale)
        val a = padded(to)
        val b = other.padded(to)
        if (negative == other.negative) return of(negative, plus(a, b), to)
        return if (compareDigits(a, b) >= 0) of(negative, minus(a, b), to) else of(other.negative, minus(b, a), to)
    }

    fun subtract(other: BigDecimal): BigDecimal = add(other.negate())

    fun multiply(other: BigDecimal): BigDecimal = of(negative != other.negative, times(digits, other.digits), fits(scale.toLong() + other.scale))

    /** Only ever more zeros at the end; an [ArithmeticException] when a digit would be lost. */
    fun setScale(to: Int): BigDecimal = rescaled(to) { throw ArithmeticException("Rounding necessary") }

    fun setScale(to: Int, mode: RoundingMode): BigDecimal = rescaled(to) { first ->
        when (mode) {
            RoundingMode.DOWN -> false
            RoundingMode.CEILING -> !negative
            RoundingMode.HALF_UP -> first >= '5'
        }
    }

    /** [up] is asked with the first digit that falls away, only when something other than zeros falls away. */
    private inline fun rescaled(to: Int, up: (Char) -> Boolean): BigDecimal {
        if (to >= scale || digits == "0") return of(negative, padded(to), to)
        val drop = scale.toLong() - to
        val kept = if (drop >= digits.length) "0" else digits.dropLast(drop.toInt())
        val gone = if (drop > digits.length) "0" else digits.takeLast(drop.toInt())
        if ((drop <= digits.length && gone.all { it == '0' })) return of(negative, kept, to)
        return of(negative, if (up(gone[0])) plus(kept, "1") else kept, to)
    }

    fun movePointLeft(places: Int): BigDecimal = if (places == 0) this else of(negative, digits, fits(scale.toLong() + places)).let { if (it.scale < 0) it.setScale(0) else it }

    fun stripTrailingZeros(): BigDecimal {
        if (digits == "0") return of(false, "0", 0)
        val clean = digits.trimEnd('0')
        return of(negative, clean, fits(scale.toLong() - (digits.length - clean.length)))
    }

    /** The whole part, without a fraction. */
    fun toBigInteger(): BigDecimal = setScale(0, RoundingMode.DOWN)

    override fun compareTo(other: BigDecimal): Int {
        if (signum() != other.signum()) return signum().compareTo(other.signum())
        if (signum() == 0) return 0
        // The place of the first digit decides before any zeros are written, so 1e999999999 costs nothing.
        val place = (digits.length.toLong() - scale).compareTo(other.digits.length.toLong() - other.scale)
        val size = maxOf(digits.length, other.digits.length)
        return (if (place != 0) place else digits.padEnd(size, '0').compareTo(other.digits.padEnd(size, '0')).coerceIn(-1, 1)) * signum()
    }

    /** As in Java, 2.0 and 2.00 are not equal; [compareTo] says 0 for them. */
    override fun equals(other: Any?): Boolean = other is BigDecimal && negative == other.negative && digits == other.digits && scale == other.scale
    override fun hashCode(): Int = 31 * (31 * digits.hashCode() + scale) + signum()

    fun toPlainString(): String {
        val sign = if (negative) "-" else ""
        if (scale == 0) return sign + digits
        if (scale < 0) return if (digits == "0") "0" else sign + digits + "0".repeat(-scale)
        val all = digits.padStart(scale + 1, '0')
        return sign + all.dropLast(scale) + "." + all.takeLast(scale)
    }

    override fun toString(): String {
        val first = digits.length - 1L - scale
        if (scale >= 0 && first >= -6) return toPlainString()
        val whole = (if (negative) "-" else "") + digits[0] + (if (digits.length > 1) "." + digits.drop(1) else "")
        return if (first == 0L) whole else whole + "E" + (if (first > 0) "+" else "") + first
    }

    override fun toDouble(): Double = toString().toDouble()
    override fun toFloat(): Float = toString().toFloat()
    override fun toInt(): Int = toLong().toInt()
    override fun toShort(): Short = toLong().toShort()
    override fun toByte(): Byte = toLong().toByte()

    /** The whole part's lowest 64 bits, as Java gives them. */
    override fun toLong(): Long {
        if (scale <= -64 || digits.length <= scale) return 0
        var n = 0L
        for (c in toBigInteger().digits) n = n * 10 + (c - '0')
        return if (negative) -n else n
    }

    /** The digits with zeros added up to [to] decimals; never fewer than there are. */
    private fun padded(to: Int): String = if (digits == "0") "0" else digits + "0".repeat(fits(to.toLong() - scale))

    companion object {
        private val NUMBER = Regex("([+-]?)([0-9]*)(?:\\.([0-9]*))?(?:[eE]([+-]?0*[0-9]{1,10}))?")

        private fun of(negative: Boolean, digits: String, scale: Int): BigDecimal {
            val clean = digits.trimStart('0').ifEmpty { "0" }
            return BigDecimal(negative && clean != "0", clean, scale)
        }

        private fun fits(scale: Long): Int = if (scale in Int.MIN_VALUE..Int.MAX_VALUE) scale.toInt() else throw ArithmeticException("Scale out of range")

        private fun read(text: String): BigDecimal {
            val parts = NUMBER.matchEntire(text)?.groupValues ?: throw NumberFormatException("Not a decimal number")
            if (parts[2].isEmpty() && parts[3].isEmpty()) throw NumberFormatException("Not a decimal number")
            val scale = parts[3].length - (parts[4].ifEmpty { "0" }.toLong())
            if (scale !in Int.MIN_VALUE..Int.MAX_VALUE) throw NumberFormatException("Scale out of range")
            return of(parts[1] == "-", parts[2] + parts[3], scale.toInt())
        }

        private fun exact(value: Double): BigDecimal {
            if (!value.isFinite()) throw NumberFormatException("Infinite or NaN")
            if (value == 0.0) return of(false, "0", 0)
            val bits = value.toRawBits()
            val power = ((bits shr 52) and 0x7ff).toInt()
            var whole = (bits and 0xfffffffffffffL) or (if (power == 0) 0L else 0x10000000000000L)
            var two = maxOf(power, 1) - 1075
            while (whole and 1L == 0L) { whole = whole shr 1; two++ }
            var digits = whole.toString()
            // A half is five tenths: each halving is one more decimal and a times five.
            repeat(if (two < 0) -two else two) { digits = times(digits, if (two < 0) "5" else "2") }
            return of(value < 0, digits, if (two < 0) -two else 0)
        }

        private fun compareDigits(a: String, b: String): Int = if (a.length != b.length) a.length.compareTo(b.length) else a.compareTo(b)

        private fun plus(a: String, b: String): String {
            val out = CharArray(maxOf(a.length, b.length) + 1)
            var carry = 0
            for (i in 1..out.size) {
                val sum = (a.getOrNull(a.length - i)?.minus('0') ?: 0) + (b.getOrNull(b.length - i)?.minus('0') ?: 0) + carry
                out[out.size - i] = '0' + sum % 10
                carry = sum / 10
            }
            return out.concatToString()
        }

        /** [a] is not smaller than [b]. */
        private fun minus(a: String, b: String): String {
            val out = CharArray(a.length)
            var borrow = 0
            for (i in 1..a.length) {
                val left = (a[a.length - i] - '0') - (b.getOrNull(b.length - i)?.minus('0') ?: 0) - borrow
                out[a.length - i] = '0' + (left + 10) % 10
                borrow = if (left < 0) 1 else 0
            }
            return out.concatToString()
        }

        private fun times(a: String, b: String): String {
            val out = IntArray(a.length + b.length)
            for (i in a.indices.reversed()) {
                var carry = 0
                for (j in b.indices.reversed()) {
                    val sum = out[i + j + 1] + (a[i] - '0') * (b[j] - '0') + carry
                    out[i + j + 1] = sum % 10
                    carry = sum / 10
                }
                out[i] = carry
            }
            return out.joinToString("")
        }
    }
}

/** A whole number of zero or more, only for the coordinates of a public key and the two numbers of a signature (`WebAuthn`). */
class BigInteger private constructor(private val bytes: ByteArray) {
    /** [magnitude]: the highest byte first. No negative number is ever needed, so [signum] is 1. */
    constructor(signum: Int, magnitude: ByteArray) : this(magnitude.dropWhile { it == 0.toByte() }.toByteArray()) {
        require(signum == 1) { "only numbers of zero or more" }
    }

    fun signum(): Int = if (bytes.isEmpty()) 0 else 1
    fun bitLength(): Int = if (bytes.isEmpty()) 0 else 8 * bytes.size - (bytes[0].toInt() and 0xff).countLeadingZeroBits() + 24

    /** Java's form: a zero byte in front when the first bit is set (the bit of the sign). */
    fun toByteArray(): ByteArray = if (bytes.isEmpty() || bytes[0] < 0) byteArrayOf(0) + bytes else bytes.copyOf()

    override fun equals(other: Any?): Boolean = other is BigInteger && bytes.contentEquals(other.bytes)
    override fun hashCode(): Int = bytes.contentHashCode()
}

val DECIMAL_ZERO: BigDecimal = BigDecimal("0")
val DECIMAL_ONE: BigDecimal = BigDecimal("1")

/** The shortest decimal that reads back as [value] (`0.1` is 0.1). */
fun decimalOf(value: Double): BigDecimal = BigDecimal(value.toString())

/** The number in this text (`12.50`, `1e3`), or null when it is not one. */
fun String.decimalOrNull(): BigDecimal? = try {
    BigDecimal(this)
} catch (e: NumberFormatException) {
    null
}

fun radians(degrees: Double): Double = degrees * (PI / 180.0)

fun degrees(radians: Double): Double = radians * (180.0 / PI)

/** The nearest whole number, a half upwards (-2.5 is -2). */
fun nearest(value: Double): Long = floor(value).let { if (value - it >= 0.5) it + 1 else it }.toLong()
