package com.example.erp.core

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Test

/** One test per row W1-W6 of `signedOut` in Welcome.kt. */
class WelcomeTest {
    private val signIn = Welcome.NeedsSignIn()
    private fun asked(state: SignupState) = SignupRecord("a".repeat(48), "123456", state, Instant.parse("2026-12-05T10:00:00Z"))

    @Test
    fun w1_anInvitationInMemoryMakesTheKeyWhateverElseIsTrue() {
        assertEquals(Welcome.MakeAppKey, signedOut(signIn, hasKey = true, signup = asked(SignupState.APPROVED), enrolling = true, form = true))
        assertEquals(Welcome.MakeAppKey, signedOut(signIn, hasKey = false, signup = null, enrolling = true, form = false))
    }

    @Test
    fun w2_anEnrolledKeySignsIn() {
        val why = Welcome.NeedsSignIn("The server ended your sign-in on this phone.")
        assertEquals(why, signedOut(why, hasKey = true, signup = asked(SignupState.PENDING_IDENTITY), enrolling = false, form = true))
    }

    @Test
    fun w3_requestAccessTappedShowsTheForm() {
        assertEquals(Welcome.SignUp, signedOut(signIn, hasKey = false, signup = null, enrolling = false, form = true))
    }

    @Test
    fun w4_nothingYetIsRequestAccess() {
        assertEquals(Welcome.RequestAccess, signedOut(signIn, hasKey = false, signup = null, enrolling = false, form = false))
    }

    @Test
    fun w5_aRequestShowsItsStateInPlainWords() {
        for (state in SignupState.entries - SignupState.ENROLLED) {
            assertEquals(Welcome.Asked(asked(state), state.words), signedOut(signIn, false, asked(state), enrolling = false, form = false))
        }
        val lost = Signup.words(asked(SignupState.APPROVED), linkLost = true)
        assertEquals(Welcome.Asked(asked(SignupState.APPROVED), lost), signedOut(signIn, false, asked(SignupState.APPROVED), false, false, lost))
    }

    @Test
    fun w6_enrolledButNoKeyHereIsClosed() {
        val shown = signedOut(signIn, false, asked(SignupState.ENROLLED), enrolling = false, form = false) as Welcome.Asked
        assertEquals(NOT_HERE, shown.words)
        assertEquals(true, shown.signup.state.closed)
    }
}
