@file:OptIn(ExperimentalAtomicApi::class)

package java.util.concurrent

import com.example.erp.core.platform.sleepMs
import com.example.erp.core.platform.steadyNanos
import kotlin.concurrent.atomics.AtomicInt
import kotlin.concurrent.atomics.ExperimentalAtomicApi
import kotlin.concurrent.atomics.decrementAndFetch

enum class TimeUnit(internal val ms: Long) { MILLISECONDS(1), SECONDS(1_000) }

class CountDownLatch(count: Int) {
    private val left = AtomicInt(count)
    val count: Long get() = maxOf(0, left.load()).toLong()
    fun countDown() { left.decrementAndFetch() }
    fun await(time: Long, unit: TimeUnit): Boolean {
        val until = steadyNanos() + time * unit.ms * 1_000_000
        while (left.load() > 0) if (steadyNanos() < until) sleepMs(1) else return false
        return true
    }
}
