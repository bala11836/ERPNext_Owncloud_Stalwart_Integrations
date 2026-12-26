package com.example.erp.core

import kotlin.test.Test
import kotlin.test.assertEquals

/** The rows of `TasksRows` in one test: Kotlin's own tests take no parameters, as JUnit's do. */
class TasksPathTest {
    @Test
    @Suppress("UNCHECKED_CAST")
    fun everyRow() {
        val rows = TasksRows.rows()
        assertEquals(75, rows.map { it[0] }.toSet().size)
        assertEquals(emptyList(), rows.mapNotNull { (row, run, expected) -> (run as () -> Any?)().let { if (it == expected) null else "$row: expected $expected but was $it" } })
    }
}
