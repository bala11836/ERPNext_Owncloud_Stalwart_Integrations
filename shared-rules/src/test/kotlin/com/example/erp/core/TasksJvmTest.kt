package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

/** One test per row of the path table ([TasksRows]), each named by its row. For the iPhone: `TasksPathTest` in `iphone/src/nativeTest`. */
@RunWith(Parameterized::class)
class TasksPathTest(private val row: String, private val run: () -> Any?, private val expected: Any?) {
    @Test
    fun row() = assertEquals(row, expected, run())

    companion object {
        @JvmStatic
        @Parameterized.Parameters(name = "{0}")
        fun rows(): List<Array<Any?>> = TasksRows.rows()
    }
}
