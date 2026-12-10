package com.example.erp.core

import com.example.erp.core.BoundaryWalk.Next
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in BoundaryWalk.kt; answers shaped as sir's `site_boundary_service` with S5. */
class BoundaryWalkTest {
    private val p1 = BoundaryWalk.Point(12.9716, 77.5946, 4.5, "2026-12-10 09:00:01")
    private val p2 = BoundaryWalk.Point(12.9717, 77.5947, 5.0, "2026-12-10 09:00:11")

    /** As the connection hands a refusal on: 409 and the refusal's fields as text. */
    private fun refused(code: String, vararg more: Pair<String, String?>) = Reply.Answer(409, "x", mapOf("ok" to "false", "code" to code) + more)

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, null, mapOf("ok" to "true") + fields)

    @Test
    fun w1TheArguments() {
        val args = BoundaryWalk.addArgs("FSBS-1", listOf(p1, p2), 11, seq = true)
        assertEquals("FSBS-1", args["session"])
        assertEquals("11", args["seq"])
        assertEquals(
            "[{\"latitude\":12.9716,\"longitude\":77.5946,\"accuracy_m\":4.5,\"device_captured_at\":\"2026-12-10 09:00:01\"}," +
                "{\"latitude\":12.9717,\"longitude\":77.5947,\"accuracy_m\":5,\"device_captured_at\":\"2026-12-10 09:00:11\"}]",
            args["points"],
        )
        assertFalse("an older server: no seq", "seq" in BoundaryWalk.addArgs("FSBS-1", listOf(p1), 1, seq = false))
        assertThrows(IllegalArgumentException::class.java) { BoundaryWalk.addArgs("FSBS-1", listOf(p1), 0, seq = true) }
        assertThrows(IllegalArgumentException::class.java) { BoundaryWalk.addArgs("FSBS-1", listOf(p1.copy(capturedAt = "a\"b")), 1, seq = true) }
        assertTrue(BoundaryWalk.takesSeq("3b1c4c8c58ca"))
        assertFalse(BoundaryWalk.takesSeq("af4dd9747dd0"))
        assertFalse(BoundaryWalk.takesSeq(null))
        assertEquals(mapOf("site" to "SITE-A"), BoundaryWalk.startArgs("SITE-A"))
        assertEquals(mapOf("site" to "SITE-A", "token" to "FSBT-1"), BoundaryWalk.startArgs("SITE-A", "FSBT-1"))
    }

    @Test
    fun w2PointsKept() {
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "10"), true, "S", 1, 10, 25))
        assertEquals("all kept: close", Next.Close("S"), BoundaryWalk.afterAdd(ok("count" to "25"), true, "S", 16, 10, 25))
        assertEquals("the server's count, not the batch", Next.Send("S", 8), BoundaryWalk.afterAdd(ok("count" to "7"), true, "S", 1, 10, 25))
        assertEquals("older server: the next batch", Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "7"), false, "S", 1, 10, 25))
        assertEquals(Next.Close("S"), BoundaryWalk.afterAdd(ok(), false, "S", 16, 10, 25))
    }

    @Test
    fun w3Repeated() {
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "10", "repeated" to "true"), true, "S", 1, 10, 20))
        assertEquals(Next.Close("S"), BoundaryWalk.afterAdd(ok("count" to "20", "repeated" to "true"), true, "S", 11, 10, 20))
    }

    @Test
    fun w4SeqGap() {
        assertEquals("from count + 1 by itself", Next.Send("S", 6), BoundaryWalk.afterAdd(refused("seq_gap", "count" to "5"), true, "S", 11, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(refused("seq_gap"), true, "S", 11, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.REFUSED), BoundaryWalk.afterAdd(refused("seq_gap", "count" to "5"), false, "S", 11, 10, 20))
    }

    @Test
    fun w5SeqMismatch() {
        assertEquals(Next.Stop(BoundaryWalk.MISMATCH, "S"), BoundaryWalk.afterAdd(refused("seq_mismatch", "count" to "12"), true, "S", 11, 10, 20))
    }

    @Test
    fun w6SeqInvalid() {
        assertEquals(Next.Stop(BoundaryWalk.SEQ_INVALID, "S"), BoundaryWalk.afterAdd(refused("seq_invalid", "count" to "0"), true, "S", 1, 10, 20))
    }

    @Test
    fun w7Busy() {
        for (seq in listOf(true, false)) {
            assertEquals(Next.Again, BoundaryWalk.afterAdd(refused("busy"), seq, "S", 1, 10, 20))
            assertEquals(Next.Again, BoundaryWalk.afterStart(refused("busy"), seq, 0))
        }
        assertEquals(Next.Again, BoundaryWalk.afterClose(refused("busy")))
        assertEquals(Next.Again, BoundaryWalk.afterCancel(refused("busy")))
    }

    @Test
    fun w8LostAnswer() {
        val lost = Reply.NoConnection("timeout", sent = true)
        assertEquals("the same batch again, safe with seq", Next.Send("S", 11), BoundaryWalk.afterAdd(lost, true, "S", 11, 10, 20))
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(Reply.Answer(502), true, "S", 11, 10, 20))
        assertEquals("older server: told", Next.Stop(BoundaryWalk.NOT_KNOWN), BoundaryWalk.afterAdd(lost, false, "S", 11, 10, 20))
        assertEquals("a second start names the first", Next.Again, BoundaryWalk.afterStart(lost, true, 0))
        assertEquals(Next.Stop(BoundaryWalk.NOT_KNOWN), BoundaryWalk.afterStart(lost, false, 0))
        assertEquals(Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterClose(lost))
        val unsafe = Reply.Unsafe("pin")
        assertEquals(Next.Stop(unsafe.sentence), BoundaryWalk.afterAdd(unsafe, true, "S", 11, 10, 20))
    }

    @Test
    fun w9OwnOpenSessionResumes() {
        val own = refused("session_open", "yours" to "true", "session" to "FSBS-7", "started_at" to "2026-12-10 08:50:00", "count" to "12", "may_cancel" to "true")
        assertEquals("from count + 1 by itself", Next.Send("FSBS-7", 13), BoundaryWalk.afterStart(own, true, 30))
        assertEquals("all kept already: close", Next.Close("FSBS-7"), BoundaryWalk.afterStart(own, true, 12))
        assertEquals("the phone holds fewer", Next.Stop(BoundaryWalk.POINTS_LOST, "FSBS-7"), BoundaryWalk.afterStart(own, true, 5))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "FSBS-7"), BoundaryWalk.afterStart(refused("session_open", "yours" to "true", "session" to "FSBS-7"), true, 5))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterStart(refused("session_open", "yours" to "true", "count" to "3"), true, 5))
        assertEquals("older server: told", Next.Stop(BoundaryWalk.OWN_OPEN), BoundaryWalk.afterStart(own, false, 30))
    }

    @Test
    fun w10AdminOrHrHeadMayCancel() {
        val other = refused("session_open", "yours" to "false", "session" to "FSBS-8", "count" to "40", "may_cancel" to "true")
        assertEquals(Next.AskCancel("FSBS-8"), BoundaryWalk.afterStart(other, true, 0))
        assertEquals("A walk is still open here. Cancel it?", BoundaryWalk.CANCEL_QUESTION)
        assertEquals(mapOf("session" to "FSBS-8"), BoundaryWalk.cancelArgs("FSBS-8"))
        assertEquals(Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(other, false, 0))
    }

    @Test
    fun w11SomeoneElsesWalk() {
        assertEquals(Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(refused("session_open", "yours" to "false", "count" to "40"), true, 0))
        assertEquals("no session: nothing to cancel", Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(refused("session_open", "yours" to "false", "may_cancel" to "true"), true, 0))
    }

    @Test
    fun w12Refusals() {
        for (code in listOf("too_many_tries", "token_used", "token_cancelled", "session_closed", "idle", "point_inaccurate", "not_allowed", "boundary_locked", "site_unknown", "too_many_points")) {
            assertTrue(code, BoundaryWalk.sentence(code) != BoundaryWalk.REFUSED)
        }
        assertEquals(BoundaryWalk.REFUSED, BoundaryWalk.sentence("something_new"))
        assertEquals(Next.Stop(BoundaryWalk.sentence("too_many_tries")), BoundaryWalk.afterStart(refused("too_many_tries"), true, 0))
        assertEquals(Next.Stop(BoundaryWalk.sentence("token_used")), BoundaryWalk.afterClose(refused("token_used")))
        assertEquals(Next.Stop(BoundaryWalk.sentence("token_cancelled")), BoundaryWalk.afterClose(refused("token_cancelled")))
        assertEquals(Next.Stop(BoundaryWalk.sentence("session_closed")), BoundaryWalk.afterAdd(refused("session_closed"), true, "S", 1, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.sentence("point_inaccurate"), "S"), BoundaryWalk.afterAdd(refused("point_inaccurate", "count" to "3"), true, "S", 4, 10, 20))
    }

    @Test
    fun w13Started() {
        assertEquals(Next.Send("FSBS-9", 1), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), true, 0))
        assertEquals(Next.Send("FSBS-9", 1), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), false, 0))
    }

    @Test
    fun w14CloseAndCancel() {
        assertEquals(Next.Done(BoundaryWalk.CLOSED), BoundaryWalk.afterClose(ok("site" to "SITE-A", "points" to "20", "area_m2" to "1200.5")))
        assertEquals(Next.Done(BoundaryWalk.CANCELLED), BoundaryWalk.afterCancel(ok()))
        assertEquals("already ended", Next.Done(BoundaryWalk.CANCELLED), BoundaryWalk.afterCancel(refused("session_closed")))
        assertEquals("a lost cancel is asked again", Next.Again, BoundaryWalk.afterCancel(Reply.NoConnection("x")))
    }

    @Test
    fun w15Damaged() {
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterStart(ok(), true, 0))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterAdd(ok(), true, "S", 1, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterAdd(ok("count" to "-1"), true, "S", 1, 10, 20))
    }

    /** The rows together against a pretend S5 server: a lost answer and a stopped app send no point twice and leave none out. */
    @Test
    fun aWalkAgainstAPretendServer() {
        val walk = (1..23).map { p1.copy(latitude = 12.9 + it / 10_000.0, capturedAt = "2026-12-10 09:00:%02d".format(it)) }
        val kept = mutableListOf<String>()
        var drop = 2 // the second add_points' answer is lost after it was kept
        var calls = 0
        val server = Transport { method, args, _ ->
            calls++
            when (method) {
                BoundaryWalk.START -> if (kept.isEmpty() && calls == 1) ok("session" to "S1")
                else refused("session_open", "yours" to "true", "session" to "S1", "count" to kept.size.toString(), "may_cancel" to "true")
                BoundaryWalk.ADD_POINTS -> {
                    val seq = args["seq"]!!.toInt()
                    val points = Regex("\\{[^}]*\\}").findAll(args["points"]!!).map { it.value }.toList()
                    if (seq > kept.size + 1) return@Transport refused("seq_gap", "count" to kept.size.toString())
                    points.drop(kept.size - seq + 1).forEach { kept += it }
                    if (--drop == 0) Reply.NoConnection("lost", sent = true) else ok("count" to kept.size.toString())
                }
                else -> error(method)
            }
        }
        fun run(start: Next, held: List<BoundaryWalk.Point>): Next {
            var next = start
            while (next is Next.Send) {
                val batch = held.drop(next.from - 1).take(5)
                val args = BoundaryWalk.addArgs(next.session, batch, next.from, seq = true)
                next = BoundaryWalk.afterAdd(server.call(BoundaryWalk.ADD_POINTS, args, "t"), true, next.session, next.from, batch.size, held.size)
            }
            return next
        }
        fun start(held: List<BoundaryWalk.Point>) = BoundaryWalk.afterStart(server.call(BoundaryWalk.START, BoundaryWalk.startArgs("SITE-A"), "t"), true, held.size)
        // 10 points walked; the second batch's answer is lost after it was kept, so it goes again and adds nothing.
        assertEquals(Next.Close("S1"), run(start(walk.take(10)), walk.take(10)))
        assertEquals(walk.take(10).size, kept.size)
        // The app stopped before the close; the walk went on. Started again, `start` names it and it goes on by itself.
        assertEquals(Next.Close("S1"), run(start(walk), walk))
        assertEquals(walk.size, kept.size)
        assertEquals(walk.size, kept.distinct().size)
    }
}
