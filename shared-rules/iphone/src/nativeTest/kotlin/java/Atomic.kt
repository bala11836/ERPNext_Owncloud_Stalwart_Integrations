@file:OptIn(ExperimentalAtomicApi::class)

package java.util.concurrent.atomic

import kotlin.concurrent.atomics.AtomicInt
import kotlin.concurrent.atomics.ExperimentalAtomicApi
import kotlin.concurrent.atomics.decrementAndFetch
import kotlin.concurrent.atomics.incrementAndFetch

class AtomicInteger(value: Int = 0) {
    private val held = AtomicInt(value)
    fun get(): Int = held.load()
    fun incrementAndGet(): Int = held.incrementAndFetch()
    fun decrementAndGet(): Int = held.decrementAndFetch()
    fun accumulateAndGet(other: Int, both: (Int, Int) -> Int): Int {
        while (true) {
            val now = held.load()
            val next = both(now, other)
            if (held.compareAndSet(now, next)) return next
        }
    }
}
