package com.example.erp.app

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.example.erp.core.PrivateNetwork
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** What the app needs from this phone, checked for real. The same check opens onboarding later (screen A2). */
class PhoneLine(val kind: StatusKind, val icon: Int, val title: String, val text: String)

class PhoneCheck(val lines: List<PhoneLine>, val usable: Boolean)

fun checkPhone(context: Context): PhoneCheck {
    val strong = BiometricManager.from(context).canAuthenticate(BIOMETRIC_STRONG)
    val (kind, text) = when (strong) {
        BiometricManager.BIOMETRIC_SUCCESS -> StatusKind.OK to "Ready to use."
        BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> StatusKind.WARN to "No fingerprint saved yet. Add yours in the phone's Settings."
        BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE -> StatusKind.BAD to "This phone has none. The app cannot keep a key here."
        else -> StatusKind.BAD to "Not usable right now (code $strong)."
    }
    val lines = listOf(
        PhoneLine(kind, R.drawable.ic_fingerprint, "Fingerprint sensor", text),
        // The app cannot be installed below Android 9, so a running app is always on a supported version.
        PhoneLine(StatusKind.OK, R.drawable.ic_phone, "Android ${Build.VERSION.RELEASE}", "Supported."),
    )
    return PhoneCheck(lines, usable = strong == BiometricManager.BIOMETRIC_SUCCESS)
}

/** The "Secure chip" line, and whether the phone keeps the app's key as asked (null: not known); [CHECKING] until it is read. */
private class ChipCheck(val keepsKey: Boolean?, kind: StatusKind, text: String) {
    val line = PhoneLine(kind, R.drawable.ic_chip, "Secure chip", text)
}

private const val CHECKING = "Checking this phone."

/** Asks the phone's key store ([PhoneLock.keptAsAsked]), so only for the page that shows it and off the main thread. */
private fun checkChip(context: Context): ChipCheck = try {
    when (val keeps = PhoneLock(context).keptAsAsked()) {
        true -> {
            val strongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)
            ChipCheck(keeps, StatusKind.OK, if (strongBox) "A separate chip (StrongBox)." else "Built into the processor.")
        }
        false -> ChipCheck(keeps, StatusKind.BAD, "This phone does not keep your key safely. Tell your admin.")
        null -> ChipCheck(keeps, StatusKind.INFO, "Not known yet. The app finds out when it makes your key.")
    }
} catch (e: Exception) { // the phone's own key store throws more kinds than it documents
    Log.w("PhoneScreen", "the key store did not answer", e)
    ChipCheck(null, StatusKind.WARN, AppKey.CHIP)
}

const val HOLDS_KEY = "This phone holds your sign-in key."
const val NO_KEY_YET = "This phone does not hold your sign-in key yet."

@Composable
fun PhoneScreen(
    check: PhoneCheck, model: String, version: String,
    signedIn: String? = null, newerServer: Boolean = false, onSignOut: (() -> Unit)? = null,
    /** S32: the server offers a newer release; its download address is text to read, never a link the app opens. */
    updateNotice: String? = null,
    /** P135: the face work part (phone check, face files) for whom the server's facts give face work; null for others. */
    faceWork: (@Composable () -> Unit)? = null,
    /** b102: whether this phone holds the person's sign-in key ([SignupDesk.hasKey]). */
    holdsKey: Boolean = false,
    /** b108: the company network's state and line ([PrivateLink.shown]). */
    companyNetwork: Pair<PrivateNetwork.Status, String> = PrivateNetwork.Status.OFF to PrivateNetwork.OFF_LINE,
    /** b108, PN24: "Join" with one fingerprint, while the last join needs a new one; null: not offered. */
    join: (() -> Unit)? = null,
    /** b108: the maker's steps for background running ([BackgroundRunning]); null: not drawn. */
    background: (@Composable () -> Unit)? = null,
    /** P288: site entry and exit times (app `fence`); draws nothing for a person it does not apply to. */
    fence: (@Composable () -> Unit)? = null,
) {
    var confirm by rememberSaveable { mutableStateOf(false) }
    val context = LocalContext.current
    // Read again with every new [check], so also after a return to the app; until then it says that it is checking.
    val chip by produceState<ChipCheck?>(null, check) {
        value = null
        value = withContext(Dispatchers.IO) { checkChip(context) }
    }
    // One centred column, so text lines stay readable on a tablet.
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("This phone", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text(model, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            // Who this phone works for, and with which server (its name only).
            RowCard(R.drawable.ic_person, "Signed in", signedIn ?: "Nobody: this test build has nothing to sign in to, and what it shows is made up.")
            RowCard(R.drawable.ic_key, "Sign-in key", if (holdsKey) HOLDS_KEY else NO_KEY_YET)
            if (newerServer) Notice(StatusKind.INFO, "The company system is newer than this app. If something looks wrong, ask for the new version of the app.")
            val (network, networkLine) = companyNetwork
            val kind = when (network) {
                PrivateNetwork.Status.ON -> StatusKind.OK
                PrivateNetwork.Status.OFF -> StatusKind.NONE
                PrivateNetwork.Status.JOINING -> StatusKind.WAIT
                PrivateNetwork.Status.NOT_JOINED -> StatusKind.WARN
            }
            RowCard(R.drawable.ic_shield, "Company network", networkLine, pill = kind to network.words)
            if (join != null) OutlineButton("Join", join)
            val chipLine = (chip ?: ChipCheck(null, StatusKind.WAIT, CHECKING)).line
            // Under the sensor's line.
            for (line in check.lines.take(1) + chipLine + check.lines.drop(1)) RowCard(line.icon, line.title, line.text, pill = line.kind to line.kind.word)
            when {
                chip?.keepsKey == false -> Notice(StatusKind.WARN, "This phone cannot keep a fingerprint-locked key safely.")
                !check.usable -> Notice(StatusKind.WARN, "This phone cannot keep a fingerprint-locked key yet.")
                chip == null -> Notice(StatusKind.WAIT, CHECKING)
                chip?.keepsKey == null -> Notice(StatusKind.INFO, "The app does not know yet whether this phone can keep a fingerprint-locked key.")
                else -> Notice(StatusKind.OK, "This phone can keep a fingerprint-locked key.")
            }
            faceWork?.invoke()
            fence?.invoke()
            background?.invoke()
            Text("App version $version", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            updateNotice?.let { Notice(StatusKind.INFO, it) }
            if (onSignOut != null) {
                OutlineButton("Sign out", { confirm = true }, danger = true)
                if (confirm) SignOutDialog(onSignOut = { confirm = false; onSignOut() }, onCancel = { confirm = false })
            }
        }
    }
}
