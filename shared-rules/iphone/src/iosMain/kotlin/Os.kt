@file:OptIn(ExperimentalForeignApi::class, ExperimentalAtomicApi::class)

package com.example.erp.core.platform

import kotlin.concurrent.atomics.AtomicInt
import kotlin.concurrent.atomics.ExperimentalAtomicApi
import kotlin.concurrent.atomics.decrementAndFetch
import kotlin.concurrent.atomics.incrementAndFetch
import kotlinx.cinterop.ExperimentalForeignApi
import platform.Foundation.NSDate
import platform.Foundation.NSRecursiveLock
import platform.Foundation.NSThread
import platform.Foundation.NSTimeZone
import platform.Foundation.dateWithTimeIntervalSince1970
import platform.Foundation.systemTimeZone
import platform.Foundation.timeZoneWithName
import platform.darwin.DISPATCH_TIME_FOREVER
import platform.darwin.DISPATCH_TIME_NOW
import platform.darwin.dispatch_semaphore_create
import platform.darwin.dispatch_semaphore_signal
import platform.darwin.dispatch_semaphore_wait
import platform.darwin.dispatch_time

// What only the iPhone itself can answer.

internal actual class ReentrantLock {
    private val lock = NSRecursiveLock()
    actual fun lock() = lock.lock()
    actual fun unlock() = lock.unlock()
}

/** Apple's own semaphore; the places are given back before it goes, as it demands. */
actual class Semaphore actual constructor(permits: Int, @Suppress("UNUSED_PARAMETER") fair: Boolean) {
    // Made empty and filled at once: Apple stops the app when one goes with fewer places than it was made with.
    private val places = dispatch_semaphore_create(0).also { made -> repeat(permits) { dispatch_semaphore_signal(made) } }

    // Apple's semaphore does not say how many places are free or whether somebody waits, so both are counted beside it.
    private val free = AtomicInt(permits)
    private val waiting = AtomicInt(0)

    actual fun acquireUninterruptibly() { takenBy(DISPATCH_TIME_FOREVER) }
    actual fun release() {
        free.incrementAndFetch()
        dispatch_semaphore_signal(places)
    }
    actual fun availablePermits(): Int = maxOf(0, free.load())
    actual fun hasQueuedThreads(): Boolean = waiting.load() > 0

    /** Whether a place was got before [end], in Apple's own time; only who finds none free is counted as waiting. */
    internal fun takenBy(end: ULong): Boolean {
        var got = dispatch_semaphore_wait(places, DISPATCH_TIME_NOW) == 0L
        if (!got) {
            waiting.incrementAndFetch()
            got = dispatch_semaphore_wait(places, end) == 0L
            waiting.decrementAndFetch()
        }
        if (got) free.decrementAndFetch()
        return got
    }
}

actual fun Semaphore.acquiredWithin(ms: Long): Boolean = takenBy(dispatch_time(DISPATCH_TIME_NOW, ms * 1_000_000))

actual fun sleepMs(ms: Long) = NSThread.sleepForTimeInterval(ms / 1000.0)

internal actual fun zoneKnown(name: String): Boolean = NSTimeZone.timeZoneWithName(name) != null

internal actual fun zoneOffsetSeconds(name: String, epochSecond: Long): Int =
    NSTimeZone.timeZoneWithName(name)!!.secondsFromGMTForDate(NSDate.dateWithTimeIntervalSince1970(epochSecond.toDouble())).toInt()

internal actual fun systemZoneName(): String = NSTimeZone.systemTimeZone.name
