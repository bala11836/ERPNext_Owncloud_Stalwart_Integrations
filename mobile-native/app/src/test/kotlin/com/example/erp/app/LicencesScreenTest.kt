package com.example.erp.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** More → Licences shows the bundled notices (THIRD-PARTY-NOTICES.md, copied into the assets by copyNotices). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class LicencesScreenTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun theNoticesLoadAndTheFirstPartShows() {
        val parts = noticeParts(RuntimeEnvironment.getApplication())
        assertEquals("# Open-source notices of the native app", parts.first())
        assertTrue("the notices are split into many parts: ${parts.size}", parts.size > 1000)
        compose.setContent { LicencesScreen() }
        compose.waitUntil(20_000) { compose.onAllNodesWithText(parts.first()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText(parts.first()).assertIsDisplayed()
        compose.onNodeWithText("Licences").assertIsDisplayed()
    }
}
