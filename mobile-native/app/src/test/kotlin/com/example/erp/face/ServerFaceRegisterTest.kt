package com.example.erp.face

import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.app.FaceRegistrar
import com.example.erp.core.Agreement
import com.example.erp.core.EnrolShot
import com.example.erp.core.Enrolled
import com.example.erp.core.FacePerson
import com.example.erp.core.FaceRegistration
import com.example.erp.core.WorkerFace
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Registering faces through the server (FaceRegister's ServerFaceRegister), against a stand-in server and a stand-in
 * capture: the consent for one named worker, the request ID kept until a final answer, never one's own face, and the
 * server's answers on the screen. Synthetic data only.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ServerFaceRegisterTest {
    @get:Rule
    val compose = createComposeRule()

    private class Saved(val method: String, val args: Map<String, String?>)

    private val saved = mutableListOf<Saved>()
    private val answers = ArrayDeque<Enrolled>()
    private val ids = mutableMapOf<String, String>()
    private val five = listOf(1.0 to 2.0, 3.0 to 2.0, 2.0 to 3.0, 1.0 to 4.0, 3.0 to 4.0)
    private val registrar = FaceRegistrar(
        agreement = { done -> done(Agreement("v1", "The agreement for the test.")) },
        people = { done ->
            done(listOf(
                FacePerson("EMP-1", "Worker One", WorkerFace.NOT_REGISTERED, true),
                FacePerson("EMP-2", "Worker Two", WorkerFace.WAITING_FOR_PM, true),
                FacePerson("EMP-SUP", "The Supervisor", WorkerFace.NOT_REGISTERED, true),
            ))
        },
        save = { method, args, done -> saved += Saved(method, args); done(answers.removeFirst()) },
    )

    private fun show(hrOrAdmin: Boolean = false) = compose.setContent {
        ServerFaceRegister(true, {}, "EMP-SUP", registrar, hrOrAdmin, status = null, broken = null, ids = ids,
            capture = { _, done -> done(EnrolCapture((1..3).map { EnrolShot("data:image/jpeg;base64,A$it==", five) }, listOf("blink"), true)) })
    }

    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    private fun ticks() = compose.onAllNodes(isToggleable()).fetchSemanticsNodes()
    private fun tick(i: Int) = compose.onAllNodes(isToggleable())[i].performScrollTo().performClick()
    private fun take(name: String) = compose.onNode(hasText("Take the face of $name") and hasClickAction()).also { it.performScrollTo() }

    @Test
    fun neverOnesOwnFace() {
        show()
        compose.onNodeWithText("Worker One · not registered").assertExists()
        assertEquals(0, compose.onAllNodesWithText("The Supervisor", substring = true).fetchSemanticsNodes().size)
    }

    @Test
    fun theConsentBelongsToOneNamedWorker_bothTicksNeeded_clearedForTheNext() {
        answers += Enrolled.Done(waiting = true, kind = "first")
        show()
        tap("Register Worker One")
        compose.onNodeWithText("The agreement for the test.").assertExists()
        take("Worker One").assertIsNotEnabled()
        tick(0)
        take("Worker One").assertIsNotEnabled()
        tick(1)
        take("Worker One").assertIsEnabled()
        // Another worker started: the ticks are not carried over.
        tap("Register Worker Two")
        assertEquals(2, ticks().size)
        take("Worker Two").assertIsNotEnabled()
        tick(0); tick(1)
        take("Worker Two").performClick()
        val sent = saved.single()
        assertEquals(FaceRegistration.ENROL, sent.method)
        assertEquals("EMP-2", sent.args["employee"])
        assertEquals("true", sent.args["straight_on"])
        compose.onNodeWithText("Sent. Waiting for the project manager.").assertExists()
        // After the registration the consent is gone.
        assertEquals(0, ticks().size)
    }

    @Test
    fun noFinalAnswer_sendAgainIsTheSameRequest_aFinalOneEndsIt() {
        answers += Enrolled.TryAgain("The server is still working on it. Try again in a moment: it is the same request.")
        answers += Enrolled.Done(waiting = false, kind = null)
        answers += Enrolled.Refused("not_live", "The photo looks like a photo of a photo.")
        show()
        tap("Register Worker One")
        tick(0); tick(1)
        take("Worker One").performClick()
        compose.onNodeWithText("The server is still working on it.", substring = true).assertExists()
        tap("Send again")
        assertEquals(2, saved.size)
        assertEquals(saved[0].args, saved[1].args)
        assertEquals(saved[0].args["request_id"], saved[1].args["request_id"])
        compose.onNodeWithText("Registered.").assertExists()
        // A new registration of the same worker is a new request.
        tap("Register Worker One")
        tick(0); tick(1)
        take("Worker One").performClick()
        assertNotEquals(saved[0].args["request_id"], saved[2].args["request_id"])
        compose.onNodeWithText("The photo looks like a photo of a photo.").assertExists()
    }

    @Test
    fun onlyHrAndTheAdminRemoveAFace_aSupervisorAsksForReRegistration() {
        show(hrOrAdmin = false)
        assertEquals(0, compose.onAllNodesWithText("Remove the face").fetchSemanticsNodes().size)
    }

    @Test
    fun hrMayRemoveAWaitingFace_forTheTwoReasonsOnly() {
        answers += Enrolled.Done(waiting = false, kind = null)
        show(hrOrAdmin = true)
        tap("Remove the face")
        tap("Wrong face found")
        assertEquals(FaceRegistration.WITHDRAW, saved.single().method)
        assertEquals("wrong_face", saved.single().args["reason"])
    }
}
