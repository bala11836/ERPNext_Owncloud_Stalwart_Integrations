package com.example.erp.app

import android.graphics.Bitmap
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.size
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P331 (the owner, #225, 21 Dec 2026, 10:38Z): in a captured screen, a password field, a QR reader's or invitation's
 * view and a one-time code come out black; the rest of the screen is drawn as it is.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ScreenCaptureTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    @Test
    fun theKeyPartsComeOutBlankAndTheRestIsDrawn() {
        compose.setContent {
            Column(Modifier.background(Color.White)) {
                Text("Plain words on the screen", Modifier.testTag("plain"))
                OutlinedTextField("hidden-secret", {}, Modifier.keyField().testTag("password"), visualTransformation = PasswordVisualTransformation())
                // The QR reader's camera view and an invitation's view are views of their own: a red one stands in.
                AndroidView({ android.view.View(it).apply { setBackgroundColor(android.graphics.Color.RED) } }, Modifier.size(80.dp).keyField().testTag("qr"))
                Text("482 913", Modifier.keyField().testTag("code"))
            }
        }
        compose.waitForIdle()
        var picture: Bitmap? = null
        compose.runOnUiThread { picture = ScreenCapture.paint(compose.activity.window.decorView, 1f) }
        val bitmap = picture!!
        for (tag in listOf("password", "qr", "code")) {
            val box = compose.onNodeWithTag(tag).fetchSemanticsNode().boundsInWindow
            var pixels = 0
            for (x in box.left.toInt() + 1 until box.right.toInt() - 1) for (y in box.top.toInt() + 1 until box.bottom.toInt() - 1) {
                assertTrue("$tag at $x,$y", bitmap.getPixel(x, y) == android.graphics.Color.BLACK)
                pixels++
            }
            assertTrue(tag, pixels > 0)
        }
        // The plain words are drawn (white and the text's ink), never painted over.
        val plain = compose.onNodeWithTag("plain").fetchSemanticsNode().boundsInWindow
        val drawn = (plain.left.toInt() until plain.right.toInt()).any { x -> (plain.top.toInt() until plain.bottom.toInt()).any { y -> bitmap.getPixel(x, y) != android.graphics.Color.BLACK } }
        assertTrue(drawn)
    }
}
