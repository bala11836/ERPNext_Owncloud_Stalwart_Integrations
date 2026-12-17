package com.example.erp.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.core.app.ApplicationProvider
import com.example.erp.core.Palettes
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * b126 (seen on a Galaxy A17, Android 16: alerts arrived, nothing showed, nothing rang): the app asks for alerts with
 * its own page first, then the phone's question; refused twice, its button opens the phone's settings; Cockpit warns
 * while approvals cannot reach the person.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AlertAskTest {
    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val off = AlertsView(blocked = "the phone has not been allowed to show this app's alerts.", fix = Fix.ALLOW, granted = false)

    @After
    fun forget() {
        AlertAsk.shownFor = null
    }

    @Test
    fun thePhonesQuestionIsAskedTwiceAtMostThenItsSettings() {
        assertEquals(Fix.ALLOW, AlertAsk.fix(Fix.ALLOW, 35, 0))
        assertEquals(Fix.ALLOW, AlertAsk.fix(Fix.ALLOW, 33, 1))
        assertEquals(Fix.APP_SETTING, AlertAsk.fix(Fix.ALLOW, 35, 2))
        // Before Android 13 there is no question to ask.
        assertEquals(Fix.APP_SETTING, AlertAsk.fix(Fix.ALLOW, 32, 0))
        // Every other fix stays as it is.
        for (fix in Fix.entries - Fix.ALLOW) assertEquals(fix, AlertAsk.fix(fix, 35, 5))
        assertNull(AlertAsk.fix(null, 35, 5))
    }

    /**
     * The phone's answer (reviews of 8a841633 and 1c826293), with its rationale flag read before the question and after
     * the answer: cancelled not counted; a refusal counted; true before and false after a final no, so the settings at
     * once; false both times (dismissed) counted but never final.
     */
    @Test
    fun thePhonesAnswerIsCountedPerInstallAndOnlyATrueFinalNoOffersTheSettingsAtOnce() {
        val context = ApplicationProvider.getApplicationContext<android.content.Context>()
        val no = intArrayOf(android.content.pm.PackageManager.PERMISSION_DENIED)
        fun fresh() = context.getSharedPreferences("alerts-install", android.content.Context.MODE_PRIVATE).edit().clear().commit()
        assertEquals(0, AlertCenter.refused(context))
        AlertCenter.answered(context, IntArray(0), before = true, after = false)
        assertEquals("cancelled", 0, AlertCenter.refused(context))
        AlertCenter.answered(context, intArrayOf(android.content.pm.PackageManager.PERMISSION_GRANTED), before = true, after = false)
        assertEquals("allowed", 0, AlertCenter.refused(context))
        // The first refusal: false before (never asked), true after (may ask again).
        AlertCenter.answered(context, no, before = false, after = true)
        assertEquals(1, AlertCenter.refused(context))
        assertEquals(Fix.ALLOW, AlertAsk.fix(Fix.ALLOW, 35, AlertCenter.refused(context)))
        // Kept when the alerts' store is emptied at sign-out.
        AlertCenter.clear(context)
        assertEquals(1, AlertCenter.refused(context))
        // Dismissed (false before and after): counted, not final.
        fresh()
        AlertCenter.answered(context, no, before = false, after = false)
        assertEquals(1, AlertCenter.refused(context))
        assertEquals(Fix.ALLOW, AlertAsk.fix(Fix.ALLOW, 35, AlertCenter.refused(context)))
        // True before, false after: the phone will not ask again, the settings at once.
        fresh()
        AlertCenter.answered(context, no, before = true, after = false)
        assertEquals(Fix.APP_SETTING, AlertAsk.fix(Fix.ALLOW, 35, AlertCenter.refused(context)))
    }

    @Test
    fun cockpitsWarningSaysWhatIsMissingAndItsOneFix() {
        assertNull(AlertAsk.gap(AlertsView(), decides = true))
        val blocked = AlertAsk.gap(off, decides = false)!!
        assertEquals("Alerts are blocked: the phone has not been allowed to show this app's alerts. Approvals cannot ring, so you would miss them." to Fix.ALLOW, blocked)
        val kind = AlertsView(blocked = "the kind \"Approvals: ringing\" is switched off in the phone's settings.", fix = Fix.KIND_SETTING)
        assertEquals(Fix.KIND_SETTING, AlertAsk.gap(kind, decides = true)!!.second)
        // The full page over the locked screen: only for who decides approvals, and only once alerts themselves show.
        assertEquals(AlertAsk.FULL_PAGE to Fix.FULL_PAGE, AlertAsk.gap(AlertsView(fullPage = false), decides = true))
        assertNull(AlertAsk.gap(AlertsView(fullPage = false), decides = false))
        assertEquals(Fix.ALLOW, AlertAsk.gap(off.copy(fullPage = false), decides = true)!!.second)
        // Never a name or an amount: fixed words only.
        assertFalse(blocked.first.contains("₹"))
    }

    /** A3 (alert-delivery research): for who decides approvals, every phone setting that silences them, the first missing first. */
    @Test
    fun forApproversEveryPhoneSettingThatSilencesApprovalsIsWarnedInTurn() {
        val all = AlertsView(approvalsLoud = false, fullPage = false, batteryFree = false, maker = com.example.erp.core.Maker.SAMSUNG)
        assertEquals(AlertAsk.QUIET to Fix.KIND_SETTING, AlertAsk.gap(all, decides = true))
        assertEquals(AlertAsk.FULL_PAGE to Fix.FULL_PAGE, AlertAsk.gap(all.copy(approvalsLoud = true), decides = true))
        val battery = AlertAsk.gap(all.copy(approvalsLoud = true, fullPage = true), decides = true)!!
        assertEquals(Fix.BATTERY, battery.second)
        // Plain words, with the maker's own first step.
        assertEquals(AlertAsk.BATTERY + " " + com.example.erp.core.Maker.SAMSUNG.steps.first(), battery.first)
        assertNull(AlertAsk.gap(all.copy(approvalsLoud = true, fullPage = true, batteryFree = true), decides = true))
        // Who decides nothing is not warned about these.
        assertNull(AlertAsk.gap(all, decides = false))
        // Not read yet: nothing claimed.
        assertTrue(AlertsView().batteryFree && AlertsView().approvalsLoud)
    }

    /** A3: This phone's test alert is made on the phone, as an approval rings, with no call to the server. */
    @Test
    fun thisPhonesTestAlertIsMadeOnThePhone() {
        val signals = CopyOnWriteArrayList<Map<String, String>>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { BackgroundRunning(AlertsView(), AlertActions({}, {}, { signals += it }, {}, {}, {})) } }
        tap(TEST_ALERT)
        assertEquals(listOf(mapOf("kind" to "test")), signals.toList())
        compose.onNodeWithText(TEST_ALERT_SAYS).assertIsDisplayed()
        // The rule rings it on the approvals' slot, like a real approval.
        val shown = com.example.erp.core.Alerts.handle(mapOf("kind" to "test"), com.example.erp.core.AlertState()).second as com.example.erp.core.AlertAction.Show
        assertEquals(com.example.erp.core.Strength.RING, shown.strength)
    }

    @Test
    fun theOwnPageIsShownOncePerStartAndPerPerson() {
        assertFalse(AlertAsk.due(AlertsView(), "A"))
        assertTrue(AlertAsk.due(off, "A"))
        AlertAsk.done("A")
        assertFalse(AlertAsk.due(off, "A"))
        assertTrue("another person signed in", AlertAsk.due(off, "B"))
        AlertAsk.shownFor = null
        assertTrue("a new start of the app", AlertAsk.due(off, "A"))
        // Without Inbox: once per install, not at every start.
        assertTrue(AlertAsk.due(off, "A", decides = false, seenOnce = false))
        assertFalse(AlertAsk.due(off, "A", decides = false, seenOnce = true))
        assertTrue("with Inbox every start", AlertAsk.due(off, "A", decides = true, seenOnce = true))
    }

    /** Without Inbox the page promises no ringing approval. */
    @Test
    fun withoutInboxThePageSaysYourAlerts() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AlertAskPage(off.copy(fix = Fix.APP_SETTING), decides = false) {} } }
        compose.onNodeWithText(AlertAsk.WHY_OTHERS).assertIsDisplayed()
        assertEquals(0, compose.onAllNodesWithText(AlertAsk.WHY).fetchSemanticsNodes().size)
    }

    private fun frame(view: AlertsView, fixes: MutableList<Fix>) = compose.setContent {
        ErpTheme(Palettes.LIGHT) {
            AppFrame(
                FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, alerts = view),
                { _, done -> done(true, null) }, AlertActions({ fixes += it }, {}, {}, {}, {}, {}), {}, {}, {},
            )
        }
    }

    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()

    @Test
    fun alertsNotAllowedTheOwnPageComesFirstThenThePhonesQuestion() {
        val fixes = CopyOnWriteArrayList<Fix>()
        frame(off, fixes)
        compose.onNodeWithText(AlertAsk.TITLE).assertIsDisplayed()
        compose.onNodeWithText(AlertAsk.WHY).assertIsDisplayed()
        assertEquals(0, compose.onAllNodesWithText(AlertAsk.BY_HAND).fetchSemanticsNodes().size)
        tap(Fix.ALLOW.label)
        assertEquals(listOf(Fix.ALLOW), fixes.toList())
        // The page is gone: the frame is shown, and it is not asked again in this start of the app.
        compose.waitUntil(5_000) { compose.onAllNodesWithText(AlertAsk.WHY).fetchSemanticsNodes().isEmpty() }
        assertFalse(AlertAsk.due(off, null))
    }

    @Test
    fun notNowAsksNothingAndRefusedTwiceTheButtonOpensTheSettings() {
        val fixes = CopyOnWriteArrayList<Fix>()
        frame(off.copy(fix = Fix.APP_SETTING), fixes)
        compose.onNodeWithText(AlertAsk.BY_HAND).assertIsDisplayed()
        compose.onNode(hasText(Fix.APP_SETTING.label) and hasClickAction()).assertIsDisplayed()
        tap(AlertAsk.LATER)
        compose.waitUntil(5_000) { compose.onAllNodesWithText(AlertAsk.WHY).fetchSemanticsNodes().isEmpty() }
        assertTrue(fixes.isEmpty())
    }

    @Test @Config(fontScale = 2.0f)
    fun theOwnPageHoldsAtDoubleFontAndItsButtonsAreLargeEnough() {
        frame(off, CopyOnWriteArrayList())
        for (label in listOf(Fix.ALLOW.label, AlertAsk.LATER)) {
            val node = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.fetchSemanticsNode()
            assertTrue(label, node.boundsInRoot.height >= 48 * compose.density.density - 1)
        }
    }
}
