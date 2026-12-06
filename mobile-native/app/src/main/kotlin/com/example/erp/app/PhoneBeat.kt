package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.Door
import com.example.erp.core.Heartbeat
import com.example.erp.core.Transport
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * The key phone's heartbeat for the network rule (rules in core `Heartbeat`, round 8): while `same_network_rule` is
 * on, this phone is the key phone (its sign-in key was taken: `SignupStore.enrolled`) and the app is signed in and
 * unlocked, `phone_heartbeat` goes now and then every `same_network_check_minutes` (or the server's `check_minutes`),
 * with no fields, through the signed-in connection. Nothing of it is shown, except the sessions screen's one line when
 * the server ended other sign-ins. `phone_only`, `network_needed` or `rule_on` false: none again until the next start
 * answer.
 *
 * ponytail: a coroutine loop while the app's process lives and the app is unlocked, plus one at every start, unlock and
 * resume; no WorkManager (not a dependency). A closed or locked app sends none: the person's second devices are then
 * refused with `network_mismatch`, never this phone. Add WorkManager if second devices must stay signed in while the
 * phone's app is closed.
 */
class PhoneBeat(
    private val transport: Transport,
    private val keyPhone: () -> Boolean,
    private val signedIn: () -> Boolean,
    private val settings: () -> AppSettings = { SettingsInUse.now },
) {
    /** Other sign-ins the server ended since this app started (H7). */
    @Volatile
    var ended = 0
        private set

    @Volatile
    private var stopped = false
    private var loop: Job? = null
    private var seen: Door? = null

    /** One heartbeat when one is due: the minutes until the next, or null: none until the next start answer or [run]. */
    fun beat(): Int? {
        val now = settings()
        if (stopped || !Heartbeat.sends(now.sameNetworkRule, keyPhone(), signedIn())) return null
        val beat = Heartbeat.after(transport.call(Heartbeat.CALL, Heartbeat.ARGS, UUID.randomUUID().toString()), now.sameNetworkCheckMinutes)
        ended += beat.ended
        if (beat.stop) stopped = true
        return if (beat.stop) null else beat.minutes
    }

    /** Now, then every few minutes while one is due; an earlier loop ends. */
    @Synchronized
    fun run() {
        loop?.cancel()
        loop = PROCESS.launch {
            while (true) delay((beat() ?: break) * 60_000L)
        }
    }

    /** The door moved: a new start answer lifts a stop and sends; signed out, everything stops and is forgotten. */
    @Synchronized
    fun follow(door: Door) {
        if (door !is Door.In) {
            loop?.cancel()
            seen = null
            stopped = false
            ended = 0
        } else if (door !== seen) {
            seen = door
            stopped = false
            run()
        }
    }

    companion object {
        private val PROCESS = CoroutineScope(SupervisorJob() + Dispatchers.IO)

        @Volatile
        private var one: PhoneBeat? = null

        /** The app's one heartbeat, for the account's connection. */
        fun of(context: Context): PhoneBeat = one ?: synchronized(this) {
            one ?: context.applicationContext.let { app ->
                val account = Account.of(app)
                PhoneBeat(account.transport, keyPhone = { SignupStore(app).enrolled }, signedIn = { Session.isOpen && account.door is Door.In })
            }.also { one = it }
        }

        /** The sessions screen's quiet line (H7), or null. */
        val endedLine: String? get() = one?.ended?.let(Heartbeat::endedLine)
    }
}
