package com.example.erp.app

import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.edit
import com.example.erp.core.SignedDecision

/**
 * b137 (G2, core `SignedDecision` SD19): decisions the outbox keeps send only while the app is open (SD10). When the
 * app leaves the front with such decisions waiting, one ordinary entry says how many ("1 decision is waiting to send.
 * Open the app to send it."): no document, name or amount (rule 6). It comes again when a network returns (a job with
 * a network need, planned when the phone had none) and once [SignedDecision.REMIND_BEFORE_MS] before the first one's
 * resend window ends. A tap opens the app, which sends at its unlock. The jobs never send or read anything.
 *
 * Kept outside the safe: the count and the last window's end only (no content), so a locked or closed app can remind.
 * Every wipe ([SendSafe.wipe]) takes them and the entry; the open app's return takes the entry.
 *
 * ponytail: the network job is planned only when the phone had no network as the app left; a signal lost and found later
 * gives no new entry (the 2-hour one still comes). A connectivity listener would cover it if testers miss it.
 */
class DecisionReminder : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        remind(applicationContext)
        return false
    }

    override fun onStopJob(params: JobParameters): Boolean = false

    companion object {
        const val NETWORK_ID = 4304
        const val LATE_ID = 4305

        /** The phone's number for the entry. */
        const val ENTRY_ID = 310
        const val CHANNEL = "decisions-waiting"
        private const val PREFS = "decision-reminder"
        /** Each kept decision's own window end, comma-separated (0: none): times only, never content. */
        private const val ENDS = "ends"
        private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

        /**
         * Opus P319: whether the app is in front (between `onStart` and `onStop`). A job is held back only then, never
         * by [Session.isOpen]: the session stays open for a while after leaving, and a job that ran then is not planned
         * again, so its sounding entry would be lost.
         */
        internal val inFront: Boolean get() = started.get() > 0

        /** Opus P319: copies of the app started and not yet stopped, so an old copy stopping late never clears it. */
        internal val started = java.util.concurrent.atomic.AtomicInteger(0)

        /** A test sets the clock and whether the phone has a network. */
        internal var now: () -> Long = System::currentTimeMillis
        internal var online: (Context) -> Boolean = { context ->
            context.getSystemService(ConnectivityManager::class.java)?.let { it.getNetworkCapabilities(it.activeNetwork) }
                ?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
        }

        private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        private fun scheduler(context: Context) = context.getSystemService(JobScheduler::class.java)
        private fun job(context: Context, id: Int) = JobInfo.Builder(id, ComponentName(context, DecisionReminder::class.java)).setPersisted(true)

        /**
         * The app left the front (`MainActivity.onStop`). Open: the outbox's kept decisions counted and kept; locked: the
         * count kept at the last open leave stands. Then the entry, and the jobs that bring it again.
         */
        fun left(context: Context) {
            val app = context.applicationContext
            started.updateAndGet { maxOf(0, it - 1) }
            if (Session.isOpen) {
                val waiting = refresh(app) ?: return
                waiting.remindAt?.let { at -> scheduler(app)?.schedule(job(app, LATE_ID).setMinimumLatency(maxOf(0L, at - now())).build()) }
            }
            // Opus b137: the person just left the app; only the jobs' entry may sound.
            if (!post(app, silent = true)) return
            if (!online(app)) {
                val network = NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED).build()
                scheduler(app)?.schedule(job(app, NETWORK_ID).setRequiredNetwork(network).build())
            }
        }

        /** Back in front (`MainActivity.onStart`): the entry goes, the count follows the outbox while open; the app sends what waits at its unlock. */
        fun back(context: Context) {
            started.incrementAndGet()
            NotificationManagerCompat.from(context).cancel(ENTRY_ID)
            if (Session.isOpen) refresh(context.applicationContext)
        }

        /**
         * Opus b137: the kept count follows the outbox (a kept decision settled or taken, the app back in front), so a job
         * never says a stale number; none left: [cancel]. Only while open (the outbox is read); null when nothing waits.
         */
        internal fun refresh(context: Context, store: OutboxStore = OutboxStore.of(context)): SignedDecision.Waiting? {
            val app = context.applicationContext
            if (!Session.isOpen) return null
            val waiting = SignedDecision.waiting(store.waiting, store.clockOffsetS, now())
            if (waiting.count == 0) return null.also { cancel(app) }
            prefs(app).edit(commit = true) { putString(ENDS, waiting.ends.joinToString(",")) }
            return waiting
        }

        /** Every wipe, and nothing left waiting: the entry, the jobs and the count go. */
        fun cancel(context: Context) {
            val app = context.applicationContext
            scheduler(app)?.apply { cancel(NETWORK_ID); cancel(LATE_ID) }
            prefs(app).edit(commit = true) { clear() }
            NotificationManagerCompat.from(app).cancel(ENTRY_ID)
        }

        /**
         * A job ran: the entry again, unless the app is in front and open (it sends then). In front but locked it comes
         * too (Opus P319): a job is never planned again, and the person may leave without unlocking.
         */
        internal fun remind(context: Context) {
            if (inFront && Session.isOpen) return
            // Opus b137: the silent entry from leaving goes first, so this one sounds (only-alert-once would hush it).
            NotificationManagerCompat.from(context).cancel(ENTRY_ID)
            post(context.applicationContext, silent = false)
        }

        /** The entry with the kept count; false when none is shown (nothing waits, all windows ended, no key, alerts blocked). */
        @SuppressLint("MissingPermission") // checked by AlertCenter.allowed()
        private fun post(app: Context, silent: Boolean): Boolean {
            val prefs = prefs(app)
            // Owner's review of P319: decisions whose own window ended are left out of the count.
            val ends = prefs.getString(ENDS, null).orEmpty().split(',').mapNotNull { it.toLongOrNull() }
            val words = SignedDecision.waitingWords(SignedDecision.stillWaiting(ends, now())) ?: return false.also { cancel(app) }
            if (!PhoneLock.hasKey(app) || !AlertCenter.allowed(app)) return false
            app.getSystemService(NotificationManager::class.java).createNotificationChannel(
                NotificationChannel(CHANNEL, "Approvals: waiting to send", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "A decision saved on this phone waits to be sent. Normal sound."
                },
            )
            val open = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            val entry = NotificationCompat.Builder(app, CHANNEL)
                .setSmallIcon(R.drawable.ic_bell)
                .setContentTitle(words)
                .setContentIntent(PendingIntent.getActivity(app, ENTRY_ID, open, FLAGS))
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .setSilent(silent)
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                // Safe to show in full on a locked phone: it holds nothing but a count.
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            NotificationManagerCompat.from(app).notify(ENTRY_ID, entry.build())
            return true
        }
    }
}
