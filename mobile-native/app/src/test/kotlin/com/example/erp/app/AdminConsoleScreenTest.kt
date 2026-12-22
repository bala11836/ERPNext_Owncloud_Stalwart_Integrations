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
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminConsole
import com.example.erp.core.AdminGroup
import com.example.erp.core.AdminJob
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminQueue
import com.example.erp.core.Exceptions
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The admin's start page in the frame, against a pretend server: what waits counted from the lists, a list not read said
 * and never a 0, the eight groups, the jobs not in the app yet leading nowhere, the search, the approval rules, a job
 * opened from it leading back to it, the two panes of a tablet; 48 dp targets, every look's own colours, large text.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AdminConsoleScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    @Volatile
    private var problems: Reply = Reply.Answer(200, fields = mapOf("value" to """[
        {"name": "FAX-1", "kind": "No-location review", "opened_at": "2026-12-07 06:00:00", "site": "Site A", "employee": "EMP-2", "employee_name": "Staff Two",
         "window_from": "2026-12-01", "window_to": "2026-12-07", "no_location_check_ins": 3, "state": "Open", "revision": 1, "can_review": true, "days_open": 1}]"""))

    @Volatile
    private var phones: Reply = Reply.Answer(200, fields = mapOf("count" to "1", "items" to
        """[{"name": "FFP-1", "user": "sup@example.com", "full_name": "Supervisor One", "state": "Active", "face_granted": true, "attested_at": "2026-12-01 09:00:00",
        "last_contact": "2026-12-01 10:42:00", "revoked_at": null, "revoked_by": null, "revoked_reason": null, "revoked_kind": null, "lifted": false, "lifted_by": null, "lifted_at": null, "lift_reason": null}]"""))
    private val reader = Transport { method, _, _ ->
        when (method) {
            Exceptions.LIST -> problems
            AdminLists.PHONES -> phones
            AdminPhone.SETTINGS -> Reply.Answer(200, fields = mapOf("owner" to "false", "pages" to """[
                {"page": "app", "items": [{"key": "grace_minutes", "label": "Grace minutes", "value": 15, "default": 10, "range": "0 to 120", "owner_only": false, "may_change": true}]},
                {"page": "approvals", "items": [{"key": "team_first", "label": "A worker's first team", "value": "Project manager", "default": "Project manager",
                "range": "Project manager, HR Head, Either", "owner_only": false, "may_change": true}]}]"""))
            else -> Reply.Answer(404)
        }
    }
    private val none = Transport { _, _, _ -> Reply.Answer(404) }

    private fun open(palette: Palette = Palettes.LIGHT) {
        val state = FrameState(
            palette, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
            adminLists = ServerAdminLists(reader, none, Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" }), adminPhone = true,
            exceptions = ServerExceptions(reader, none, Tracer()), settingsVersion = 7,
        )
        compose.setContent { ErpTheme(palette) { AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {}) } }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        tap(Tool.ADMIN_HOME.title)
        waitFor(AdminConsole.NEEDS_YOU)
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
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tappable(text: String) = compose.onAllNodes(hasText(text) and hasClickAction()).fetchSemanticsNodes().size
    private fun back() {
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
    }
    private fun row(queue: AdminQueue, words: String) = compose.waitUntil(WAIT_MS) {
        compose.onAllNodes(hasText(queue.title) and hasText(words, substring = true) and hasClickAction()).fetchSemanticsNodes().size == 1
    }

    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val taps = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(taps).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    private fun walk(palette: Palette) {
        open(palette)
        row(AdminQueue.EXCEPTIONS, "1 waiting for ")
        row(AdminQueue.REMOVED, "None removed")
        // Its own list is not on this server, so nothing speaks of it.
        absent(AdminQueue.ACCESS.title)
        absent(AdminConsole.NOTHING)
        shown(AdminConsole.NOT_COUNTED)
        for (group in AdminGroup.entries) shown(group.text)
        checkLayout("the start page")
        tap(AdminGroup.PHONES.text)
        shown(AdminJob.RECEIVERS.title)
        shown(AdminJob.NETWORK.title)
        checkLayout("a group")
    }

    @Test fun inLight() = walk(Palettes.LIGHT)
    @Test fun inDark() = walk(Palettes.DARK)
    @Test fun inOutdoor() = walk(Palettes.OUTDOOR)
    @Test @Config(fontScale = 2f) fun atDoubleFont() = walk(Palettes.LIGHT)

    @Test
    fun aListNotRead_saysSo_neverZero() {
        problems = Reply.Answer(500)
        open()
        row(AdminQueue.EXCEPTIONS, AdminConsole.NOT_READ)
        row(AdminQueue.REMOVED, "None removed")
        absent(AdminConsole.NOTHING)
        // Read again on a tap.
        problems = Reply.Answer(200, fields = mapOf("value" to "[]"))
        tap("Read it again")
        row(AdminQueue.EXCEPTIONS, "None waiting")
        shown(AdminConsole.NOTHING)
    }

    @Test
    fun aJobNotInTheAppYet_leadsNowhere() {
        open()
        shown(AdminGroup.HISTORY.text)
        assertEquals(0, tappable(AdminGroup.HISTORY.title))
        tap(AdminGroup.PHONES.text)
        shown(AdminConsole.NOT_YET)
        assertEquals(0, tappable(AdminJob.NETWORK.title))
        assertEquals(1, tappable(AdminJob.RECEIVERS.title))
        absent("web")
    }

    @Test
    fun aJobOpenedFromHere_leadsBackHere() {
        open()
        tap(AdminGroup.PHONES.text)
        tap(AdminJob.FACE_PHONES.text)
        shown("Supervisor One")
        back()
        // The group it was opened from, then the start page, then More.
        shown(AdminJob.RECEIVERS.title)
        back()
        shown(AdminConsole.NEEDS_YOU)
        back()
        shown(Tool.PEOPLE.text)
        // The same screen from More's own row leads back to More, not here.
        tap(Tool.PHONES.text)
        shown("Supervisor One")
        back()
        shown(Tool.ADMIN_HOME.text)
    }

    @Test
    fun theSearch_findsAJobByItsWords() {
        open()
        reach(compose.onNodeWithContentDescription("Search")).performClick()
        compose.waitForIdle()
        compose.onNode(hasSetTextAction()).performTextInput("receiver")
        shown(AdminJob.RECEIVERS.title)
        absent(AdminConsole.NEEDS_YOU)
        checkLayout("the search")
        compose.onNode(hasSetTextAction()).performTextInput(" zebra")
        shown(AdminConsole.NO_JOB)
    }

    @Test
    fun theApprovalRules_withTheFixedOnesAndTheHandover() {
        open()
        tap(AdminGroup.APPROVALS.text)
        tap(AdminJob.APPROVAL_RULES.title)
        shown("A worker's first team")
        absent("Grace minutes")
        shown("settings version 7")
        for ((what, who) in AdminConsole.FIXED_RULES) {
            shown(what)
            shown(who)
            assertEquals(0, tappable(what))
        }
        checkLayout("the approval rules")
        tap(AdminJob.DELEGATION.title)
        shown(AdminConsole.DELEGATION)
        back()
        shown(AdminJob.EXCEPTIONS.title)
    }

    /** Two panes: the start page at the left, the group beside it; the same steps back. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATablet_theGroupOpensBesideTheList() {
        open()
        shown(AdminConsole.PICK)
        tap(AdminGroup.PHONES.text)
        absent(AdminConsole.PICK)
        shown(AdminJob.RECEIVERS.title)
        shown(AdminConsole.NEEDS_YOU)
        checkLayout("two panes")
        tap(AdminJob.FACE_PHONES.text)
        shown("Supervisor One")
        back()
        shown(AdminJob.RECEIVERS.title)
        shown(AdminConsole.NEEDS_YOU)
    }
}
