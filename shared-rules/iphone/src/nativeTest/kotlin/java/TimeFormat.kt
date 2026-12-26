package java.time.format

import com.example.erp.core.platform.ZonedDateTime
import com.example.erp.core.platform.timeForm

object DateTimeFormatter {
    /** `Sat, 5 Dec 2026 10:00:00 GMT`, only ever asked for in UTC. */
    val RFC_1123_DATE_TIME = HttpDate()

    class HttpDate {
        fun format(at: ZonedDateTime): String = timeForm("EEE, d MMM yyyy HH:mm:ss").format(at.toLocalDateTime()) + " GMT"
    }
}
