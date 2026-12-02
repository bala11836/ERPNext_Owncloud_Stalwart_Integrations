package com.example.erp.app.hybrid

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.ParcelUuid
import android.os.SystemClock
import android.util.Log
import androidx.compose.runtime.Composable
import androidx.fragment.app.FragmentActivity
import com.example.erp.app.AppKey
import com.example.erp.app.KeyOutcome
import com.example.erp.core.Asserted
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.hybrid.Answer
import com.example.erp.core.hybrid.Ask
import com.example.erp.core.hybrid.End
import com.example.erp.core.hybrid.Gate
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import com.example.erp.core.hybrid.Out
import com.example.erp.core.hybrid.Session
import java.io.IOException
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit

/** Reads one QR code's text from the camera; null when the person gave up. */
typealias QrReader = @Composable (onRead: (String?) -> Unit) -> Unit

/**
 * The own QR route's one switch (P82; owner 26 Nov 2026: a separate, removable part, retired when no phone below
 * Android 14 is left). [ON] false: More has no "Sign in on a computer" and nothing of `hybrid` runs. To remove the
 * route entirely: this folder, core's `hybrid` folder and their tests, the `Tool.COMPUTER` row in AppFrame, and the
 * three Bluetooth lines in the manifest.
 */
object HybridRoute {
    const val ON = true

    /**
     * The QR reader. None yet: the app has no barcode reader, and the trial's (Google's code scanner in Play
     * services) is not added without the MD's and sir's choice (question in the report, cleanup row 2.66). Until one is
     * set, the route is not offered.
     */
    val reader: QrReader? = null

    /** Shown under More only with the switch on, a reader, and this build's sign-in host ([AppKey.scope]). */
    fun shown(): Boolean = ON && reader != null && AppKey.scope() != null
}

/** Where one sign-in on a computer stands, for the screen. */
sealed interface RunState {
    data object Connecting : RunState
    data object Waiting : RunState
    data object Connected : RunState
    data object Fingerprint : RunState

    /** The answer went to the computer; the tunnel waits a few seconds for its shutdown. */
    data object Answered : RunState
    class Ended(val sentence: String, val done: Boolean) : RunState
}

/**
 * The CTAP status and the person's sentence for each way the key's use ended (H11, H13, H19); the key's own sentence
 * where it has one.
 */
internal fun answerOf(outcome: KeyOutcome<*>): Answer = when (outcome) {
    is KeyOutcome.Done -> when (val value = outcome.value) {
        is Created -> Answer.Made(value)
        is Asserted -> Answer.Signed(value)
        else -> Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, AppKey.CHIP)
    }
    KeyOutcome.Cancelled -> Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, HybridWords.CANCELLED)
    KeyOutcome.Gone -> Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NO_KEY)
    KeyOutcome.AlreadyRegistered -> Answer.Refused(Hybrid.STATUS_CREDENTIAL_EXCLUDED, HybridWords.ALREADY_HERE)
    KeyOutcome.NotSupported -> Answer.Refused(Hybrid.STATUS_UNSUPPORTED_ALGORITHM, HybridWords.NO_ES256)
    // Another relying party, or no sign-in host in this build: there is no key for it here.
    is KeyOutcome.Trouble -> if (outcome.sentence == AppKey.WRONG_SERVICE) Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NOT_OUR_SITE)
    else Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, outcome.sentence)
}

/** The request types of the app's key for one [Ask]; null only when `fromHybrid` refuses it (then "the request could not be read"). */
internal fun requestOf(scope: KeyScope, ask: Ask): Any? = when (ask) {
    is Ask.Make -> CreateRequest.fromHybrid(scope, ask.rpId, ask.clientDataHash, ask.userHandle, ask.algorithms, ask.excluded)
    is Ask.Sign -> GetRequest.fromHybrid(scope, ask.rpId, ask.clientDataHash, ask.allowed)
}

/**
 * One sign-in on a computer on this phone: moves the [Session]'s bytes between the relay ([RelaySocket]) and the
 * Bluetooth advert, and asks the fingerprint through [AppKey]. All of the session, and every decision about a made key,
 * runs on one thread ([worker]); the relay is read on another; Bluetooth and the fingerprint question on the main
 * thread. The log gets the session's notes only (types and numbers; never a key, a site or a name) and exception class
 * names.
 *
 * A key made for the computer: never confirmed here (the server's acceptance is not visible on this route; AppKey
 * confirms it when the server first names it, PK29); discarded when the answer never reached the computer.
 */
class HybridRun private constructor(private val activity: FragmentActivity, private val scope: KeyScope, private val session: Session, private val onState: (RunState) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadScheduledExecutor { Thread(it, "hybrid") }
    private val key = AppKey(activity)

    // On the worker only.
    private var relay: RelaySocket? = null
    private var made: ByteArray? = null
    private var ended = false

    // On the main thread only.
    private var announcer: Announcer? = null

    private fun now() = SystemClock.elapsedRealtime()

    /** Runs [step] on the worker; a fault in it ends the sign-in. [rejected] runs here when the sign-in already ended. */
    private fun later(rejected: () -> Unit = {}, step: () -> Unit) {
        try {
            worker.execute { guarded(step) }
        } catch (e: RejectedExecutionException) {
            Log.i(TAG, "a step after the end, dropped")
            rejected()
        }
    }

    private fun guarded(step: () -> Unit) {
        try {
            step()
        } catch (e: Exception) {
            Log.e(TAG, "a fault in the sign-in: ${e.javaClass.simpleName}")
            if (!ended) {
                val answered = session.phase == Session.Phase.ANSWERED // the computer has the answer: still done
                finish(End(if (answered) HybridWords.SIGNED else HybridWords.FAULT, done = answered))
            }
        }
    }

    private fun begin() {
        worker.scheduleWithFixedDelay({ guarded { apply(session.check(now())) } }, 1, 1, TimeUnit.SECONDS)
        later(step = ::connect)
    }

    private fun connect() {
        val opened = try {
            RelaySocket.open(RelaySocket.tls(Hybrid.CONNECT_MS.toInt()), Hybrid.RELAY_HOST, session.tunnelPath)
        } catch (e: IOException) {
            Log.w(TAG, "the relay did not open a tunnel: ${e.javaClass.simpleName}")
            return apply(session.closed())
        }
        relay = opened
        apply(session.opened(Hybrid.routingId(opened.headers["x-cable-routing-id"]), now()))
        if (ended) return
        Thread({
            try {
                while (true) {
                    val message = opened.receive() ?: break
                    later { apply(session.received(message, now())) }
                }
            } catch (e: IOException) {
                Log.i(TAG, "the relay connection ended: ${e.javaClass.simpleName}")
            }
            later { apply(session.closed()) }
        }, "hybrid-relay").start()
    }

    /** On [worker] only. */
    private fun apply(out: Out) {
        if (ended) return
        out.note?.let { Log.i(TAG, it) }
        for (message in out.send) {
            try {
                relay?.send(message)
            } catch (e: IOException) {
                Log.i(TAG, "the relay connection ended while sending: ${e.javaClass.simpleName}")
                return apply(session.closed())
            }
        }
        out.end?.let { return finish(it) }
        out.advert?.let { data -> main.post { announce(data) } }
        out.ask?.let { ask -> main.post { askKey(ask) } }
        val state = when (session.phase) {
            Session.Phase.CONNECTING -> RunState.Connecting
            Session.Phase.ANNOUNCING -> RunState.Waiting
            Session.Phase.CONNECTED -> RunState.Connected
            Session.Phase.ASKING -> RunState.Fingerprint
            Session.Phase.ANSWERED -> RunState.Answered
            Session.Phase.ENDED -> return
        }
        if (session.phase != Session.Phase.ANNOUNCING) main.post { announcer?.stop() } // the computer found the phone
        main.post { onState(state) }
    }

    private fun announce(data: ByteArray) {
        val failed: (String) -> Unit = { sentence -> later { apply(session.failed(sentence, "Bluetooth advert failed")) } }
        announcer = Announcer(activity).also { it.start(data, failed) }
    }

    /** On the main thread: the fingerprint question; its outcome is handed to the worker. */
    private fun askKey(ask: Ask) {
        when (val request = requestOf(scope, ask)) {
            is CreateRequest -> key.makeCredential(activity, request, AppKey.MAKE) { outcome ->
                // The sign-in ended before this could run: the new key never reaches anyone.
                later(rejected = { if (outcome is KeyOutcome.Done) discard(outcome.value.credentialId) }) {
                    if (outcome is KeyOutcome.Done) {
                        if (ended) discard(outcome.value.credentialId) else made = outcome.value.credentialId
                    }
                    apply(session.answered(answerOf(outcome), now()))
                }
            }
            is GetRequest -> key.getAssertion(activity, request, AppKey.SIGN_ON_COMPUTER) { outcome ->
                later { apply(session.answered(answerOf(outcome), now())) }
            }
            else -> later { apply(session.answered(Answer.Refused(Hybrid.STATUS_INVALID_CBOR, HybridWords.BAD_REQUEST), now())) }
        }
    }

    private fun discard(id: ByteArray) {
        if (!key.discard(id)) Log.w(TAG, "the made key was not discarded")
    }

    /** On [worker] only. Whatever the relay does, the gate opens, the advert stops and the screen is told. */
    private fun finish(end: End) {
        ended = true
        Log.i(TAG, if (end.done) "ended: answered" else "ended: not answered")
        try {
            relay?.close()
        } catch (e: IOException) {
            Log.w(TAG, "the relay connection did not close cleanly: ${e.javaClass.simpleName}")
        } finally {
            if (!end.done) made?.let(::discard)
            main.post {
                announcer?.stop()
                onState(RunState.Ended(end.sentence, end.done))
            }
            Gate.leave()
            worker.shutdown()
        }
    }

    /** The person left the screen: the sign-in ends, nothing more is sent. */
    fun stop() = later { apply(session.stop()) }

    companion object {
        private const val TAG = "Hybrid"

        /**
         * H1-H3: starts one sign-in from the QR code's [text], or says at once why not ([onState] gets [RunState.Ended]
         * and null comes back). Bluetooth and its permission are the screen's to check first.
         */
        fun start(activity: FragmentActivity, scope: KeyScope, text: String, onState: (RunState) -> Unit): HybridRun? {
            val qr = try {
                Hybrid.parseQr(text)
            } catch (e: IllegalArgumentException) {
                Log.i(TAG, "not a sign-in code")
                onState(RunState.Ended(HybridWords.NOT_A_CODE, done = false))
                return null
            }
            Gate.enter(qr)?.let { sentence ->
                onState(RunState.Ended(sentence, done = false))
                return null
            }
            onState(RunState.Connecting)
            return HybridRun(activity, scope, Session(qr, scope, SystemClock.elapsedRealtime()), onState).also { it.begin() }
        }

        /** Why this phone cannot announce itself now, or null when it can (the screen asks the permission itself). */
        fun bluetoothProblem(context: Context): String? {
            val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter ?: return HybridWords.NO_BLUETOOTH
            if (!context.packageManager.hasSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE)) return HybridWords.NO_BLUETOOTH
            if (!adapter.isEnabled) return HybridWords.BLUETOOTH_OFF
            // On, but this phone cannot send adverts (no Bluetooth LE advertising): switching it on again does not help.
            if (adapter.bluetoothLeAdvertiser == null) return HybridWords.NO_BLUETOOTH
            return null
        }

        /** Android 12 and newer ask for "Nearby devices" (advertising); older phones have it from the install. */
        fun needsPermission(context: Context): Boolean =
            Build.VERSION.SDK_INT >= 31 && context.checkSelfPermission(Manifest.permission.BLUETOOTH_ADVERTISE) != PackageManager.PERMISSION_GRANTED
    }
}

/**
 * The Bluetooth advert (CTAP 2.2 section 11.5.1): the 20 bytes as service data of the FIDO service, not connectable,
 * no device name, for at most the handshake's time limit. The permission is checked right before ([HybridRun.needsPermission]).
 */
private class Announcer(private val context: Context) {
    private var callback: AdvertiseCallback? = null

    private fun advertiser() = context.getSystemService(BluetoothManager::class.java)?.adapter?.takeIf { it.isEnabled }?.bluetoothLeAdvertiser

    @SuppressLint("MissingPermission") // checked just before, and a refusal (SecurityException) is caught
    fun start(data: ByteArray, failed: (String) -> Unit) {
        if (HybridRun.needsPermission(context)) return failed(HybridWords.BLUETOOTH_REFUSED)
        val advertiser = advertiser() ?: return failed(HybridWords.BLUETOOTH_OFF)
        val uuid = ParcelUuid.fromString(Hybrid.SERVICE_UUID)
        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH)
            .setConnectable(false)
            .setTimeout(Hybrid.HANDSHAKE_MS.toInt())
            .build()
        val advert = AdvertiseData.Builder().addServiceUuid(uuid).addServiceData(uuid, data).setIncludeDeviceName(false).build()
        val made = object : AdvertiseCallback() {
            override fun onStartFailure(errorCode: Int) {
                Log.w("Hybrid", "Bluetooth advert refused (code $errorCode)")
                failed(HybridWords.ADVERT_FAILED)
            }
        }
        callback = made
        try {
            advertiser.startAdvertising(settings, advert, made)
        } catch (e: SecurityException) {
            callback = null
            failed(HybridWords.BLUETOOTH_REFUSED)
        }
    }

    @SuppressLint("MissingPermission") // as in start
    fun stop() {
        val made = callback ?: return
        callback = null
        try {
            advertiser()?.stopAdvertising(made)
        } catch (e: SecurityException) {
            Log.w("Hybrid", "the Bluetooth advert could not be stopped: the permission was taken back; it ends at its time limit")
        }
    }
}
