package com.example.erp.core

import com.example.erp.core.platform.BigDecimal
import com.example.erp.core.platform.Charset
import com.example.erp.core.platform.UTF_8
import com.example.erp.core.platform.asciiBytes
import com.example.erp.core.platform.dateTimeOf
import com.example.erp.core.platform.radians
import com.example.erp.core.platform.steadyNanos
import com.example.erp.core.platform.systemZone
import com.example.erp.core.platform.textOf
import com.example.erp.core.platform.wallMs
import kotlin.native.concurrent.ObsoleteWorkersApi
import kotlin.native.concurrent.TransferMode
import kotlin.math.nextDown
import kotlin.native.concurrent.Worker
import kotlin.reflect.KClass

// Names of Kotlin's JVM half that the rules' tests use without an import (see ../../nativeMain/kotlin/rules/Kotlin.kt).

class Class<T : Any>(val of: KClass<T>)

val <T : Any> KClass<T>.java: Class<T> get() = Class(this)

object Charsets {
    val UTF_8: Charset = com.example.erp.core.platform.UTF_8
    val US_ASCII: Charset = com.example.erp.core.platform.charsetNamed("US-ASCII")
    val ISO_8859_1: Charset = com.example.erp.core.platform.charsetNamed("ISO-8859-1")
}

@Suppress("FunctionName")
fun String(bytes: ByteArray, charset: Charset = UTF_8): String = textOf(bytes, charset)

fun String.toByteArray(charset: Charset = UTF_8): ByteArray = when (charset) {
    UTF_8 -> encodeToByteArray()
    Charsets.US_ASCII -> asciiBytes()
    else -> ByteArray(length) { this[it].code.also { c -> require(c < 0x100) }.toByte() }
}

/** `%02d`, `%032x`, `%s`, `%d`: whole numbers and texts, as many zeros as asked. */
fun String.format(vararg values: Any?): String {
    var next = 0
    return Regex("%(0?)(\\d*)([dxs])").replace(this) { m ->
        val value = values[next++]
        val text = if (m.groupValues[3] == "x") (if (value is Byte) value.toInt() and 0xff else value as Int).toString(16) else value.toString()
        text.padStart(m.groupValues[2].ifEmpty { "0" }.toInt(), if (m.groupValues[1].isEmpty()) ' ' else '0')
    }
}

fun com.example.erp.core.platform.LocalDateTime.Companion.now(): com.example.erp.core.platform.LocalDateTime = dateTimeOf(wallMs(), systemZone())
fun com.example.erp.core.platform.Instant.atOffset(zone: com.example.erp.core.platform.ZoneId) = atZone(zone)

fun com.example.erp.core.platform.LocalDateTime.withHour(hour: Int): com.example.erp.core.platform.LocalDateTime = plusHours(hour - this.hour.toLong())
fun com.example.erp.core.platform.LocalDateTime.withMinute(minute: Int): com.example.erp.core.platform.LocalDateTime = plusMinutes(minute - this.minute.toLong())
fun com.example.erp.core.platform.LocalDateTime.Companion.of(day: com.example.erp.core.platform.LocalDate, time: com.example.erp.core.platform.LocalTime) = day.atTime(time)

val BigDecimal.Companion.ZERO: BigDecimal get() = BigDecimal("0")
val BigDecimal.Companion.ONE: BigDecimal get() = BigDecimal("1")
val BigDecimal.Companion.TEN: BigDecimal get() = BigDecimal("10")

/** Java takes a value that may be missing here, and stops when it is. */
fun BigDecimal.compareTo(other: BigDecimal?): Int = compareTo(other!!)

object Integer {
    fun toHexString(value: Int): String = value.toUInt().toString(16)
}

object Math {
    fun toRadians(degrees: Double): Double = radians(degrees)
    fun nextDown(value: Double): Double = value.nextDown()
}

internal fun Character.isSurrogate(c: Char): Boolean = c.isSurrogate()

object System {
    fun currentTimeMillis(): Long = wallMs()
    fun nanoTime(): Long = steadyNanos()
}

/** A thread of the iPhone's own, so the rules' locks are tested by threads that really run side by side. */
@OptIn(ObsoleteWorkersApi::class)
class Thread(private val block: () -> Unit) {
    private val worker = Worker.start()
    private val done = java.util.concurrent.CountDownLatch(1)
    fun start() {
        worker.execute(TransferMode.SAFE, { block to done }) { (work, end) -> try { work() } finally { end.countDown() } }
    }
    fun join(ms: Long = 60_000) {
        done.await(ms, java.util.concurrent.TimeUnit.MILLISECONDS)
        if (done.count == 0L) worker.requestTermination(false)
    }
    val isAlive: Boolean get() = done.count > 0

    companion object {
        fun sleep(ms: Long) = com.example.erp.core.platform.sleepMs(ms)
    }
}
