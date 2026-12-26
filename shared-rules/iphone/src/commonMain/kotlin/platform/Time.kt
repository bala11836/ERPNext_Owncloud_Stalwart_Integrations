package com.example.erp.core.platform

// The iPhone's half of `core/platform/Time.kt`: the part of Java's calendar the rules use, in plain Kotlin. `JavaBesideTest`
// compares it with `java.time` over many moments and damaged texts. The offsets of a named zone come from the phone.

open class DateTimeException(message: String, cause: Throwable? = null) : RuntimeException(message, cause)
class DateTimeParseException(message: String, cause: Throwable? = null) : DateTimeException(message, cause)

/** Anything with a time of day in it: [LocalDateTime] or [LocalTime]; [DateTimeFormatter] asks it for its parts. */
interface TemporalAccessor {
    fun datePart(): LocalDate?
    fun timePart(): LocalTime?
}

private const val DAY_S = 86_400L
private const val NANOS = 1_000_000_000L

private fun leap(year: Long) = year % 4 == 0L && (year % 100 != 0L || year % 400 == 0L)

private fun monthLength(year: Int, month: Int) = when (month) {
    2 -> if (leap(year.toLong())) 29 else 28
    4, 6, 9, 11 -> 30
    else -> 31
}

private fun Int.two() = toString().padStart(2, '0')

class LocalDate private constructor(val year: Int, val monthValue: Int, val dayOfMonth: Int) : TemporalAccessor, Comparable<LocalDate> {
    /** Monday is 1. */
    internal val weekday: Int get() = (toEpochDay() + 3).mod(7) + 1

    fun toEpochDay(): Long {
        // Counted from 1 March, so the leap day is the year's last (Howard Hinnant, "days_from_civil").
        val y = year.toLong() - if (monthValue <= 2) 1 else 0
        val dayOfYear = (153 * ((monthValue + 9) % 12) + 2) / 5 + dayOfMonth - 1
        return 365 * y + y.floorDiv(4L) - y.floorDiv(100L) + y.floorDiv(400L) + dayOfYear - 719_468
    }

    fun plusDays(days: Long): LocalDate = if (days == 0L) this else ofEpochDay(toEpochDay() + days)
    fun minusDays(days: Long): LocalDate = plusDays(-days)
    fun isBefore(other: LocalDate): Boolean = this < other
    fun isAfter(other: LocalDate): Boolean = this > other
    fun isEqual(other: LocalDate): Boolean = this == other
    fun atTime(hour: Int, minute: Int): LocalDateTime = LocalDateTime(this, LocalTime.of(hour, minute))
    fun atTime(time: LocalTime): LocalDateTime = LocalDateTime(this, time)
    fun atStartOfDay(): LocalDateTime = atTime(0, 0)
    fun lengthOfMonth(): Int = monthLength(year, monthValue)
    fun withDayOfMonth(day: Int): LocalDate = of(year, monthValue, day)

    override fun datePart(): LocalDate = this
    override fun timePart(): LocalTime? = null
    override fun compareTo(other: LocalDate): Int = compareValuesBy(this, other, { it.year }, { it.monthValue }, { it.dayOfMonth })
    override fun equals(other: Any?): Boolean = other is LocalDate && compareTo(other) == 0
    override fun hashCode(): Int = toEpochDay().hashCode()
    override fun toString(): String = "${yearText(year)}-${monthValue.two()}-${dayOfMonth.two()}"

    companion object {
        private const val LAST_YEAR = 999_999_999
        val MAX = LocalDate(LAST_YEAR, 12, 31)

        fun of(year: Int, month: Int, day: Int): LocalDate {
            if (year !in -LAST_YEAR..LAST_YEAR || month !in 1..12 || day !in 1..monthLength(year, month)) throw DateTimeException("Not a date: $year-$month-$day")
            return LocalDate(year, month, day)
        }

        fun ofEpochDay(day: Long): LocalDate {
            val z = day + 719_468
            val era = z.floorDiv(146_097L)
            val inEra = z.mod(146_097L)
            val yearOfEra = (inEra - inEra / 1_460 + inEra / 36_524 - inEra / 146_096) / 365
            val dayOfYear = (inEra - (365 * yearOfEra + yearOfEra / 4 - yearOfEra / 100)).toInt()
            val m = (5 * dayOfYear + 2) / 153
            val month = if (m < 10) m + 3 else m - 9
            val year = yearOfEra + era * 400 + if (month <= 2) 1 else 0
            if (year !in -LAST_YEAR.toLong()..LAST_YEAR.toLong()) throw DateTimeException("A day beyond the calendar")
            return LocalDate(year.toInt(), month, dayOfYear - (153 * m + 2) / 5 + 1)
        }

        fun parse(text: String): LocalDate = reading(text) { DATE.matchEntire(text)?.let { dateIn(it.groupValues) } }

        internal fun yearText(year: Int): String = when {
            year > 9999 -> "+$year"
            year < 0 -> "-" + (-year).toString().padStart(4, '0')
            else -> year.toString().padStart(4, '0')
        }
    }
}

class LocalTime private constructor(val hour: Int, val minute: Int, val second: Int, val nano: Int) : TemporalAccessor, Comparable<LocalTime> {
    fun toSecondOfDay(): Int = hour * 3600 + minute * 60 + second
    fun isBefore(other: LocalTime): Boolean = this < other
    fun isAfter(other: LocalTime): Boolean = this > other

    override fun datePart(): LocalDate? = null
    override fun timePart(): LocalTime = this
    override fun compareTo(other: LocalTime): Int = compareValuesBy(this, other, { it.toSecondOfDay() }, { it.nano })
    override fun equals(other: Any?): Boolean = other is LocalTime && compareTo(other) == 0
    override fun hashCode(): Int = toSecondOfDay() * 31 + nano
    override fun toString(): String = "${hour.two()}:${minute.two()}" + when {
        nano == 0 && second == 0 -> ""
        nano == 0 -> ":${second.two()}"
        else -> ":${second.two()}" + fraction(nano)
    }

    companion object {
        fun of(hour: Int, minute: Int, second: Int = 0, nano: Int = 0): LocalTime {
            if (hour !in 0..23 || minute !in 0..59 || second !in 0..59 || nano !in 0 until NANOS) throw DateTimeException("Not a time: $hour:$minute:$second")
            return LocalTime(hour, minute, second, nano)
        }

        internal fun ofSecond(ofDay: Int, nano: Int) = LocalTime(ofDay / 3600, ofDay / 60 % 60, ofDay % 60, nano)

        fun parse(text: String): LocalTime = reading(text) { TIME.matchEntire(text)?.let { timeIn(it.groupValues, 0) } }

        /** Java writes thousandths, millionths or billionths, whichever is the shortest that is exact. */
        internal fun fraction(nano: Int): String = nano.toString().padStart(9, '0').let {
            "." + if (it.endsWith("000000")) it.take(3) else if (it.endsWith("000")) it.take(6) else it
        }
    }
}

class LocalDateTime internal constructor(private val date: LocalDate, private val time: LocalTime) : TemporalAccessor, Comparable<LocalDateTime> {
    val year: Int get() = date.year
    val monthValue: Int get() = date.monthValue
    val dayOfMonth: Int get() = date.dayOfMonth
    val hour: Int get() = time.hour
    val minute: Int get() = time.minute
    val second: Int get() = time.second
    val nano: Int get() = time.nano

    /** Seconds since 1970 of this wall clock read as if it were UTC. */
    internal fun seconds(): Long = date.toEpochDay() * DAY_S + time.toSecondOfDay()

    fun plusSeconds(seconds: Long): LocalDateTime = if (seconds == 0L) this else ofSeconds(seconds() + seconds, nano)
    fun minusSeconds(seconds: Long): LocalDateTime = plusSeconds(-seconds)
    fun plusMinutes(minutes: Long): LocalDateTime = plusSeconds(minutes * 60)
    fun minusMinutes(minutes: Long): LocalDateTime = plusSeconds(-minutes * 60)
    fun plusHours(hours: Long): LocalDateTime = plusSeconds(hours * 3600)
    fun minusHours(hours: Long): LocalDateTime = plusSeconds(-hours * 3600)
    fun plusDays(days: Long): LocalDateTime = LocalDateTime(date.plusDays(days), time)
    fun minusDays(days: Long): LocalDateTime = plusDays(-days)
    fun plusNanos(nanos: Long): LocalDateTime = (nano + nanos).let { ofSeconds(seconds() + it.floorDiv(NANOS), it.mod(NANOS).toInt()) }
    fun withSecond(second: Int): LocalDateTime = LocalDateTime(date, LocalTime.of(hour, minute, second, nano))
    fun withNano(nano: Int): LocalDateTime = LocalDateTime(date, LocalTime.of(hour, minute, second, nano))
    fun isBefore(other: LocalDateTime): Boolean = this < other
    fun isAfter(other: LocalDateTime): Boolean = this > other
    fun isEqual(other: LocalDateTime): Boolean = this == other
    fun toLocalDate(): LocalDate = date
    fun toLocalTime(): LocalTime = time

    /** This wall clock in [zone]. As in Java: a time the clocks jump over moves on by the jump, one that comes twice is the first. */
    fun atZone(zone: ZoneId): ZonedDateTime {
        val wall = seconds()
        // ponytail: looks one day to each side, so a zone that changed its clocks twice within two days could read wrong.
        val before = zone.offsetAt(wall - DAY_S)
        val after = zone.offsetAt(wall + DAY_S)
        val at = if (zone.offsetAt(wall - before) == before || zone.offsetAt(wall - after) != after) wall - before else wall - after
        return ZonedDateTime(Instant(at, nano), zone)
    }

    override fun datePart(): LocalDate = date
    override fun timePart(): LocalTime = time
    override fun compareTo(other: LocalDateTime): Int = date.compareTo(other.date).let { if (it != 0) it else time.compareTo(other.time) }
    override fun equals(other: Any?): Boolean = other is LocalDateTime && compareTo(other) == 0
    override fun hashCode(): Int = date.hashCode() * 31 + time.hashCode()
    override fun toString(): String = "${date}T$time"

    companion object {
        val MAX = LocalDateTime(LocalDate.MAX, LocalTime.of(23, 59, 59, 999_999_999))

        fun of(year: Int, month: Int, day: Int, hour: Int, minute: Int, second: Int = 0, nano: Int = 0): LocalDateTime =
            LocalDateTime(LocalDate.of(year, month, day), LocalTime.of(hour, minute, second, nano))

        fun ofInstant(moment: Instant, zone: ZoneId): LocalDateTime = ofSeconds(moment.epochSecond + zone.offsetAt(moment.epochSecond), moment.nano)

        internal fun ofSeconds(wall: Long, nano: Int): LocalDateTime = LocalDateTime(LocalDate.ofEpochDay(wall.floorDiv(DAY_S)), LocalTime.ofSecond(wall.mod(DAY_S).toInt(), nano))

        fun parse(text: String): LocalDateTime = reading(text) { DATE_TIME.matchEntire(text)?.let { dateTimeIn(it.groupValues) } }
        fun parse(text: String, form: DateTimeFormatter): LocalDateTime = form.read(text)
    }
}

class YearMonth private constructor(val year: Int, val monthValue: Int) : TemporalAccessor, Comparable<YearMonth> {
    fun atDay(day: Int): LocalDate = LocalDate.of(year, monthValue, day)
    fun lengthOfMonth(): Int = monthLength(year, monthValue)
    fun atEndOfMonth(): LocalDate = atDay(lengthOfMonth())
    fun plusMonths(months: Long): YearMonth = (year * 12L + monthValue - 1 + months).let { of(it.floorDiv(12L).toInt(), it.mod(12L).toInt() + 1) }
    fun minusMonths(months: Long): YearMonth = plusMonths(-months)
    fun isBefore(other: YearMonth): Boolean = this < other
    fun isAfter(other: YearMonth): Boolean = this > other

    override fun datePart(): LocalDate = atDay(1)
    override fun timePart(): LocalTime? = null
    override fun compareTo(other: YearMonth): Int = compareValuesBy(this, other, { it.year }, { it.monthValue })
    override fun equals(other: Any?): Boolean = other is YearMonth && compareTo(other) == 0
    override fun hashCode(): Int = year * 12 + monthValue
    override fun toString(): String = "${LocalDate.yearText(year).removePrefix("+")}-${monthValue.two()}"

    companion object {
        fun of(year: Int, month: Int): YearMonth = LocalDate.of(year, month, 1).let { YearMonth(it.year, it.monthValue) }
        fun from(day: LocalDate): YearMonth = YearMonth(day.year, day.monthValue)
    }
}

/** A moment: whole seconds since 1970 and the nanoseconds after them. */
class Instant internal constructor(val epochSecond: Long, val nano: Int) : Comparable<Instant> {
    fun toEpochMilli(): Long = epochSecond.times1000().plusChecked(nano / 1_000_000L)
    fun atZone(zone: ZoneId): ZonedDateTime = ZonedDateTime(this, zone)
    fun plusSeconds(seconds: Long): Instant = Instant(epochSecond + seconds, nano)
    fun minusSeconds(seconds: Long): Instant = plusSeconds(-seconds)
    fun plusMillis(ms: Long): Instant = (nano + ms.mod(1000L) * 1_000_000).let { Instant(epochSecond + ms.floorDiv(1000L) + it / NANOS, (it % NANOS).toInt()) }
    fun minusMillis(ms: Long): Instant = plusMillis(-ms)
    fun isBefore(other: Instant): Boolean = this < other
    fun isAfter(other: Instant): Boolean = this > other

    override fun compareTo(other: Instant): Int = compareValuesBy(this, other, { it.epochSecond }, { it.nano })
    override fun equals(other: Any?): Boolean = other is Instant && compareTo(other) == 0
    override fun hashCode(): Int = epochSecond.hashCode() * 31 + nano
    override fun toString(): String = LocalDateTime.ofSeconds(epochSecond, 0).let { "${it.toLocalDate()}T${it.hour.two()}:${it.minute.two()}:${it.second.two()}" } + (if (nano == 0) "" else LocalTime.fraction(nano)) + "Z"

    companion object {
        fun ofEpochMilli(ms: Long): Instant = Instant(ms.floorDiv(1000L), (ms.mod(1000L) * 1_000_000).toInt())
        fun ofEpochSecond(seconds: Long): Instant = Instant(seconds, 0)
        fun parse(text: String): Instant = reading(text) { INSTANT.matchEntire(text)?.let { utc(it.groupValues) } }

        /** `24:00:00` is the next day's start and a leap second 59, as Java reads them. */
        private fun utc(v: List<String>): Instant {
            val nano = v[7].padEnd(9, '0').toInt()
            val clock = v.subList(4, 7).map { it.toInt() }
            val day = dateIn(v)
            return when {
                clock == listOf(24, 0, 0) && nano == 0 -> Instant(day.plusDays(1).atStartOfDay().seconds(), 0)
                clock == listOf(23, 59, 60) -> Instant(day.atTime(23, 59).seconds() + 59, nano)
                else -> Instant(day.atTime(LocalTime.of(clock[0], clock[1], clock[2])).seconds(), nano)
            }
        }
    }
}

/** A moment on the clock of [zone]. */
class ZonedDateTime internal constructor(private val moment: Instant, private val zone: ZoneId) : Comparable<ZonedDateTime> {
    private val local = LocalDateTime.ofInstant(moment, zone)
    val year: Int get() = local.year
    val monthValue: Int get() = local.monthValue
    val dayOfMonth: Int get() = local.dayOfMonth
    val hour: Int get() = local.hour
    val minute: Int get() = local.minute
    val second: Int get() = local.second
    fun toInstant(): Instant = moment
    fun toLocalDateTime(): LocalDateTime = local
    fun toLocalDate(): LocalDate = local.toLocalDate()
    fun toLocalTime(): LocalTime = local.toLocalTime()

    /** The same wall clock [days] later, as in Java (which only in the hour that comes twice would keep the side it was on). */
    fun plusDays(days: Long): ZonedDateTime = local.plusDays(days).atZone(zone)

    override fun compareTo(other: ZonedDateTime): Int = moment.compareTo(other.moment)
    override fun equals(other: Any?): Boolean = other is ZonedDateTime && moment == other.moment && zone == other.zone
    override fun hashCode(): Int = moment.hashCode() * 31 + zone.hashCode()
}

/** The zone [name] of the phone's own list, or one fixed offset. */
class ZoneId private constructor(private val name: String, private val fixed: Int?) {
    internal fun offsetAt(epochSecond: Long): Int = fixed ?: zoneOffsetSeconds(name, epochSecond)
    override fun equals(other: Any?): Boolean = other is ZoneId && name == other.name
    override fun hashCode(): Int = name.hashCode()
    override fun toString(): String = name

    companion object {
        val UTC: ZoneId = ofOffset(0)

        fun of(name: String): ZoneId = when {
            name in setOf("Z", "UTC", "GMT") -> ZoneId(name, 0)
            zoneKnown(name) -> ZoneId(name, null)
            else -> throw DateTimeException("Unknown time zone")
        }

        fun ofOffset(seconds: Int): ZoneId = ZoneId(offsetText(seconds), seconds)
        fun systemDefault(): ZoneId = of(systemZoneName())
    }
}

/** Whether the phone's list has the zone [name]. */
internal expect fun zoneKnown(name: String): Boolean

/** How far the clocks of the zone [name] are ahead of UTC at this moment. */
internal expect fun zoneOffsetSeconds(name: String, epochSecond: Long): Int

internal expect fun systemZoneName(): String

private fun offsetText(seconds: Int): String {
    if (seconds == 0) return "Z"
    val s = if (seconds < 0) -seconds else seconds
    return (if (seconds < 0) "-" else "+") + (s / 3600).two() + ":" + (s / 60 % 60).two() + if (s % 60 == 0) "" else ":" + (s % 60).two()
}

val LAST_DATE: LocalDate = LocalDate.MAX
val LAST_DATE_TIME: LocalDateTime = LocalDateTime.MAX

fun dateOf(year: Int, month: Int, day: Int): LocalDate = LocalDate.of(year, month, day)
fun monthOf(day: LocalDate): YearMonth = YearMonth.from(day)
fun systemZone(): ZoneId = ZoneId.systemDefault()
fun instantOf(epochMs: Long): Instant = Instant.ofEpochMilli(epochMs)
fun dateTimeOf(moment: Instant, zone: ZoneId): LocalDateTime = LocalDateTime.ofInstant(moment, zone)
fun dateTimeOf(epochMs: Long, zone: ZoneId): LocalDateTime = LocalDateTime.ofInstant(instantOf(epochMs), zone)

// Reading: each throws [DateTimeParseException] for a text that is not one.

private const val DATE_PART = "([+-]?[0-9]{4,10})-([0-9]{2})-([0-9]{2})"
private const val TIME_PART = "([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\\.([0-9]{0,9}))?)?"
private val DATE = Regex(DATE_PART)
private val TIME = Regex(TIME_PART)
private val DATE_TIME = Regex("$DATE_PART[Tt]$TIME_PART")
private val INSTANT = Regex("$DATE_PART[Tt]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\\.([0-9]{0,9}))?[Zz]")
private val OFFSET_TIME = Regex("$DATE_PART[Tt]$TIME_PART(?:[Zz]|([+-])([0-9]{2})(?::?([0-9]{2})(?::?([0-9]{2}))?)?)")
private val HTTP_TIME = Regex("(?:([a-z]{3}), )?([0-9]{1,2}) ([a-z]{3}) ([0-9]{4}) ([0-9]{2}):([0-9]{2})(?::([0-9]{2}))? (?:gmt|([+-])([0-9]{2})([0-9]{2}))", RegexOption.IGNORE_CASE)

private inline fun <T : Any> reading(text: String, read: () -> T?): T = try {
    read()
} catch (e: DateTimeException) {
    throw DateTimeParseException("Text '$text' could not be read: ${e.message}", e)
} ?: throw DateTimeParseException("Text '$text' could not be read")

/** A year of four digits has no `+`; a longer one must have a sign; there is no minus zero. */
private fun dateIn(v: List<String>): LocalDate {
    val digits = v[1].trimStart('+', '-')
    val fits = when (v[1][0]) {
        '+' -> digits.length > 4
        '-' -> digits.any { it != '0' } && (digits.length == 4 || digits[0] != '0')
        else -> digits.length == 4
    }
    if (!fits || (digits.length > 9 && digits.toLong() > 999_999_999)) throw DateTimeException("Not a year")
    return LocalDate.of(v[1].toInt(), v[2].toInt(), v[3].toInt())
}

private fun timeIn(v: List<String>, before: Int): LocalTime =
    LocalTime.of(v[before + 1].toInt(), v[before + 2].toInt(), v[before + 3].ifEmpty { "0" }.toInt(), v[before + 4].padEnd(9, '0').toInt())

private fun dateTimeIn(v: List<String>): LocalDateTime = LocalDateTime(dateIn(v), timeIn(v, 3))

private fun offsetIn(sign: String, hours: String, minutes: String, seconds: String): Int {
    if (sign.isEmpty()) return 0
    val m = minutes.ifEmpty { "0" }.toInt()
    val s = seconds.ifEmpty { "0" }.toInt()
    val all = hours.toInt() * 3600 + m * 60 + s
    if (m > 59 || s > 59 || all > 18 * 3600) throw DateTimeException("Not an offset")
    return if (sign == "-") -all else all
}

private fun Long.times1000(): Long = (this * 1000).also { if (it / 1000 != this) throw ArithmeticException("long overflow") }
private fun Long.plusChecked(more: Long): Long = (this + more).also { if ((this xor it) and (more xor it) < 0) throw ArithmeticException("long overflow") }

fun parseDate(text: String): LocalDate = LocalDate.parse(text)
fun parseTime(text: String): LocalTime = LocalTime.parse(text)
fun parseDateTime(text: String): LocalDateTime = LocalDateTime.parse(text)
fun parseDateTime(text: String, form: DateTimeFormatter): LocalDateTime = LocalDateTime.parse(text, form)
fun parseInstant(text: String): Instant = Instant.parse(text)

/** ISO 8601 with its offset, in milliseconds since 1970; an [ArithmeticException] when that is too far out. */
fun parseOffsetTimeMs(text: String): Long = reading(text) {
    OFFSET_TIME.matchEntire(text)?.groupValues?.let { v -> dateTimeIn(v).let { Instant(it.seconds() - offsetIn(v[8], v[9], v[10], v[11]), it.nano) } }
}.toEpochMilli()

private fun httpDate(text: String): Instant = reading(text) {
    HTTP_TIME.matchEntire(text)?.groupValues?.let { v ->
        val month = MONTHS.indexOfFirst { it.take(3).equals(v[3], ignoreCase = true) } + 1
        if (month == 0 || v[2].toInt() !in 1..31) throw DateTimeException("Not a date")
        // Java takes the month's last day for a 31st that the month lacks.
        val day = LocalDate.of(v[4].toInt(), month, minOf(v[2].toInt(), monthLength(v[4].toInt(), month)))
        if (v[1].isNotEmpty() && !WEEKDAYS[day.weekday - 1].take(3).equals(v[1], ignoreCase = true)) throw DateTimeException("Another weekday")
        val time = LocalTime.of(v[5].toInt(), v[6].toInt(), v[7].ifEmpty { "0" }.toInt())
        Instant(day.atTime(time).seconds() - offsetIn(v[8], v[9].ifEmpty { "0" }, v[10], ""), 0)
    }
}

/** An HTTP date (`Sat, 05 Dec 2026 10:00:00 GMT`), in milliseconds since 1970. */
fun parseHttpDateMs(text: String): Long = httpDate(text).toEpochMilli()

/** An HTTP date on the clock of [zone]. */
fun parseHttpDate(text: String, zone: ZoneId): LocalDateTime = dateTimeOf(httpDate(text), zone)

// Writing.

private val MONTHS = listOf("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
private val WEEKDAYS = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

/** The forms the rules use: the letters `y M d E H h m s a`, each as Java writes it in English; any other letter is refused. */
class DateTimeFormatter internal constructor(pattern: String, private val months: Map<Long, String>) {
    private val parts: List<String> = Regex("([a-zA-Z])\\1*|[^a-zA-Z]").findAll(pattern).map { it.value }.toList()

    init {
        parts.firstOrNull { it[0].isLetter() && it !in KNOWN }?.let { throw IllegalArgumentException("Unknown form: $it") }
    }

    fun format(moment: TemporalAccessor): String = parts.joinToString("") { part ->
        val day by lazy { moment.datePart() ?: throw DateTimeException("No date in it") }
        val time by lazy { moment.timePart() ?: throw DateTimeException("No time in it") }
        if (moment is YearMonth && part[0] in "dE") throw DateTimeException("No day in it")
        when (part) {
            "yyyy" -> (if (day.year > 0) day.year else 1 - day.year).let { if (it > 9999) "+$it" else it.toString().padStart(4, '0') }
            "yy" -> (if (day.year > 0) day.year else 1 - day.year).mod(100).two()
            "MM" -> day.monthValue.two()
            "MMM" -> months.getValue(day.monthValue.toLong())
            "MMMM" -> MONTHS[day.monthValue - 1]
            "d" -> day.dayOfMonth.toString()
            "dd" -> day.dayOfMonth.two()
            "EEE" -> WEEKDAYS[day.weekday - 1].take(3)
            "HH" -> time.hour.two()
            "h" -> ((time.hour + 11) % 12 + 1).toString()
            "mm" -> time.minute.two()
            "ss" -> time.second.two()
            "a" -> if (time.hour < 12) "AM" else "PM"
            else -> part
        }
    }

    /** Only the server's own form is ever read by a pattern. */
    internal fun read(text: String): LocalDateTime = reading(text) {
        if (parts.joinToString("") != SERVER) notBuilt("reading another form than $SERVER")
        SERVER_TIME.matchEntire(text)?.groupValues?.let { v ->
            // As Java: a day up to 31 that the month lacks is its last one; the year is never 0000.
            val (year, month, day) = v.subList(1, 4).map { it.toInt() }
            if (year == 0 || month !in 1..12 || day !in 1..31) throw DateTimeException("Not a date")
            LocalDate.of(year, month, minOf(day, monthLength(year, month))).atTime(LocalTime.of(v[4].toInt(), v[5].toInt(), v[6].toInt()))
        }
    }

    private companion object {
        const val SERVER = "yyyy-MM-dd HH:mm:ss"
        val SERVER_TIME = Regex("([0-9]{4})-([0-9]{2})-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})")
        val KNOWN = setOf("yyyy", "yy", "MM", "MMM", "MMMM", "d", "dd", "EEE", "HH", "h", "mm", "ss", "a")
    }
}

private val SHORT_MONTHS = MONTHS.withIndex().associate { (i, name) -> i + 1L to name.take(3) }

/** The form [pattern] (`HH:mm`), its words in English. */
fun timeForm(pattern: String): DateTimeFormatter = DateTimeFormatter(pattern, SHORT_MONTHS)

/** The form [pattern], with every `MMM` written from [months] (by number, from 1) and never from the phone's language data. */
fun timeForm(pattern: String, months: Map<Long, String>, @Suppress("UNUSED_PARAMETER") locale: Locale): DateTimeFormatter = DateTimeFormatter(pattern, months)

/** The moment on the clock of [zone] as ISO 8601 with its offset, cut to the second (`2026-12-05T15:30:00+05:30`). */
fun isoWithOffset(epochMs: Long, zone: ZoneId): String {
    val second = epochMs.floorDiv(1000L)
    val offset = zone.offsetAt(second)
    return isoSeconds(second + offset) + offsetText(offset)
}

/** The moment in UTC, cut to the second (`2026-12-05T10:00:00Z`). */
fun isoUtc(epochMs: Long): String = isoSeconds(epochMs.floorDiv(1000L)) + "Z"

private fun isoSeconds(wall: Long): String = LocalDateTime.ofSeconds(wall, 0).let { "${it.toLocalDate()}T${it.hour.two()}:${it.minute.two()}:${it.second.two()}" }

fun Instant.cutToSeconds(): Instant = Instant(epochSecond, 0)

// Counting, always towards zero, except [secondsBetween], which Java counts down.

/** Seconds since 1970 of a wall clock read as if it were UTC. */
fun LocalDateTime.wallSeconds(): Long = seconds()

fun daysBetween(from: LocalDate, to: LocalDate): Long = to.toEpochDay() - from.toEpochDay()
fun minutesBetween(from: LocalDateTime, to: LocalDateTime): Long = secondsBetween(from, to) / 60
fun secondsBetween(from: LocalDateTime, to: LocalDateTime): Long = to.seconds() - from.seconds() - if (to.nano < from.nano) 1 else 0
fun millisBetween(from: Instant, to: Instant): Long {
    val seconds = to.epochSecond - from.epochSecond
    val nanos = (to.nano - from.nano).toLong()
    // Both parts with the same sign first, so the rest falls away towards zero.
    return when {
        seconds > 0 && nanos < 0 -> (seconds - 1).times1000().plusChecked((nanos + NANOS) / 1_000_000)
        seconds < 0 && nanos > 0 -> (seconds + 1).times1000().plusChecked((nanos - NANOS) / 1_000_000)
        else -> seconds.times1000().plusChecked(nanos / 1_000_000)
    }
}
