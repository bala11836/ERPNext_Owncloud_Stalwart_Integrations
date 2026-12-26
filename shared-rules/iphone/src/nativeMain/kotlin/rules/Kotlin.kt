package com.example.erp.core

import com.example.erp.core.platform.ReentrantLock
import com.example.erp.core.platform.notBuilt
import kotlin.reflect.KClass

// Names of Kotlin's JVM half that the shared rules (../src) use without an import. They stand in the rules' own package, so
// the rules compile for the iPhone as they are and the Android files do not change.

typealias Volatile = kotlin.concurrent.Volatile

private val ONE_LOCK = ReentrantLock()

// ponytail: one lock for every `synchronized` in the rules (each holds it for a few map or number steps); a lock per object if it ever shows in a profile.
internal inline fun <R> synchronized(@Suppress("UNUSED_PARAMETER") lock: Any, block: () -> R): R {
    takeOneLock()
    try {
        return block()
    } finally {
        giveOneLock()
    }
}

@PublishedApi
internal fun takeOneLock() = ONE_LOCK.lock()

@PublishedApi
internal fun giveOneLock() = ONE_LOCK.unlock()

@kotlin.native.concurrent.ThreadLocal
private val VALUES = HashMap<Any, Any>()

/** A value of its own for each thread. */
internal class ThreadLocal<T : Any> {
    @Suppress("UNCHECKED_CAST")
    fun get(): T? = VALUES[this] as T?
    fun set(value: T) { VALUES[this] = value }
    fun remove() { VALUES.remove(this) }
}

internal class JavaClass(kind: KClass<*>) {
    val simpleName: String = kind.simpleName.orEmpty()
}

internal val Any.javaClass: JavaClass get() = JavaClass(this::class)

/** The lines of an error report: an iPhone's error has other ones, so the report of a stopped app is not built yet. */
internal class StackTraceElement private constructor(val className: String, val methodName: String, val fileName: String?, val lineNumber: Int, val isNativeMethod: Boolean)

internal val Throwable.stackTrace: Array<StackTraceElement> get() = notBuilt("the lines of an error report")
internal val JavaClass.name: String get() = notBuilt("the lines of an error report")

/** By the letters' numbers, as Java sorts texts. */
internal fun <V> Map<String, V>.toSortedMap(): Map<String, V> = entries.sortedBy { it.key }.associate { it.key to it.value }

internal fun StringBuilder.appendCodePoint(cp: Int): StringBuilder = append(Character.toChars(cp).concatToString())

internal fun String.codePoints(): List<Int> = letterNumbers()
