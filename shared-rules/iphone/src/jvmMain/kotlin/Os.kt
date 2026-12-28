package com.example.erp.core.platform

// The checking computer's side (../../../build.gradle.kts): only for the tests that compare the iPhone's half with Java.

internal actual typealias ReentrantLock = java.util.concurrent.locks.ReentrantLock
actual typealias Semaphore = java.util.concurrent.Semaphore
actual fun Semaphore.acquiredWithin(ms: Long): Boolean = tryAcquire(ms, java.util.concurrent.TimeUnit.MILLISECONDS)

actual fun sleepMs(ms: Long) = Thread.sleep(ms)

internal actual fun zoneKnown(name: String): Boolean = name in java.time.ZoneId.getAvailableZoneIds()
internal actual fun zoneOffsetSeconds(name: String, epochSecond: Long): Int = java.time.ZoneId.of(name).rules.getOffset(java.time.Instant.ofEpochSecond(epochSecond)).totalSeconds
internal actual fun systemZoneName(): String = java.time.ZoneId.systemDefault().id
