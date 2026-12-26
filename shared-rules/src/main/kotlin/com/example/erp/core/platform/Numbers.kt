package com.example.erp.core.platform

// Exact decimals (money, leave days, distances) and the few sums Kotlin's own library does not share: the one place in the
// rules that names `java.math` and `Math`. Money is never a floating-point number, on either phone (docs/iphone-map.md).

typealias BigDecimal = java.math.BigDecimal
typealias RoundingMode = java.math.RoundingMode

/** Only for the coordinates of a public key and the two numbers of a signature (`WebAuthn`). */
typealias BigInteger = java.math.BigInteger

val DECIMAL_ZERO: BigDecimal = BigDecimal.ZERO
val DECIMAL_ONE: BigDecimal = BigDecimal.ONE

/** The shortest decimal that reads back as [value] (`0.1` is 0.1); `BigDecimal(0.1)` would be the double's exact 55 digits. */
fun decimalOf(value: Double): BigDecimal = BigDecimal.valueOf(value)

/** The number in this text (`12.50`, `1e3`), or null when it is not one. */
fun String.decimalOrNull(): BigDecimal? = toBigDecimalOrNull()

fun radians(degrees: Double): Double = Math.toRadians(degrees)

fun degrees(radians: Double): Double = Math.toDegrees(radians)

/** The nearest whole number, a half upwards (-2.5 is -2). */
fun nearest(value: Double): Long = Math.round(value)
