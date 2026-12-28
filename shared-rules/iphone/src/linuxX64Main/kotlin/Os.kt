@file:OptIn(ExperimentalForeignApi::class)

package com.example.erp.core.platform

import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.alloc
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.nativeHeap
import kotlinx.cinterop.ptr
import kotlinx.cinterop.value
import platform.posix.F_OK
import platform.posix.PTHREAD_MUTEX_RECURSIVE
import platform.posix.access
import platform.posix.localtime_r
import platform.posix.pthread_mutex_init
import platform.posix.pthread_mutex_lock
import platform.posix.pthread_mutex_t
import platform.posix.pthread_mutex_unlock
import platform.posix.pthread_mutexattr_init
import platform.posix.pthread_mutexattr_settype
import platform.posix.pthread_mutexattr_t
import platform.posix.setenv
import platform.posix.time_tVar
import platform.posix.tm
import platform.posix.tzset
import platform.posix.usleep

// The checking computer's side: the rules run here as the iPhone's compiler makes them, without a Mac. Never part of an app.

internal actual class ReentrantLock {
    private val lock = nativeHeap.alloc<pthread_mutex_t>()

    init {
        memScoped {
            val kind = alloc<pthread_mutexattr_t>()
            pthread_mutexattr_init(kind.ptr)
            pthread_mutexattr_settype(kind.ptr, PTHREAD_MUTEX_RECURSIVE.toInt())
            pthread_mutex_init(lock.ptr, kind.ptr)
        }
    }

    actual fun lock() { pthread_mutex_lock(lock.ptr) }
    actual fun unlock() { pthread_mutex_unlock(lock.ptr) }
}

actual class Semaphore actual constructor(permits: Int, @Suppress("UNUSED_PARAMETER") fair: Boolean) {
    private val lock = ReentrantLock()
    private var free = permits
    private var waiting = 0

    actual fun acquireUninterruptibly() { takenBy(Long.MAX_VALUE) }
    actual fun release() = held { free++; Unit }
    actual fun availablePermits(): Int = held { free }
    actual fun hasQueuedThreads(): Boolean = held { waiting > 0 }

    /** Whether a place was got before [end] on the steady clock; only who finds none free is counted as waiting. */
    internal fun takenBy(end: Long): Boolean {
        if (taken()) return true
        held { waiting++ }
        var got = false
        while (!got && steadyNanos() < end) {
            usleep(1_000u)
            got = taken()
        }
        held { waiting-- }
        return got
    }

    private fun taken(): Boolean = held { (free > 0).also { if (it) free-- } }

    private inline fun <R> held(block: () -> R): R {
        lock.lock()
        try {
            return block()
        } finally {
            lock.unlock()
        }
    }
}

actual fun Semaphore.acquiredWithin(ms: Long): Boolean = takenBy(steadyNanos() + ms * 1_000_000)

actual fun sleepMs(ms: Long) { usleep((ms * 1000).toUInt()) }

internal actual fun zoneKnown(name: String): Boolean = Regex("[A-Za-z0-9_+/-]+").matches(name) && access("/usr/share/zoneinfo/$name", F_OK) == 0

internal actual fun zoneOffsetSeconds(name: String, epochSecond: Long): Int = memScoped {
    setenv("TZ", name, 1)
    tzset()
    val at = alloc<time_tVar>().apply { value = epochSecond }
    val read = alloc<tm>()
    localtime_r(at.ptr, read.ptr)
    read.tm_gmtoff.toInt()
}

internal actual fun systemZoneName(): String = "UTC"
