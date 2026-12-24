package com.example.erp.app

import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.unit.dp
import com.example.erp.core.Why
import java.util.concurrent.atomic.AtomicInteger
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** P388 (#225, 24 Dec 2026): which red sentences on the screen ask for a report ([reportError]), and how often. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ErrorReportTest {
    @get:Rule
    val compose = createComposeRule()

    /** Each report asks once who is signed in; here nobody is, so nothing is taken. */
    private val asked = AtomicInteger()
    private val signInBefore = PhoneReports.signIn
    private val contactBefore = Account.reportsContact

    @Before
    fun play() {
        PhoneReports.signIn = { _, _ -> asked.incrementAndGet(); null }
        Account.reportsContact = "A Person, 00000 00000"
    }

    @After
    fun restore() {
        reports()
        PhoneReports.signIn = signInBefore
        Account.reportsContact = contactBefore
    }

    private fun reports(): Int {
        compose.waitForIdle()
        val until = System.currentTimeMillis() + 10_000
        while (Thread.getAllStackTraces().keys.any { it.name == "phone-report" } && System.currentTimeMillis() < until) Thread.sleep(10)
        return asked.get()
    }

    @Test
    fun oncePerSentenceAndNotAtEachDrawing() {
        var words by mutableStateOf("One.")
        var other by mutableIntStateOf(0)
        compose.setContent { Column { Text("$other"); Notice(StatusKind.BAD, if (other >= 0) words else "") } }
        assertEquals(1, reports())
        repeat(3) { other++; compose.waitForIdle() }
        assertEquals("drawn again", 1, reports())
        words = "Two."
        assertEquals("another sentence", 2, reports())
    }

    @Test
    fun onlyOnceItWasDrawn() {
        compose.mainClock.autoAdvance = false
        compose.setContent { RefusalNotice("One.") }
        assertEquals("not before its first frame", 0, reports())
        repeat(8) { compose.mainClock.advanceTimeByFrame() }
        assertEquals(1, reports())
    }

    @Test
    fun anErrorWithItsActionAndAPartThatCouldNotBeRead() {
        compose.setContent { Column { ActionMessage(StatusKind.BAD, "One.", "Try again", {}); MissingRead(Why.SERVER_FAILED, {}, "Two.", auto = true) } }
        assertEquals(2, reports())
    }

    /** One below the edge is not in the picture: it asks once the person has scrolled to it, and only once. */
    @Test
    fun oneScrolledAwayWaitsUntilItIsSeen() {
        val scroll = ScrollState(0)
        compose.setContent {
            Column(Modifier.height(200.dp).verticalScroll(scroll)) {
                Spacer(Modifier.height(600.dp))
                Notice(StatusKind.BAD, "One.")
            }
        }
        assertEquals("out of view", 0, reports())
        compose.runOnIdle { scroll.dispatchRawDelta(10_000f) }
        assertEquals("in view", 1, reports())
    }

    /** A row's red pill that says "could not be read" (Cockpit, the admin's queues). */
    @Test
    fun aRowThatCouldNotBeRead() {
        compose.setContent { Column { GroupRow(R.drawable.ic_trace, "One", "", pill = StatusKind.BAD to "Not read", report = true, onClick = {}); GroupRow(R.drawable.ic_trace, "Two", "", pill = StatusKind.BAD to "Rejected", onClick = {}) } }
        assertEquals(1, reports())
    }

    /** The errors drawn as a plain red line say so themselves ("The team could not be loaded."). */
    @Test
    fun aStatusLineThatIsAnError() {
        compose.setContent { Column { Status(StatusKind.BAD, "The team could not be loaded.", report = true); Status(StatusKind.NONE, "No connection.", report = true) } }
        assertEquals(1, reports())
    }

    @Test
    fun plainStatesAndOtherKindsAskForNothing() {
        compose.setContent {
            Column {
                Status(StatusKind.BAD, "Rejected")
                Pill(StatusKind.BAD, "Failed")
                Notice(StatusKind.BAD, "Rejected by Management.", report = false)
                for (kind in StatusKind.entries - StatusKind.BAD) Notice(kind, "Fine.")
                RefusalNotice("This phone does not hold your key.", report = false)
                ActionMessage(StatusKind.BAD, "Alerts are blocked.", "Open settings", {}, report = false)
                ActionMessage(StatusKind.NONE, "No connection.", "Try again", {})
                MissingRead(Why.NO_CONNECTION, {}, auto = true)
            }
        }
        assertEquals(0, reports())
    }
}
