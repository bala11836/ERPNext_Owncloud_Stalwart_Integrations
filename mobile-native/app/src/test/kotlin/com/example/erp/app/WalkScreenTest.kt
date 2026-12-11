package com.example.erp.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.BoundaryWalk
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The walk screen (b91, cleanup 3.56 a) against a pretend S5 server: points from the phone's place while the page is
 * open (a rough or made-up place said and left out), sent in order with `seq`, a lost answer sent again by itself, a
 * walk kept on the phone going on after a stop, the close signed once, a zone walk renamed, a cancel.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class WalkScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val SETTINGS = """{"point_accuracy_m": 20.0, "max_points": 500, "min_area_m2": 100.0, "max_area_m2": 50000000.0}"""
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>)

    private val sent = CopyOnWriteArrayList<Sent>()

    /** Answers given first, before the pretend server's own. */
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signedDocs = CopyOnWriteArrayList<String>()

    /** What the pretend server keeps of the open walk. */
    @Volatile
    private var serverCount = 0

    @Volatile
    private var stored: String? = null

    private val reader = Transport { method, _, _ ->
        when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "walker@example.com", "contract" to "3b1c4c8c58ca"))
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Sent(method, args)
        answers.poll() ?: when (method) {
            BoundaryWalk.START -> Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-1", "settings" to SETTINGS))
            BoundaryWalk.ADD_POINTS -> {
                serverCount = maxOf(serverCount, args.getValue("seq")!!.toInt() - 1 + JSONArray(args["points"]).length())
                Reply.Answer(200, fields = mapOf("ok" to "true", "count" to serverCount.toString()))
            }
            BoundaryWalk.CLOSE -> Reply.Answer(200, fields = mapOf("ok" to "true", "site" to "SITE-A", "points" to serverCount.toString(), "area_m2" to "1200.0"))
            BoundaryWalk.CANCEL -> Reply.Answer(200, fields = mapOf("ok" to "true"))
            else -> Reply.Answer(404)
        }
    }

    private val server = ServerWalk(
        reader, writer, Tracer(), user = { "walker@example.com" }, grants = { emptyList() },
        load = { stored }, save = { stored = it; true },
        sign = { _, signed, done -> signedDocs += signed; done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) },
    )

    /** The fixes the phone gives, one per reading; none left: the reading waits. */
    private val fixes = ConcurrentLinkedQueue<PlaceRead>()

    @Volatile
    private var waiting: ((PlaceRead) -> Unit)? = null
    private val place = PlaceReader { done -> fixes.poll()?.let(done) ?: run { waiting = done } }

    /** One more fix: to the reading that waits, or queued for the next. */
    private fun give(read: PlaceRead) {
        val reading = waiting
        if (reading == null) fixes += read else {
            waiting = null
            compose.runOnUiThread { reading(read) }
        }
    }

    /** A fix [step] times 11 m north of the start. */
    private fun fix(step: Int, accuracyM: Double = 5.0, mock: Boolean = false) =
        PlaceRead.Fix(12.9716 + step * 0.0001, 77.5946, accuracyM, LocalDateTime.of(2026, 12, 10, 9, 0, step), mock)

    @Before
    fun start() {
        Recover.reset()
        Recover.known(true)
    }

    @After
    fun end() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun show(zone: Boolean = false) = compose.setContent {
        ErpTheme(Palettes.LIGHT) { WalkPage(server, "SITE-A", "Site A", zone, place, onBack = {}) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun type(label: String, text: String) {
        waitFor(label)
        val field = reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true)))
        field.performTextClearance()
        field.performTextInput(text)
    }

    private fun tapTargets(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    private fun sentPoints(): List<Pair<Int, Int>> = sent.filter { it.method == BoundaryWalk.ADD_POINTS }.map { it.args.getValue("seq")!!.toInt() to JSONArray(it.args["points"]).length() }

    private fun walkAndSave() {
        show()
        shown(WALK_WHAT)
        tapTargets("before the walk")
        fixes += listOf(fix(0), fix(1), fix(1, accuracyM = 35.0), fix(2, mock = true), fix(2), fix(3))
        tap("Start the walk")
        shown("Points: 4")
        shown("All points are sent.")
        shown("Distance so far: 33 m")
        tapTargets("walking")
        // Every point once, in walking order, each batch from the next walking number.
        val batches = sentPoints()
        assertEquals((1..4).toList(), batches.flatMap { (from, n) -> (from until from + n).toList() })
        tap("Finish the walk")
        tap("Save with your fingerprint")
        shown(BoundaryWalk.CLOSED)
        val close = sent.single { it.method == BoundaryWalk.CLOSE }
        assertEquals("FSBS-1", close.args["session"])
        assertEquals("AQID", close.args["signature"])
        val doc = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.single()), Charsets.UTF_8))
        assertEquals(close.args["signed"], signedDocs.single())
        assertEquals("walker@example.com", doc.getString("user"))
        assertEquals("SITE-A", doc.getString("site"))
        assertEquals("FSBS-1", doc.getString("session"))
        val rows = doc.getJSONArray("points")
        assertEquals(4, rows.length())
        assertEquals(1, rows.getJSONArray(0).getInt(0))
        assertEquals("2026-12-10 09:00:03", rows.getJSONArray(3).getString(4))
        assertNull("a saved walk is no longer kept on the phone", stored)
    }

    @Test
    fun aWalkIsRecordedSentInOrderAndSavedWithOneSignature() = walkAndSave()

    @Test
    @Config(fontScale = 2.0f)
    fun aWalkAtDoubleFontSize() = walkAndSave()

    @Test
    fun aRoughOrMadeUpPlaceIsSaidAndLeftOut() {
        show()
        fixes += fix(0, accuracyM = 35.0)
        tap("Start the walk")
        shown("This phone's place is known only within 35 m; a point must be within 20 m.")
        shown("Points: 0")
        give(fix(0, mock = true))
        shown(BoundaryWalk.MADE_UP)
        assertTrue(sentPoints().isEmpty())
    }

    @Test
    fun aLostAnswerIsSentAgainByItself() {
        show()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-1", "settings" to SETTINGS))
        answers += Reply.NoConnection("timeout", sent = true)
        fixes += fix(0)
        tap("Start the walk")
        shown("No answer yet. The points are kept on this phone and are sent by themselves.")
        assertEquals(listOf(1 to 1), sentPoints())
        passNow()
        shown("All points are sent.")
        assertEquals("the same batch again, with its seq", listOf(1 to 1, 1 to 1), sentPoints())
    }

    @Test
    fun aWalkKeptOnThePhoneGoesOnAfterTheAppWasStopped() {
        val held = JSONArray((0..2).map { JSONArray().put(12.9716 + it * 0.0001).put(77.5946).put(5.0).put("2026-12-10 09:00:0$it") })
        stored = JSONObject().put("site", "SITE-A").put("label", "Site A").put("zone_walk", false).put("zone", JSONObject.NULL).put("session", "FSBS-1")
            .put("accuracy_m", 20.0).put("max_points", 500).put("points", held).put("signed", JSONObject.NULL).put("signature", JSONObject.NULL).toString()
        serverCount = 2
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "session_open", "yours" to "true", "session" to "FSBS-1", "count" to "2"))
        show()
        shown("A walk is kept on this phone: 3 points")
        tap("Go on with the walk")
        shown("All points are sent.")
        assertEquals("only point 3, after the 2 the server kept", listOf(3 to 1), sentPoints())
        shown("Points: 3")
    }

    @Test
    fun aZoneWalkWhoseNameWasTakenIsSavedUnderANewName() {
        show(zone = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        assertEquals("Camp", sent.first { it.method == BoundaryWalk.START }.args["zone"])
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        answers += Reply.Answer(409, "taken", mapOf("ok" to "false", "code" to "zone_label_taken", "walk_open" to "true"))
        tap("Save with your fingerprint")
        shown("This site already has a zone with this name. Choose another name.")
        type("New name of the zone", "Camp 2")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Proposed"))
        tap("Save with this name")
        shown(BoundaryWalk.ZONE_PROPOSED)
        val closes = sent.filter { it.method == BoundaryWalk.CLOSE }
        assertEquals(listOf("Camp", "Camp 2"), closes.map { it.args["zone"] })
        assertEquals("the same signed close, one fingerprint", 1, signedDocs.size)
        assertEquals(closes[0].args["signed"], closes[1].args["signed"])
    }

    @Test
    fun aWalkIsCancelledAfterAQuestion() {
        show()
        fixes += fix(0)
        tap("Start the walk")
        shown("Points: 1")
        tap("Cancel the walk")
        shown("Every point recorded is thrown away.")
        tap("Yes, cancel the walk")
        shown(BoundaryWalk.CANCELLED)
        assertEquals(mapOf("session" to "FSBS-1"), sent.single { it.method == BoundaryWalk.CANCEL }.args)
        assertNull(stored)
    }
}
