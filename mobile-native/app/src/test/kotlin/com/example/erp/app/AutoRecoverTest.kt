package com.example.erp.app

import androidx.compose.foundation.layout.Column
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import com.example.erp.core.Attendance
import com.example.erp.core.CheckInSite
import com.example.erp.core.Cockpit
import com.example.erp.core.Fence
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnFacts
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.RequestProgress
import com.example.erp.core.RequestStatus
import com.example.erp.core.SaveResult
import com.example.erp.core.SiteShift
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDateTime
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** One recovery pass now, as the app's watcher gives it after the app came to the front (tests of other screens too). */
internal fun passNow() {
    val at = Recover.clock() + 10_000
    Recover.clock = { at }
    Recover.arrived()
    Recover.tick(open = true)
    // The pass was written from the test's thread: hand it to Compose at once, as the app's main thread does.
    androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
}

/**
 * b42: the recovery pass against pretend servers: a screen that could not read reads again without a tap when the
 * connection returns; a refusal keeps its "Try again"; a locked app reads and sends nothing; a lost answer is settled by
 * `request_status` alone, never by a second send; the place is asked for again by itself.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AutoRecoverTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private var clock = 1_000_000L

    @Before
    fun start() {
        Recover.reset()
        Recover.clock = { clock }
        Recover.known(true)
    }

    @After
    fun end() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tick(open: Boolean = true) {
        Recover.tick(open)
        compose.waitForIdle()
    }

    // ---- A screen that could not read (Cockpit's figures, through the real ServerCockpit).

    @Volatile
    private var list: Reply = Reply.NoConnection("no signal")
    private val calls = CopyOnWriteArrayList<String>()
    private val cockpit = ServerCockpit(Transport { method, _, _ -> calls += method; if (method == Cockpit.CARDS) list else Reply.Answer(500) }, openWeb = { true })

    private fun figures() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Why.NO_CONNECTION.sentence)
    }

    private fun reads() = calls.count { it == Cockpit.CARDS }

    @Test
    fun theConnectionReturnsAndTheScreenReadsAgainWithoutATap() {
        figures()
        waitFor(Recovery.BY_ITSELF)
        absent("Try again")
        assertEquals(1, reads())
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        Recover.network(false)
        Recover.network(true)
        clock += 1_999
        tick()
        assertEquals("not before the network settled", 1, reads())
        clock += 1
        tick()
        waitFor("No figures are set up for you.")
        assertEquals(2, reads())
    }

    @Test
    fun aRefusalKeepsItsTryAgainAndIsNotReadByItself() {
        list = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Why.NOT_ALLOWED.sentence)
        waitFor("Try again")
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(1, reads())
    }

    @Test
    fun stillFailingIsTriedAfterFiveFifteenAndSixtySecondsThenTheQuietTryAgainShows() {
        figures()
        Recover.arrived()
        tick()
        waitFor(Why.NO_CONNECTION.sentence)
        val counts = mutableListOf<Int>()
        for (wait in listOf(5_000L, 15_000L, 60_000L)) {
            tick()
            clock += wait - 1
            tick()
            counts += reads()
            clock += 1
            tick()
            waitFor(Why.NO_CONNECTION.sentence)
            counts += reads()
        }
        assertEquals(listOf(2, 3, 3, 4, 4, 5), counts)
        tick()
        waitFor("Try again")
        assertTrue(Recover.slow)
        // The quiet button reads too.
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        compose.onNode(hasText("Try again") and hasClickAction()).performClick()
        waitFor("No figures are set up for you.")
    }

    @Test
    fun aLockedAppReadsNothing() {
        figures()
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        Recover.network(false)
        Recover.network(true)
        Recover.arrived()
        for (step in 1..10) {
            clock += 60_000
            tick(open = false)
        }
        assertEquals(1, reads())
        // Unlocked: what was due goes.
        tick(open = true)
        waitFor("No figures are set up for you.")
    }

    // ---- A lost answer and the place, on My attendance.

    private val now = LocalDateTime.of(2026, 12, 6, 9, 0)
    private val site = CheckInSite("SITE-A", "Site A", Fence(17.0, 78.0, 100.0, 50.0), listOf(SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", now.toLocalDate())), "SHIFT-DAY", selfPhotoRequired = false)
    private val inside = PlaceRead.Fix(17.0, 78.0, 8.0, now)
    private val rough = PlaceRead.Fix(17.0, 78.0, 80.0, now)
    private val saves = CopyOnWriteArrayList<String>()
    private val signs = CopyOnWriteArrayList<String>()
    private val places = ArrayDeque<PlaceRead>()
    private var placeReads = 0
    private var refreshed = 0

    @Volatile
    private var status: RequestStatus? = RequestStatus(true, RequestProgress.IN_PROGRESS, 90)
    private val asked = CopyOnWriteArrayList<String>()

    private fun actions() = AttendanceActions(
        sign = { what, done -> signs += what; done(true, null) },
        save = { id, _, _, _, done -> saves += id; done(SaveResult(com.example.erp.core.Outcome.NO_CONNECTION, "No connection.", com.example.erp.core.Trace("t", "x", 0, emptyList())), null) },
        place = { done -> placeReads++; done(places.removeFirstOrNull() ?: inside) },
        photo = { _, done -> done(null) },
        refresh = { refreshed++ },
        phoneSettings = null,
        now = { now },
        status = { key -> asked += key; status },
    )

    private val request = Unsent("check-in|SITE-A", "req-0000000000000001", "Check in", Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in at Site A")

    private fun lost() {
        val draft = AttendanceDraft().apply { id(request.key); noAnswer(request) }
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-ME", listOf(site), emptyList()), actions(), onLeave = {}, draft = draft) } }
        waitFor("No answer yet")
    }

    /** b42 (Opus 7): the watcher registers its network callback once, and takes it away at stop (the activity's onStop). */
    @Test
    fun theWatchRegistersOnceAndUnregistersAtStop() {
        val app = RuntimeEnvironment.getApplication()
        val manager = shadowOf(app.getSystemService(android.net.ConnectivityManager::class.java))
        val before = manager.networkCallbacks.size
        val watch = ConnectionWatch(app) { true }
        watch.start()
        watch.start()
        assertEquals(before + 1, manager.networkCallbacks.size)
        watch.stop()
        watch.stop()
        assertEquals(before, manager.networkCallbacks.size)
    }

    @Test
    fun aLostAnswerIsSettledByRequestStatusWithoutATapAndNothingIsSentAgain() {
        lost()
        waitFor(Recovery.ASKING)
        assertEquals(listOf(request.id), asked.toList())
        status = RequestStatus(true, RequestProgress.DONE, 90)
        Recover.network(false)
        Recover.network(true)
        clock += 2_000
        tick()
        waitFor(Recovery.arrived("My days"))
        assertEquals(listOf(request.id, request.id), asked.toList())
        assertEquals("never a second write, never a fingerprint", listOf(0, 0), listOf(saves.size, signs.size))
        assertEquals(1, refreshed)
    }

    @Test
    fun notReceivedIsLeftToThePersonsTryAgainAndPassesSendNothing() {
        status = RequestStatus(false, RequestProgress.NOT_RECEIVED, 90)
        lost()
        waitFor(Recovery.NOT_RECEIVED)
        repeat(5) { passNow(); compose.waitForIdle() }
        assertEquals("asked once: the answer is known", 1, asked.size)
        assertEquals("no automatic send, decision or signature", listOf(0, 0), listOf(saves.size, signs.size))
        waitFor("Try again")
    }

    private fun home() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-ME", listOf(site), emptyList()), actions(), onLeave = {}) } }
    }

    @Test
    fun aRoughPlaceIsAskedForAgainByItself() {
        places += listOf(rough, inside)
        home()
        waitFor("Location not exact enough")
        waitFor(Recovery.STILL_FINDING)
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        waitFor("Inside the site.")
        absent(Recovery.STILL_FINDING)
        assertEquals(2, placeReads)
    }

    @Test
    fun locationSwitchedOnIsReadByItself() {
        places += listOf(PlaceRead.Missing(NoPlace.LOCATION_OFF), PlaceRead.Missing(NoPlace.LOCATION_OFF), inside)
        home()
        waitFor(NoPlace.LOCATION_OFF.line)
        waitFor("It is read by itself once location is switched on.")
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        waitFor("Inside the site.")
        assertEquals(3, placeReads)
    }

    @Test
    fun noFixInTimeIsLookedForAgainAtThePass() {
        places += PlaceRead.Missing(NoPlace.NO_FIX)
        home()
        waitFor("The app keeps looking by itself.")
        compose.mainClock.advanceTimeBy(60_000)
        assertEquals("nothing before a pass", 1, placeReads)
        passNow()
        waitFor("Inside the site.")
        assertEquals(2, placeReads)
    }

    @Test
    fun aRefusedPermissionIsThePersonsAndKeepsItsButton() {
        places += PlaceRead.Missing(NoPlace.PERMISSION_REFUSED)
        home()
        waitFor(NoPlace.PERMISSION_REFUSED.line)
        repeat(3) { passNow(); compose.mainClock.advanceTimeBy(10_000) }
        assertEquals(1, placeReads)
        waitFor("Read the place again")
    }
}
