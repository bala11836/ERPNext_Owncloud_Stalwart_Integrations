package com.example.erp.app

import android.os.SystemClock

/**
 * "Try again" after a lost answer: a tap closer than [GAP_MS] to the last [mark] is the same tap twice, so the same
 * request is never sent twice by a quick double tap. [mark] is called when a request really goes and when its answer is
 * lost, because the second tap of a double tap on "Send" lands on the "Try again" button that takes its place. A tap
 * stopped earlier (a cancelled fingerprint, a missing field) uses nothing up. The phone's steady clock is used, so a
 * change of the phone's time cannot open or close the gap (a technical limit, not a setting).
 */
internal class RetryGap {
    private var last = Long.MIN_VALUE / 2

    fun mark() { last = SystemClock.elapsedRealtime() }

    /** True when this tap is too close to the last mark. */
    fun tooSoon(): Boolean = SystemClock.elapsedRealtime() - last < GAP_MS

    private companion object { const val GAP_MS = 2_000L }
}
