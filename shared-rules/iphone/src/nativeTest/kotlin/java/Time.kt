package java.time

import com.example.erp.core.platform.secondsBetween

// The rules' tests name Java's calendar; on the iPhone these names are the iPhone's half of it.

typealias LocalDate = com.example.erp.core.platform.LocalDate
typealias LocalDateTime = com.example.erp.core.platform.LocalDateTime
typealias LocalTime = com.example.erp.core.platform.LocalTime
typealias YearMonth = com.example.erp.core.platform.YearMonth
typealias Instant = com.example.erp.core.platform.Instant
typealias ZoneId = com.example.erp.core.platform.ZoneId

object ZoneOffset {
    val UTC: ZoneId = ZoneId.UTC
    fun ofHoursMinutes(hours: Int, minutes: Int): ZoneId = ZoneId.ofOffset((hours * 60 + minutes) * 60)
}

object ZonedDateTime {
    fun of(year: Int, month: Int, day: Int, hour: Int, minute: Int, second: Int, nano: Int, zone: ZoneId) = LocalDateTime.of(year, month, day, hour, minute, second, nano).atZone(zone)
}

class Duration private constructor(val seconds: Long) {
    companion object {
        fun between(from: LocalDateTime, to: LocalDateTime) = Duration(secondsBetween(from, to))
    }
}
