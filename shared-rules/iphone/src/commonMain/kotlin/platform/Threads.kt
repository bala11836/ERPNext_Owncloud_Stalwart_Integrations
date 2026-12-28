@file:OptIn(ExperimentalUuidApi::class, ExperimentalTime::class)

package com.example.erp.core.platform

import kotlin.time.Clock
import kotlin.time.ExperimentalTime
import kotlin.time.TimeSource
import kotlin.uuid.ExperimentalUuidApi
import kotlin.uuid.Uuid

// The iPhone's half of `core/platform/Threads.kt`.

/** A lock that the thread holding it may take again. */
internal expect class ReentrantLock() {
    fun lock()
    fun unlock()
}

/** [permits] places; the longest waiting comes first where the system offers it. */
expect class Semaphore(permits: Int, fair: Boolean) {
    fun acquireUninterruptibly()
    fun release()
    fun availablePermits(): Int
    fun hasQueuedThreads(): Boolean
}

/** Waits for a place at most [ms]; false: none came free in that time, and none was taken. */
expect fun Semaphore.acquiredWithin(ms: Long): Boolean

expect fun sleepMs(ms: Long)

/** A map several threads share: one lock around Kotlin's own map, with the calls the rules make. */
class ConcurrentHashMap<K : Any, V : Any> {
    private val lock = ReentrantLock()
    private val map = HashMap<K, V>()

    private inline fun <R> held(block: () -> R): R {
        lock.lock()
        try {
            return block()
        } finally {
            lock.unlock()
        }
    }

    operator fun get(key: K): V? = held { map[key] }
    operator fun set(key: K, value: V) = held { map[key] = value }
    fun remove(key: K): V? = held { map.remove(key) }
    fun remove(key: K, value: V): Boolean = held { (map[key] == value).also { if (it) map.remove(key) } }
    fun clear() = held { map.clear() }

    /** What is in the map; Java's view of it, with the one call the rules make. */
    val values: Values get() = Values()
    inner class Values internal constructor() {
        fun removeIf(gone: (V) -> Boolean): Boolean = held { map.values.removeAll(gone) }
    }
    fun merge(key: K, value: V, both: (V, V) -> V): V = held { (map[key]?.let { both(it, value) } ?: value).also { map[key] = it } }
}

/** Where random numbers come from; the app passes the phone's secure source. */
typealias RandomSource = kotlin.random.Random

/** Numbers in [0, 1) from the phone's secure source: 53 of the random bits of a UUID, which Kotlin takes from it. */
fun secureDoubles(): () -> Double = { Uuid.random().toLongs { _, low -> (low and ((1L shl 53) - 1)) * (1.0 / (1L shl 53)) } }

/** A new random UUID in its usual written form. */
fun newUuid(): String = Uuid.random().toString()

private val START = TimeSource.Monotonic.markNow()

/** A clock that only goes forward, in nanoseconds from any start; only differences mean something. */
fun steadyNanos(): Long = START.elapsedNow().inWholeNanoseconds

/** The phone's own clock, in milliseconds since 1970. */
fun wallMs(): Long = Clock.System.now().toEpochMilliseconds()
