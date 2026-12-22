package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The admin's start page, one test per row of AdminConsole's path table. */
class AdminConsoleTest {
    private val now = LocalDateTime.of(2026, 12, 22, 12, 0)
    private val all = AdminQueue.entries

    private fun read(vararg since: LocalDateTime?): Part<List<LocalDateTime?>> = Part.Shown(since.toList())

    @Test
    fun ac1EightGroupsWithEachJobOnce() {
        assertEquals(8, AdminGroup.entries.size)
        assertEquals(AdminJob.entries.toSet(), AdminGroup.entries.flatMap { it.jobs }.toSet())
        assertEquals(AdminJob.entries.size, AdminGroup.entries.sumOf { it.jobs.size })
        assertTrue("a queue leads to a job the app has", all.all { it.job.ready })
    }

    @Test
    fun ac2WhatWaitsOldestFirst() {
        val rows = AdminConsole.needsYou(
            all,
            mapOf(
                AdminQueue.ACCESS to read(now.minusHours(19), now.minusHours(2), null),
                AdminQueue.ZONES to read(null),
                AdminQueue.EXCEPTIONS to read(now.minusDays(3)),
                AdminQueue.REMOVED to read(now.minusDays(5), now.minusDays(6)),
            ),
            now,
        )
        assertEquals(listOf(AdminQueue.REMOVED, AdminQueue.EXCEPTIONS, AdminQueue.ACCESS, AdminQueue.ZONES), rows.map { it.queue })
        assertEquals(listOf("2 removed, the oldest for 6 days", "1 waiting for 3 days", "3 waiting, the oldest for 19 h", "1 waiting"), rows.map { it.words })
        assertEquals("only just now", "2 waiting", AdminQueue.ACCESS.words(2, now, now))
        assertEquals("the server's own limit reached", "500 or more waiting", AdminQueue.ACCESS.words(500, null, now))
    }

    @Test
    fun ac3NotReadableIsNeverNone() {
        val rows = AdminConsole.needsYou(all, all.associateWith { if (it == AdminQueue.ZONES) Part.Missing(Why.NO_CONNECTION) else read() }, now)
        assertEquals(AdminQueue.ZONES to QueueState.UNREADABLE, rows.first().let { it.queue to it.state })
        assertEquals("Could not be read", rows.first().words)
        assertFalse(AdminConsole.nothing(rows))
        // After what waits, before what is empty.
        val mixed = AdminConsole.needsYou(all, mapOf(AdminQueue.ACCESS to Part.Missing(Why.UNREADABLE), AdminQueue.ZONES to read(), AdminQueue.EXCEPTIONS to read(now)), now)
        assertEquals(listOf(QueueState.WAITING, QueueState.UNREADABLE, QueueState.READING, QueueState.NONE), mixed.map { it.state })
    }

    @Test
    fun ac4NothingWaiting() {
        val rows = AdminConsole.needsYou(all, all.associateWith { read() }, now)
        assertTrue(AdminConsole.nothing(rows))
        assertEquals(listOf("None waiting", "None waiting", "None waiting", "None removed"), rows.map { it.words })
        assertFalse("still being read", AdminConsole.nothing(AdminConsole.needsYou(all, all.associateWith { read() } - AdminQueue.ACCESS, now)))
        assertFalse("no queue at all", AdminConsole.nothing(emptyList()))
    }

    @Test
    fun ac5AGroupsCount() {
        val reads = mapOf(AdminQueue.ACCESS to read(now, now), AdminQueue.EXCEPTIONS to read(), AdminQueue.REMOVED to read(now))
        assertEquals("2 waiting", AdminConsole.waitingIn(AdminGroup.PEOPLE, all, reads))
        assertNull("none", AdminConsole.waitingIn(AdminGroup.APPROVALS, all, reads))
        assertNull("not read yet", AdminConsole.waitingIn(AdminGroup.SITES, all, reads))
        assertNull("not readable", AdminConsole.waitingIn(AdminGroup.SITES, all, mapOf(AdminQueue.ZONES to Part.Missing(Why.UNREADABLE))))
        assertNull("a removed phone waits for nobody", AdminConsole.waitingIn(AdminGroup.PHONES, all, reads))
    }

    @Test
    fun ac6TheSearch() {
        assertEquals(listOf(AdminJob.PEOPLE), AdminConsole.search(" ROLE  block "))
        assertTrue(AdminJob.RECEIVERS in AdminConsole.search("receiver"))
        assertEquals(emptyList<AdminJob>(), AdminConsole.search("  "))
        assertEquals(emptyList<AdminJob>(), AdminConsole.search("bulldozer"))
    }
}
