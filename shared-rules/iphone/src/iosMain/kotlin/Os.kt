@file:OptIn(ExperimentalForeignApi::class)

package com.example.erp.core.platform

import kotlinx.cinterop.ExperimentalForeignApi
import platform.Foundation.NSDate
import platform.Foundation.NSRecursiveLock
import platform.Foundation.NSThread
import platform.Foundation.NSTimeZone
import platform.Foundation.dateWithTimeIntervalSince1970
import platform.Foundation.systemTimeZone
import platform.Foundation.timeZoneWithName
import platform.darwin.DISPATCH_TIME_FOREVER
import platform.darwin.dispatch_semaphore_create
import platform.darwin.dispatch_semaphore_signal
import platform.darwin.dispatch_semaphore_wait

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
    actual fun acquireUninterruptibly() { dispatch_semaphore_wait(places, DISPATCH_TIME_FOREVER) }
    actual fun release() { dispatch_semaphore_signal(places) }
}

actual fun sleepMs(ms: Long) = NSThread.sleepForTimeInterval(ms / 1000.0)

internal actual fun zoneKnown(name: String): Boolean = NSTimeZone.timeZoneWithName(name) != null

internal actual fun zoneOffsetSeconds(name: String, epochSecond: Long): Int =
    NSTimeZone.timeZoneWithName(name)!!.secondsFromGMTForDate(NSDate.dateWithTimeIntervalSince1970(epochSecond.toDouble())).toInt()

internal actual fun systemZoneName(): String = NSTimeZone.systemTimeZone.name
