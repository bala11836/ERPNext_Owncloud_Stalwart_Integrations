package com.example.erp.app.hybrid

import android.Manifest
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import androidx.fragment.app.FragmentActivity
import com.example.erp.app.AppKey
import com.example.erp.app.COMPUTER_LATER
import com.example.erp.app.IconTile
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.Panel
import com.example.erp.app.R
import com.example.erp.app.RefusalNotice
import com.example.erp.app.Status
import com.example.erp.app.StatusKind
import com.example.erp.core.KeyScope
import com.example.erp.core.hybrid.HybridWords

/** The screen's fixed words. */
internal object ComputerWords {
    const val TITLE = "Sign in on a computer"
    const val STEPS = "1. Switch Bluetooth on, on this phone and on the computer.\n" +
        "2. On the computer, choose to sign in with a phone. A code appears.\n" +
        "3. Tap \"Scan the computer's code\" and point the camera at it.\n" +
        "4. Keep this phone near the computer and touch the fingerprint sensor when asked."
    const val NEAR = "Only scan a code shown by a computer next to you. The phone and the computer find each other over Bluetooth, so a code sent to you from somewhere else cannot sign anyone in."
    const val SCAN = "Scan the computer's code"
    const val AGAIN = "Scan a new code"
    const val CONNECTING = "Connecting…"
    const val WAITING = "Waiting for the computer. Keep the phone near it."
    const val CONNECTED = "Connected to the computer. Waiting for its request."
    const val FINGERPRINT = "Touch the fingerprint sensor to answer the computer."
    const val ANSWERED = "Your answer went to the computer. Finish there."
    const val ASKING = "Asking for \"Nearby devices\" (Bluetooth)."
    const val BLUETOOTH_SETTINGS = "Open Bluetooth settings"
    const val APP_SETTINGS = "Open the app's settings"
    const val BACK = "Back"
    const val TABLET = "Signing in on a computer works from a phone, not from a tablet."

    // b134: the sign-in page's "Email or Username" box wants the exact sign-in name, not a short account name.
    const val NAME_LEAD = "On the computer, open the sign-in page and type exactly this name:"
    const val NAME_NEXT = "Then press Log in. The computer will show a code to scan with this phone."
    const val NAME_UNKNOWN = "Your sign-in name is not on this phone yet. Sign in once with signal, then it is shown here."
    const val COPY = "Copy"
}

/**
 * b134: the card at the top of the computer sign-in page: the exact name to type on the computer's sign-in page (large,
 * selectable), "Copy" to the clipboard, and the next step. Without a name (an older server): where it comes from.
 */
@Composable
internal fun SignInNameCard(signinUser: String?, modifier: Modifier = Modifier) {
    val clipboard = LocalClipboardManager.current
    Panel(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            IconTile(R.drawable.ic_person)
            Text(if (signinUser == null) ComputerWords.NAME_UNKNOWN else ComputerWords.NAME_LEAD, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        }
        if (signinUser != null) {
            SelectionContainer { Text(signinUser, style = MaterialTheme.typography.headlineSmall, color = Look.Ink) }
            OutlineButton(ComputerWords.COPY, { clipboard.setText(AnnotatedString(signinUser)) })
            Text(ComputerWords.NAME_NEXT, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        }
    }
}

private sealed interface Shown {
    data object Steps : Shown
    data object Asking : Shown
    data object Reading : Shown
    class Problem(val sentence: String, val fix: String?) : Shown
    class Running(val state: RunState) : Shown
}

/** What the screen needs from the phone; the tests hand in their own. */
internal class ComputerParts(
    val bluetoothProblem: (Context) -> String? = HybridRun::bluetoothProblem,
    val needsPermission: (Context) -> Boolean = HybridRun::needsPermission,
    /** Starts one sign-in; gives back how to stop it, or null when it ended at once. */
    val start: (Context, KeyScope, String, (RunState) -> Unit) -> (() -> Unit)? = { context, scope, text, onState ->
        val activity = context.activity()
        if (activity == null) {
            onState(RunState.Ended(AppKey.CHIP, done = false)) // the app's one screen is a FragmentActivity: never here
            null
        } else HybridRun.start(activity, scope, text, onState)?.let { run -> { run.stop() } }
    },
)

private tailrec fun Context.activity(): FragmentActivity? = when (this) {
    is FragmentActivity -> this
    is ContextWrapper -> baseContext.activity()
    else -> null
}

/**
 * More, "Sign in on a computer" (the own QR route, P82): the steps in plain words, Bluetooth and its permission asked
 * only when the person taps Scan, the QR code through [reader], then where the sign-in stands, and every refusal in
 * plain words. The screen stays on while a sign-in runs. Leaving the screen ends the sign-in.
 */
@Composable
internal fun ComputerSignInScreen(scope: KeyScope, reader: QrReader, parts: ComputerParts = remember { ComputerParts() }, signinUser: String? = null) {
    val context = LocalContext.current
    var view by remember { mutableStateOf<Shown>(Shown.Steps) }
    var stop by remember { mutableStateOf<(() -> Unit)?>(null) }
    val onState: (RunState) -> Unit = { state ->
        view = Shown.Running(state)
        if (state is RunState.Ended) stop = null
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        view = if (granted) Shown.Reading else Shown.Problem(HybridWords.BLUETOOTH_REFUSED, ComputerWords.APP_SETTINGS)
    }
    val scan = {
        val problem = parts.bluetoothProblem(context)
        view = when {
            problem != null -> Shown.Problem(problem, ComputerWords.BLUETOOTH_SETTINGS.takeIf { problem == HybridWords.BLUETOOTH_OFF })
            Build.VERSION.SDK_INT >= 31 && parts.needsPermission(context) -> Shown.Asking.also { ask.launch(Manifest.permission.BLUETOOTH_ADVERTISE) }
            else -> Shown.Reading
        }
    }
    DisposableEffect(Unit) { onDispose { stop?.invoke() } }
    val running = (view as? Shown.Running)?.state?.let { it !is RunState.Ended } == true
    val screen = LocalView.current
    DisposableEffect(running) {
        screen.keepScreenOn = running
        onDispose { screen.keepScreenOn = false }
    }
    if (view == Shown.Reading) {
        reader { text ->
            view = Shown.Steps
            if (text != null) stop = parts.start(context, scope, text, onState)
        }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(ComputerWords.TITLE, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            SignInNameCard(signinUser)
            when (val now = view) {
                Shown.Steps, Shown.Reading -> {
                    Text(ComputerWords.STEPS, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                    Notice(StatusKind.INFO, ComputerWords.NEAR)
                    MainButton(ComputerWords.SCAN, scan)
                }
                Shown.Asking -> Status(StatusKind.WAIT, ComputerWords.ASKING)
                is Shown.Problem -> {
                    RefusalNotice(now.sentence)
                    now.fix?.let { fix ->
                        MainButton(fix, {
                            val action = if (fix == ComputerWords.BLUETOOTH_SETTINGS) Intent(Settings.ACTION_BLUETOOTH_SETTINGS)
                            else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))
                            context.startActivity(action.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                        })
                    }
                    OutlineButton(ComputerWords.BACK, { view = Shown.Steps })
                }
                is Shown.Running -> when (val state = now.state) {
                    RunState.Connecting -> Status(StatusKind.WAIT, ComputerWords.CONNECTING)
                    RunState.Waiting -> Status(StatusKind.WAIT, ComputerWords.WAITING)
                    RunState.Connected -> Status(StatusKind.WAIT, ComputerWords.CONNECTED)
                    RunState.Fingerprint -> Status(StatusKind.WAIT, ComputerWords.FINGERPRINT)
                    RunState.Answered -> Status(StatusKind.OK, ComputerWords.ANSWERED)
                    is RunState.Ended -> {
                        if (state.done) Notice(StatusKind.OK, state.sentence) else RefusalNotice(state.sentence)
                        MainButton(ComputerWords.AGAIN, scan)
                    }
                }
            }
        }
    }
}

/** For the frame: the screen where the route is offered ([HybridRoute.why]), otherwise why not. */
@Composable
fun ComputerScreen(scope: KeyScope? = AppKey.scope(), signinUser: String? = null) {
    val reader = HybridRoute.reader
    val why = HybridRoute.why(LocalContext.current, scope)
    if (why == null && scope != null && reader != null) ComputerSignInScreen(scope, reader, signinUser = signinUser)
    else Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SignInNameCard(signinUser)
        Notice(StatusKind.INFO, why ?: COMPUTER_LATER)
    }
}
