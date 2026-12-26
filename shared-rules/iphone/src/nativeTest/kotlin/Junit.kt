package org.junit

// The rules' tests (../../../../../src/test) are written for JUnit and run on both phones as they are. On the iPhone these few
// names stand for JUnit's: the annotation of Kotlin's own test library and the checks the tests use, message first.

typealias Test = kotlin.test.Test
typealias After = kotlin.test.AfterTest

object Assert {
    fun fail(message: String? = null): Nothing = throw AssertionError(message ?: "failed")
    private fun need(right: Boolean, message: String?, what: () -> String) { if (!right) fail((message?.plus(" ") ?: "") + what()) }

    fun assertTrue(condition: Boolean) = need(condition, null) { "is not true" }
    fun assertTrue(message: String?, condition: Boolean) = need(condition, message) { "is not true" }
    fun assertFalse(condition: Boolean) = need(!condition, null) { "is not false" }
    fun assertFalse(message: String?, condition: Boolean) = need(!condition, message) { "is not false" }
    fun assertNull(value: Any?) = need(value == null, null) { "expected null but was:<$value>" }
    fun assertNull(message: String?, value: Any?) = need(value == null, message) { "expected null but was:<$value>" }
    fun assertNotNull(value: Any?) = need(value != null, null) { "is null" }
    fun assertNotNull(message: String?, value: Any?) = need(value != null, message) { "is null" }
    fun assertSame(expected: Any?, actual: Any?) = need(expected === actual, null) { "is not the same object" }
    fun assertSame(message: String?, expected: Any?, actual: Any?) = need(expected === actual, message) { "is not the same object" }
    fun assertNotEquals(unexpected: Any?, actual: Any?) = need(unexpected != actual, null) { "should be another value: $actual" }
    fun assertNotEquals(message: String?, unexpected: Any?, actual: Any?) = need(unexpected != actual, message) { "should be another value: $actual" }

    fun assertEquals(expected: Any?, actual: Any?) = assertEquals(null, expected, actual)
    fun assertEquals(message: String?, expected: Any?, actual: Any?) = need(expected == actual, message) { "expected:<$expected> but was:<$actual>" }
    fun assertEquals(expected: Long, actual: Long) = assertEquals(null, expected, actual)
    fun assertEquals(message: String?, expected: Long, actual: Long) = need(expected == actual, message) { "expected:<$expected> but was:<$actual>" }
    fun assertEquals(expected: Double, actual: Double, delta: Double) = assertEquals(null, expected, actual, delta)
    fun assertEquals(message: String?, expected: Double, actual: Double, delta: Double) =
        need(expected.compareTo(actual) == 0 || kotlin.math.abs(expected - actual) <= delta, message) { "expected:<$expected> but was:<$actual>" }
    fun assertEquals(expected: Float, actual: Float, delta: Float) = assertEquals(null, expected, actual, delta)
    fun assertEquals(message: String?, expected: Float, actual: Float, delta: Float) =
        need(expected.compareTo(actual) == 0 || kotlin.math.abs(expected - actual) <= delta, message) { "expected:<$expected> but was:<$actual>" }

    fun assertArrayEquals(expected: ByteArray?, actual: ByteArray?) = assertArrayEquals(null, expected, actual)
    fun assertArrayEquals(message: String?, expected: ByteArray?, actual: ByteArray?) =
        need(expected.contentEquals(actual), message) { "expected:<${expected?.toList()}> but was:<${actual?.toList()}>" }
    fun assertArrayEquals(expected: FloatArray, actual: FloatArray, delta: Float) {
        need(expected.size == actual.size, null) { "another length" }
        for (i in expected.indices) assertEquals("[$i]", expected[i], actual[i], delta)
    }

    fun <T : Throwable> assertThrows(kind: com.example.erp.core.Class<T>, code: () -> Unit): T = assertThrows(null, kind, code)

    @Suppress("UNCHECKED_CAST")
    fun <T : Throwable> assertThrows(message: String?, kind: com.example.erp.core.Class<T>, code: () -> Unit): T {
        try {
            code()
        } catch (e: Throwable) {
            need(kind.of.isInstance(e), message) { "threw $e instead of ${kind.of.simpleName}" }
            return e as T
        }
        fail((message?.plus(" ") ?: "") + "threw nothing instead of ${kind.of.simpleName}")
    }
}
