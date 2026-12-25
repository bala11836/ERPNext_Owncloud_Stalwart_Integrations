package com.example.erp.core.platform

import java.time.Duration
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatterBuilder
import java.time.temporal.ChronoField
import java.time.temporal.ChronoUnit
import java.util.Locale

// Dates and times: the one place in the rules that names `java.time`. On Android every name below is Java's own class and
// every function is the one Java call the rules made before; an iPhone build gives its own half (docs/kmp-core-map.md).

typealias LocalDate = java.time.LocalDate
typealias LocalDateTime = java.time.LocalDateTime
typealias LocalTime = java.time.LocalTime
typealias YearMonth = java.time.YearMonth
typealias Instant = java.time.Instant
typealias ZoneId = java.time.ZoneId
typealias DateTimeFormatter = java.time.format.DateTimeFormatter
typealias DateTimeParseException = java.time.format.DateTimeParseException

/** Anything with a time of day in it: [LocalDateTime] or [LocalTime]. */
typealias TemporalAccessor = java.time.temporal.TemporalAccessor

val LAST_DATE: LocalDate = LocalDate.MAX
val LAST_DATE_TIME: LocalDateTime = LocalDateTime.MAX

fun dateOf(year: Int, month: Int, day: Int): LocalDate = LocalDate.of(year, month, day)

fun monthOf(day: LocalDate): YearMonth = YearMonth.from(day)

fun systemZone(): ZoneId = ZoneId.systemDefault()

fun instantOf(epochMs: Long): Instant = Instant.ofEpochMilli(epochMs)

fun dateTimeOf(moment: Instant, zone: ZoneId): LocalDateTime = LocalDateTime.ofInstant(moment, zone)

fun dateTimeOf(epochMs: Long, zone: ZoneId): LocalDateTime = LocalDateTime.ofInstant(Instant.ofEpochMilli(epochMs), zone)

// Reading: each throws [DateTimeParseException] for a text that is not one.

fun parseDate(text: String): LocalDate = LocalDate.parse(text)

fun parseTime(text: String): LocalTime = LocalTime.parse(text)

fun parseDateTime(text: String): LocalDateTime = LocalDateTime.parse(text)

fun parseDateTime(text: String, form: DateTimeFormatter): LocalDateTime = LocalDateTime.parse(text, form)

fun parseInstant(text: String): Instant = Instant.parse(text)

/** ISO 8601 with its offset, in milliseconds since 1970; an [ArithmeticException] when that is too far out. */
fun parseOffsetTimeMs(text: String): Long = OffsetDateTime.parse(text).toInstant().toEpochMilli()

/** An HTTP date (`Sat, 05 Dec 2026 10:00:00 GMT`), in milliseconds since 1970. */
fun parseHttpDateMs(text: String): Long = ZonedDateTime.parse(text, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli()

private val HTTP_DATE = DateTimeFormatter.RFC_1123_DATE_TIME.withLocale(Locale.ENGLISH)

/** An HTTP date on the clock of [zone]. */
fun parseHttpDate(text: String, zone: ZoneId): LocalDateTime = ZonedDateTime.parse(text, HTTP_DATE).withZoneSameInstant(zone).toLocalDateTime()

// Writing.

/** The form [pattern] (`HH:mm`), its words in English. */
fun timeForm(pattern: String): DateTimeFormatter = DateTimeFormatter.ofPattern(pattern, Locale.ENGLISH)

/** The form [pattern], with every `MMM` written from [months] (by number, from 1) and never from the phone's language data. */
fun timeForm(pattern: String, months: Map<Long, String>, locale: Locale): DateTimeFormatter = DateTimeFormatterBuilder().apply {
    pattern.split("MMM").forEachIndexed { i, part ->
        if (i > 0) appendText(ChronoField.MONTH_OF_YEAR, months)
        appendPattern(part)
    }
}.toFormatter(locale)

/** The moment on the clock of [zone] as ISO 8601 with its offset, cut to the second (`2026-12-05T15:30:00+05:30`). */
fun isoWithOffset(epochMs: Long, zone: ZoneId): String =
    DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(OffsetDateTime.ofInstant(Instant.ofEpochMilli(epochMs), zone).truncatedTo(ChronoUnit.SECONDS))

private val UTC_SECONDS: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'").withZone(ZoneOffset.UTC)

/** The moment in UTC, cut to the second (`2026-12-05T10:00:00Z`). */
fun isoUtc(epochMs: Long): String = UTC_SECONDS.format(Instant.ofEpochSecond(Math.floorDiv(epochMs, 1000L)))

fun Instant.cutToSeconds(): Instant = truncatedTo(ChronoUnit.SECONDS)

// Counting.

/** Seconds since 1970 of a wall clock read as if it were UTC. */
fun LocalDateTime.wallSeconds(): Long = toEpochSecond(ZoneOffset.UTC)

fun daysBetween(from: LocalDate, to: LocalDate): Long = ChronoUnit.DAYS.between(from, to)

fun minutesBetween(from: LocalDateTime, to: LocalDateTime): Long = Duration.between(from, to).toMinutes()

fun secondsBetween(from: LocalDateTime, to: LocalDateTime): Long = Duration.between(from, to).seconds

fun millisBetween(from: Instant, to: Instant): Long = Duration.between(from, to).toMillis()
