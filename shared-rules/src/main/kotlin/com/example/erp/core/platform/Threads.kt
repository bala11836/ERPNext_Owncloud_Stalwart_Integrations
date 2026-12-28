package com.example.erp.core.platform

import java.security.SecureRandom

// Clocks, waiting, random numbers and what several threads share: the one place in the rules that names `java.util.concurrent`,
// `System`, `Thread` and Java's random numbers (docs/iphone-map.md).

typealias ConcurrentHashMap<K, V> = java.util.concurrent.ConcurrentHashMap<K, V>
typealias Semaphore = java.util.concurrent.Semaphore

/** Waits for a place at most [ms]; false: none came free in that time, and none was taken. */
fun Semaphore.acquiredWithin(ms: Long): Boolean = tryAcquire(ms, java.util.concurrent.TimeUnit.MILLISECONDS)

/** Where random numbers come from; the app passes the phone's secure source. */
typealias RandomSource = java.util.Random

/** Numbers in [0, 1) from the phone's secure source, safe on every thread. */
fun secureDoubles(): () -> Double = SecureRandom()::nextDouble

/** A clock that only goes forward, in nanoseconds from any start; only differences mean something. */
fun steadyNanos(): Long = System.nanoTime()

/** The phone's own clock, in milliseconds since 1970. */
fun wallMs(): Long = System.currentTimeMillis()

fun sleepMs(ms: Long) = Thread.sleep(ms)
