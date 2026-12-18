package com.example.erp.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.app.AlarmManager
import android.app.Application
import android.app.KeyguardManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.RingtoneManager
import android.os.Build
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.content.edit
import com.example.erp.core.About
import com.example.erp.core.AlertAction
import com.example.erp.core.AlertState
import com.example.erp.core.Alerts
import com.example.erp.core.Lead
import com.example.erp.core.Maker
import com.example.erp.core.Slot
import com.example.erp.core.Strength
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/** The kinds of alert the person can switch in the phone's own settings. The app keeps no second set of switches. */
enum class AlertKind(val id: String, val title: String, val text: String, val importance: Int, val rings: Boolean = false) {
    APPROVALS("approvals", "Approvals: ringing", "Something waits for your decision. Rings and shows a full page.", NotificationManager.IMPORTANCE_HIGH, rings = true),
    APPROVALS_LIST("approvals-list", "Approvals: in the list", "Stays in the list after the ringing stops. No sound.", NotificationManager.IMPORTANCE_LOW),
    REJECTED("rejected", "Rejected", "Something you sent was rejected. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    WORK("work", "Tasks", "Work given to you, or overdue. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    CHAT("chat", "Chat", "A message for you. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    /** P149: the mail sender says `normal` or `silent` for each mail, so this kind can sound; a quiet mail is shown silently. */
    MAIL("mail-sound", "Mail", "New mail. Normal sound, or no sound for a quiet one.", NotificationManager.IMPORTANCE_DEFAULT),
    NOTICES("notices", "Notices", "Information. No sound.", NotificationManager.IMPORTANCE_LOW),
}

/** What can be done about blocked alerts. */
enum class Fix(val label: String) {
    ALLOW("Allow alerts"),
    APP_SETTING("Open the phone's setting"),
    KIND_SETTING("Open the phone's setting"),
    FULL_PAGE("Allow the full page"),
    ON_TOP("Allow it over other apps"),

    /** The phone's own page for this app (battery, autostart), else the battery list, else Settings (b11). */
    BATTERY("Open this app's settings"),
}

/** Whether alerts can show on this phone. [blocked] says why not in plain words, with the one thing that fixes it. */
data class AlertsView(
    val blocked: String? = null,
    val fix: Fix? = null,
    /** False on a phone (Android 14 and newer) where the person has not allowed the full page over the locked screen. */
    val fullPage: Boolean = true,
    /**
     * The full page while the phone is in use: true when the person allowed this app to open over other apps, false
     * when not yet, null on a phone that does not have that setting. Without it an approval comes as a banner then.
     */
    val onTop: Boolean? = true,
    /** False when this build was made without the values for Google's messaging: it can show alerts, but receives none. */
    val connected: Boolean = false,
    /** The address Google delivers this phone's alerts to. Shown in test builds only, for one test signal from the owner. */
    val address: String? = null,
    /**
     * Whether the server took this phone for the signed-in person's alerts (`register_device`, Account); null when
     * nobody is signed in. Never the address itself.
     */
    val registered: Boolean? = null,
    /** The phone's maker, for the steps that keep its battery rules from stopping alerts of a closed app. */
    val maker: Maker = Maker.OTHER,
    /**
     * Whether Android's battery optimisation leaves this app alone (`isIgnoringBatteryOptimizations`). True until read
     * (b126: Cockpit warns only on what the phone said).
     */
    val batteryFree: Boolean = true,
    /** b126 (A3): the kind "Approvals: ringing" is still at high importance (sound and pop-up); the person may lower it. */
    val approvalsLoud: Boolean = true,
    /** The part whose button opened none of its settings pages: the screen says, under it, where to go by hand. */
    val noPage: Fix? = null,
    /** Google gave this phone no delivery address: alerts cannot reach it (no Google Play services, or it failed). */
    val noAddress: Boolean = false,
    /**
     * b126: whether the phone allowed this app's alerts (Android 13 and newer ask; earlier: always). False: the app's
     * own page asks first ([AlertAsk]), at each start of the app and after a sign-in.
     */
    val granted: Boolean = true,
)

/**
 * b126 (seen on a Galaxy A17, Android 16: alerts arrived, nothing showed, nothing rang): the app's own page before the
 * phone's question, once per start of the app and per person signed in, while alerts are not allowed.
 */
object AlertAsk {
    const val TITLE = "Alerts on this phone"
    const val WHY = "Approvals ring on this phone, with a full page when the screen is locked. Without alerts nothing shows and nothing rings, so you miss them."

    /** For a person without Inbox: no promise of a ringing approval. */
    const val WHY_OTHERS = "Your alerts, like returned entries, tasks and chat, show on this phone. Without them nothing shows, so you may miss them."
    const val BY_HAND = "The phone does not ask again by itself. In the page that opens, switch on alerts for this app."
    const val LATER = "Not now"

    /** The phone's own question is asked at most this many times; refused that often, the button opens its settings. */
    const val ASKS = 2

    /** Who the page was shown to in this start of the app; another person signed in, or a new start: shown again. */
    @Volatile
    var shownFor: String? = null

    /** [decides]: the person has Inbox (each start and person); otherwise once per install ([seenOnce]). */
    fun due(view: AlertsView, who: String?, decides: Boolean = true, seenOnce: Boolean = false): Boolean =
        !view.granted && shownFor != (who ?: "") && (decides || !seenOnce)

    fun done(who: String?) {
        shownFor = who ?: ""
    }

    /** The fix for blocked alerts: the phone's question while it may still be asked, else the app's own alert settings. */
    fun fix(blocked: Fix?, sdk: Int, refused: Int): Fix? = if (blocked == Fix.ALLOW && (sdk < 33 || refused >= ASKS)) Fix.APP_SETTING else blocked

    /**
     * Cockpit's warning while approvals cannot reach the person here: its words and the one fix, the first thing missing
     * first; null: nothing missing. Alerts blocked: for everyone. For a person with Inbox ([decides], A3 of the
     * alert-delivery research) also: the approvals kind lowered, the full page over the locked screen (Android 14+),
     * and the battery not "No restriction", with the phone maker's first step in plain words.
     */
    fun gap(view: AlertsView, decides: Boolean): Pair<String, Fix>? = when {
        view.blocked != null && view.fix != null -> "Alerts are blocked: ${view.blocked} Approvals cannot ring, so you would miss them." to view.fix
        !decides -> null
        !view.approvalsLoud -> QUIET to Fix.KIND_SETTING
        !view.fullPage -> FULL_PAGE to Fix.FULL_PAGE
        !view.batteryFree -> (listOf(BATTERY) + view.maker.steps.take(1)).joinToString(" ") to Fix.BATTERY
        else -> null
    }

    const val QUIET = "Approvals are set to come quietly on this phone. Set \"Approvals: ringing\" to make a sound and show on the screen."
    const val FULL_PAGE = "Approvals cannot open a full page over the locked screen. Allow it, so an approval rings in front of you."
    const val BATTERY = "Battery saving may hold back approvals while the app is closed. Set this app's battery use to \"No restriction\"."
}

/**
 * Everything the app does with an alert on the phone. A signal comes in ([receive]), the rule in
 * [Alerts.handle] says what to show, and this shows or removes it. It works while the app is locked or closed and
 * touches nothing that is locked away: what it shows are the rule's fixed words, and what it remembers are short
 * fingerprints, never a reference or any content.
 *
 * A ringing alert is two entries, as in the earlier app: one that rings and opens the full page over a locked
 * screen and stops after [RING_MS], and a quiet one that stays in the list so the alert is not lost.
 */
object AlertCenter {
    const val OPEN_PLACE = "open-place"
    const val WORDS = "words"
    const val SLOT = "slot"
    const val ACTION_SHOW = "com.example.erp.app.ALERT_SHOW"
    const val ACTION_STOP = "com.example.erp.app.ALERT_STOP"
    const val ACTION_REMIND = "com.example.erp.app.ALERT_REMIND"
    const val ACTION_REMIND_DUE = "com.example.erp.app.ALERT_REMIND_DUE"

    /** b129: one thing's own reminder came due; its mark is the intent's data (one alarm per mark). */
    const val ACTION_SNOOZE_DUE = "com.example.erp.app.ALERT_SNOOZE_DUE"
    private const val SNOOZE_SCHEME = "snooze"
    const val OPEN_ITEM = "open-item"
    const val OPEN_START = "open-start"
    const val ITEM = "item"
    const val ABOUT = "about"
    private const val OPEN_ABOUT = "open-about"
    const val TEST = "test"
    const val RING_MS = 30_000L

    /** The alerts of a decision or of work, on which `bootstrap` `granted` is read again (contract round 6). */
    val REGRANT_KINDS = setOf("approval", "verify", "approve_on_phone", "returned", "given", "overdue")

    /**
     * "Remind me later": the person cannot choose, and it rings at every hour of the day (the developer's decision of
     * 28 November 2026). How many hours is a setting (B47, 2 by default). Test builds wait that many minutes instead,
     * so the repeat can be tried.
     */
    fun remindMs(hours: Int = SettingsInUse.now.remindHours): Long = if (BuildConfig.DEBUG) hours * 60_000L else hours * 60 * 60_000L

    /** A test build waits minutes, not hours ([remindMs]): its buttons and notes say so (walk F8). */
    fun remindShort(hours: Int = SettingsInUse.now.remindHours): String = if (BuildConfig.DEBUG) "Remind in ${minutes(hours)} (test)" else Alerts.remindShort(hours)

    /** The ring page's button: a test build says it waits minutes ("Remind in 2 minutes (test)"); a real build's words stay. */
    fun remindLabel(hours: Int = SettingsInUse.now.remindHours): String = if (BuildConfig.DEBUG) remindShort(hours) else Alerts.remindLabel(hours)

    fun remindNote(hours: Int): String = Alerts.remindNote(hours) + if (BuildConfig.DEBUG) " Test build: it comes back after ${minutes(hours)}." else ""

    private fun minutes(hours: Int) = if (hours == 1) "1 minute" else "$hours minutes"
    private const val REMIND_AT = "remind-at"
    private const val REMIND_ASKED = "remind-asked"
    private const val SNOOZES = "snoozes"

    /** b129: the one thing the approvals' ringing entry rings for now ("" for several, or none). */
    private const val RINGING = "ringing-item"
    private const val TOKEN = "token"
    private const val REFUSED = "refused-asks"
    private const val ASK_SEEN = "ask-seen"

    /** b126: what is kept per install, never emptied by [clear]. */
    private const val INSTALL_PREFS = "alerts-install"
    private const val PAGE_AT = "page-at"
    private const val PAGE_GAP_MS = 60_000L
    private const val OPEN_TOKEN = "open-token"
    private const val PREFS = "alerts"
    internal const val OLD_MAIL_KIND = "mail"
    private const val FIELD = "signal:"
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    private const val ARRIVED = "arrived"
    private const val LISTED = "listed"

    /** A1: the phone's number for the quiet backup alert of the background check ([checked]). */
    const val MISSED_ID = 300

    private fun kind(slot: Slot) = when (slot) {
        Slot.DECIDE -> AlertKind.APPROVALS_LIST
        Slot.REJECTED -> AlertKind.REJECTED
        Slot.MESSAGE -> AlertKind.CHAT
        Slot.MAIL -> AlertKind.MAIL
        Slot.NOTICE -> AlertKind.NOTICES
        Slot.WORK -> AlertKind.WORK
    }

    /** The phone's number for the ringing entry of a slot; the quiet entry uses the slot's own number. */
    private fun ringId(slot: Slot) = 100 + slot.id

    /** b126 (review): the phone's own test has its own entries, so it never replaces a real approval's or stops its ring. */
    internal const val TEST_ENTRY_ID = 900
    internal const val TEST_RING_ID = 901
    private fun entryId(alert: AlertAction.Show) = if (alert.test) TEST_ENTRY_ID else alert.slot.id
    private fun ringId(alert: AlertAction.Show) = if (alert.test) TEST_RING_ID else ringId(alert.slot)

    /** Makes the kinds known to the phone. Safe to call every time the app starts. */
    fun prepare(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        // P149: a person who had switched the old mail kind off keeps it off on the new one.
        val mailOff = manager.getNotificationChannel(OLD_MAIL_KIND)?.importance == NotificationManager.IMPORTANCE_NONE
        for (kind in AlertKind.entries) {
            val importance = if (kind == AlertKind.MAIL && mailOff && manager.getNotificationChannel(kind.id) == null) NotificationManager.IMPORTANCE_NONE else kind.importance
            val channel = NotificationChannel(kind.id, kind.title, importance).apply { description = kind.text }
            if (kind.rings) {
                // Approvals sound like a call, not like a message. The phone's silent mode still wins: this kind
                // never asks to get past "Do not disturb".
                channel.setSound(
                    RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE),
                    AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(),
                )
                channel.enableVibration(true)
            }
            manager.createNotificationChannel(channel)
        }
        // P149: the earlier mail kind could never sound, and the phone keeps a kind's sound once made: it goes.
        manager.deleteNotificationChannel(OLD_MAIL_KIND)
        noReminders(context) // a real build: a reminder alarm an older build left goes
    }

    fun allowed(context: Context) =
        Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    /** Opens the app itself at a place; the fingerprint is asked there before anything is shown. */
    fun openApp(context: Context, slot: Slot, item: String? = null, start: InboxJump.Start = InboxJump.Start.ITEM, about: About? = null): Intent = Intent(context, MainActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        .putExtra(OPEN_PLACE, slot.lead.name)
        // The place counts only with this app's own word (second review of b87ff11), like a shortcut.
        .putExtra(OPEN_TOKEN, token(context))
        // A shortcut names one thing, its sort and, at most, the screen to start on. It decides nothing by itself.
        .apply { if (item != null) putExtra(OPEN_ITEM, item).putExtra(OPEN_START, start.name).putExtra(OPEN_ABOUT, about?.code) }

    /** A random word only this app knows, kept with its alerts. It goes when they are cleared, with every old alert. */
    @Synchronized
    private fun token(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return prefs.getString(TOKEN, null) ?: java.util.UUID.randomUUID().toString().also { prefs.edit(commit = true) { putString(TOKEN, it) } }
    }

    /**
     * The one thing an alert of this app asked to open, and the screen to start on; null for anything else. The
     * app's first screen can be started by any app, so the wish counts only with this app's own word in it.
     */
    fun asked(context: Context, intent: Intent?): InboxJump? {
        // Reopened from the list of recent apps: Android hands over the old alert's wish again. It was followed once.
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        val item = intent.getStringExtra(OPEN_ITEM)?.takeIf { it.isNotEmpty() && it.length <= 200 } ?: return null
        if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null
        return InboxJump(item, InboxJump.Start.entries.find { it.name == intent.getStringExtra(OPEN_START) } ?: InboxJump.Start.ITEM, About.of(intent.getStringExtra(OPEN_ABOUT)))
    }

    /**
     * The place an alert of this app asked to open; null for anything else. The app's first screen can be started by
     * any app, so the place counts only with this app's own word in it, and not again from the list of recent apps.
     */
    fun placeAsked(context: Context, intent: Intent?): Lead? {
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        val place = intent.getStringExtra(OPEN_PLACE) ?: return null
        if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null
        return Lead.entries.find { it.name == place }
    }

    /** A waiting approval's mark as the server sends it (signal shape v 2). */
    private val MARK = Regex("[0-9a-f]{32}")

    private fun state(context: Context): AlertState {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        fun marks(name: String) = prefs.getStringSet(name, emptySet()).orEmpty().toSet()
        // Approvals are known by the server's 32-character mark since signal shape v 2; an older 16-character one can
        // never be removed by a signal, so it is dropped instead of ringing for ever (review, 30 Nov).
        fun serverMarks(name: String) = marks(name).filter { MARK.matches(it) }.toSet()
        // Each shown alert's `seq` as "mark=seq" (the owner's S5); an entry that cannot be read is no entry: its removal applies.
        val seqs = marks("seqs").mapNotNull { entry ->
            val mark = entry.substringBefore('=')
            (Alerts.seq(mapOf("seq" to entry.substringAfter('=', "")) ) as? Alerts.Seq.Of)?.takeIf { MARK.matches(mark) }?.let { mark to it.value }
        }.toMap()
        return AlertState(serverMarks("deciding"), serverMarks("rejected"), marks("chats"), prefs.getInt("mails", 0), prefs.getInt("notices", 0), serverMarks("work"), seqs, prefs.getString("several", null)?.takeIf { MARK.matches(it) })
    }

    /**
     * Set while the app is open on the screen and unlocked. What arrives then is shown inside the app instead of
     * over it: no banner and no full page; the entry goes to the phone's list without a sound.
     */
    @Volatile
    var inApp: ((AlertAction.Show) -> Unit)? = null

    /**
     * Also set while the app is open and unlocked: told, with no words and no sound, that a `remove` took away an
     * Inbox alert (decided elsewhere), so the frame reads Inbox's number again (b11, with b9's re-read).
     */
    @Volatile
    var inAppGone: (() -> Unit)? = null

    /**
     * S7 (BG-S9): set while the app's screen exists (also in the background): a `send_wake` runs the outbox's sending,
     * after the 0 to 60 s spread. It sends only while the app is unlocked ([Session.isOpen]); a closed or locked app sends
     * through the background job instead (BG-1, `SendJob`, planned by [AlertService] on the same wake-up).
     */
    @Volatile
    var sendWake: (() -> Unit)? = null

    /** BG-S9 and the number check's `receiver_wake` (RV-S4): content-free wake-ups, never shown, never counted. */
    val WAKE_KINDS = setOf(com.example.erp.core.Alerts.SEND_WAKE, com.example.erp.core.Alerts.RECEIVER_WAKE)

    /** b74: also set while the app is open and unlocked: a mail alert (new or read elsewhere) arrived, so Mail reads again. */
    @Volatile
    var inAppMail: (() -> Unit)? = null

    @SuppressLint("MissingPermission") // checked by allowed(), which the check tool does not follow
    /**
     * @param page whether this alert may open the full page over a phone in use: only something new, the person's
     *   own reminder or their own test. A repeated signal rings the banner and nothing more.
     */
    private fun show(context: Context, alert: AlertAction.Show, page: Boolean) {
        val manager = NotificationManagerCompat.from(context)
        val inside = inApp?.takeIf { Session.isOpen }
        if (inside != null) {
            if (allowed(context)) manager.notify(entryId(alert), entry(context, alert).setSilent(true).build())
            // Something that waits for the person themselves gets a line in the app and one short sound; a chat or a
            // mail only changes its number.
            if (alert.strength != Strength.QUIET && alert.slot.lead == Lead.INBOX) {
                // The sound only where the person allows this app's alerts and the ringing kind; the line always.
                if (blocked(context) == null) runCatching { RingtoneManager.getRingtone(context, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION))?.play() }
                inside(alert)
            }
            return
        }
        if (!allowed(context)) return
        // The quiet entry first: it is what stays in the list after the ringing stops.
        manager.notify(entryId(alert), entry(context, alert).build())
        if (alert.strength != Strength.RING) return
        manager.notify(ringId(alert), ring(context, alert).build())
        if (!alert.test && alert.slot == Slot.DECIDE) context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putString(RINGING, alert.item.orEmpty()) }
        // A locked or dark phone gets the full page from the phone itself. A phone in use gets only the banner,
        // unless the person allowed this app to open over other apps: then the same page is opened here.
        if (page && onTop(context) == true && inUse(context) && pageDue(context)) runCatching { context.startActivity(page(context, alert)) }
    }

    /**
     * A1: the background check read "what waits for me" ([listed], by mark). Something new that no shown alert stands
     * for gets one quiet entry with the count only ([Alerts.missed]); a tap opens Inbox. The list is kept for the next check.
     */
    @SuppressLint("MissingPermission") // checked by allowed()
    @Synchronized
    fun checked(context: Context, listed: Set<String>) {
        if (!PhoneLock.hasKey(context)) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val words = Alerts.missed(listed, state(context), prefs.getStringSet(LISTED, emptySet()).orEmpty())
        prefs.edit(commit = true) { putStringSet(LISTED, listed.take(Alerts.MAX_MARKS).toSet()) }
        if (words != null && allowed(context)) NotificationManagerCompat.from(context).notify(MISSED_ID, entry(context, AlertAction.Show(Slot.DECIDE, words, Strength.QUIET)).build())
    }

    /**
     * One signal: from Google while the app is closed, or a test made on the phone.
     *
     * @param once A4, a push from Google: a repeat of one already handled (a server retry after a lost answer) is
     *   dropped ([Alerts.repeatKey]); a push is remembered only once it was handled here, so one refused (no key) or
     *   cut short counts as new when it comes again. A push without a usable key always counts as new.
     */
    @Synchronized
    fun receive(context: Context, data: Map<String, String>, tell: Boolean = true, once: Boolean = false) {
        // A phone without its key (never made, or erased after five misses) shows nothing: there is nobody to show it to.
        if (!PhoneLock.hasKey(context)) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val key = if (once) Alerts.repeatKey(data) else null
        val arrived = key?.let { prefs.getString(ARRIVED, null)?.split('\n')?.filter { it.isNotEmpty() }.orEmpty() }
        if (key != null && key in arrived!!) return
        val before = state(context)
        val (after, action) = Alerts.handle(data, before)
        // An alert arrived for a mark (anything but its removal): Inbox's reading under way must not take it away.
        data["mark"]?.let { mark ->
            if (mark !in after.deciding && mark !in after.rejected && mark !in after.work && mark != after.several) changedAt.remove(mark)
            else if (data["kind"] != "remove") changedAt[mark] = ++generation
        }
        // P183: the Several alert arrived, also one without a usable mark: a reading under way must not take it away.
        if (data["kind"] == "approve_on_phone" && data["about"] == "approvals") after.several?.let { changedAt[it] = ++generation }
        if (after != before) prefs.edit(commit = true) {
            putStringSet("deciding", after.deciding); putStringSet("rejected", after.rejected); putStringSet("chats", after.chats)
            putInt("mails", after.mails); putInt("notices", after.notices); putStringSet("work", after.work)
            putStringSet("seqs", after.seqs.map { (mark, seq) -> "$mark=$seq" }.toSet())
            putString("several", after.several)
        }
        // b129: a thing taken off what waits takes its own reminder with it.
        com.example.erp.core.Snoozes.endedBy(data, before, after)?.let { unsnooze(context, it) }
        val manager = NotificationManagerCompat.from(context)
        when (action) {
            is AlertAction.Remove -> {
                manager.cancel(action.slot.id)
                manager.cancel(ringId(action.slot))
                RingActivity.close(action.slot)
                if (action.slot == Slot.DECIDE) {
                    stopReminding(context) // nothing waits any more
                    manager.cancel(MISSED_ID) // A1: nor does the background check's count
                }
            }
            // Over a phone in use only for an approval the phone did not know yet, or the phone's own test.
            is AlertAction.Show -> show(context, action, page = action.test || after.deciding.size > before.deciding.size || (after.several != null && after.several != before.several))
            AlertAction.Ignore -> Unit
        }
        // A4: handled: a repeat of it is dropped from now on.
        if (key != null) Alerts.firstArrival(arrived!!, key)?.let { after -> prefs.edit(commit = true) { putString(ARRIVED, after.joinToString("\n")) } }
        // A removal of something in Inbox: the open app reads its number again. Not for Inbox's own reading ([tell]).
        val slot = (action as? AlertAction.Remove)?.slot ?: (action as? AlertAction.Show)?.slot
        if (tell && data["kind"] == "remove" && slot?.lead == Lead.INBOX && Session.isOpen) inAppGone?.invoke()
        // Cleanup 2.88 e: a mail alert, new or read elsewhere, makes the open Mail read again (never the app's own "seen").
        if (tell && slot == Slot.MAIL && Session.isOpen) inAppMail?.invoke()
    }

    /** The entry that stays in the list. Only the rule's fixed words: no second line, no name, no amount. */
    private fun entry(context: Context, alert: AlertAction.Show) = NotificationCompat.Builder(context, kind(alert.slot).id)
        .setSmallIcon(R.drawable.ic_bell)
        .setContentTitle(alert.words)
        .setContentIntent(open(context, alert))
        .setAutoCancel(true)
        // A ringing alert makes its sound through its ringing entry; a count that only goes down makes none.
        .setOnlyAlertOnce(alert.strength != Strength.ALERT)
        // Mail's kind can sound (P149): a mail the sender marked quiet, or a count going down, is shown silently.
        .apply { if (alert.slot == Slot.MAIL && alert.strength == Strength.QUIET) setSilent(true) }
        .setCategory(NotificationCompat.CATEGORY_STATUS)
        // Safe to show in full on a locked phone, because it holds nothing private.
        .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)

    /**
     * Opens the app at the alert's place; when exactly one thing waits, at that thing. Each different target has its
     * own number, because the phone tells such requests apart by number, not by what they carry.
     */
    private fun open(context: Context, alert: AlertAction.Show, start: InboxJump.Start = InboxJump.Start.ITEM): PendingIntent {
        val number = alert.slot.id + if (alert.item == null) 0 else 200 + 100 * start.ordinal
        return PendingIntent.getActivity(context, number, openApp(context, alert.slot, alert.item, start, alert.about), FLAGS)
    }

    /** The full page of a ringing alert: its fixed words and what it may lead to. */
    private fun page(context: Context, alert: AlertAction.Show): Intent =
        Intent(context, RingActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
            .putExtra(WORDS, alert.words).putExtra(SLOT, alert.slot.name).putExtra(ITEM, alert.item).putExtra(ABOUT, alert.about?.code).putExtra(TEST, alert.test)

    /** The screen is on and the phone is unlocked: the person is doing something else on it. Never during a call. */
    private fun inUse(context: Context): Boolean =
        context.getSystemService(PowerManager::class.java).isInteractive && !context.getSystemService(KeyguardManager::class.java).isKeyguardLocked &&
            context.getSystemService(AudioManager::class.java).mode == AudioManager.MODE_NORMAL

    /** The page is not thrown over the person's work again and again: at most once in [PAGE_GAP_MS]. */
    private fun pageDue(context: Context): Boolean {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val now = SystemClock.elapsedRealtime()
        val last = prefs.getLong(PAGE_AT, 0L)
        if (last in 1..now && now - last < PAGE_GAP_MS) return false
        prefs.edit(commit = true) { putLong(PAGE_AT, now) }
        return true
    }

    /**
     * Whether this app may open its full page over other apps: the person's own switch in the phone's settings.
     * Null on a phone that has no such switch (phones with little memory do not).
     */
    fun onTop(context: Context): Boolean? = when {
        context.getSystemService(ActivityManager::class.java).isLowRamDevice -> null
        else -> Settings.canDrawOverlays(context)
    }

    /**
     * The entry that rings: on a locked phone it opens the full page ([RingActivity]); on a phone in use it is a
     * banner with the same choices. No choice decides anything: "Approve", "Reject" and "Open" lead to the app and
     * its fingerprint, where the person sees the thing first; "Remind in 2 hours" (the set hours) only stops the ringing for now.
     */
    private fun ring(context: Context, alert: AlertAction.Show): NotificationCompat.Builder {
        val id = ringId(alert)
        val page = PendingIntent.getActivity(context, id, page(context, alert), FLAGS)
        // b129: "Remind" carries the one thing that rang (none when several did), so it is reminded of on its own.
        fun tap(action: String) = PendingIntent.getBroadcast(context, id, Intent(context, AlertReceiver::class.java).setAction(action).putExtra(SLOT, alert.slot.name).putExtra(TEST, alert.test).putExtra(ITEM, alert.item).putExtra(ABOUT, alert.about?.code), FLAGS)
        val builder = NotificationCompat.Builder(context, AlertKind.APPROVALS.id)
            .setSmallIcon(R.drawable.ic_bell)
            .setContentTitle(alert.words)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setFullScreenIntent(page, true)
            .setContentIntent(page)
            .setAutoCancel(true)
            .setTimeoutAfter(RING_MS)
        return when {
            alert.test -> builder.addAction(0, "Stop", tap(ACTION_STOP)).addAction(0, "Open", open(context, alert))
            // The phone shows three choices on a banner at most; "Delegate" is on the full page and in the thing itself.
            // Only the test build's stand-in has these shortcuts. The real Inbox opens the thing at its detail view,
            // where its own buttons (Approve and Reject, or Verify and Flag) are: here "Approve" would promise too much.
            alert.item != null && standInShortcuts() -> builder.addAction(0, "Approve", open(context, alert)).addAction(0, "Reject", open(context, alert, InboxJump.Start.REJECT)).addAction(0, remindShort(), tap(ACTION_REMIND))
            remindOffered() -> builder.addAction(0, "Open", open(context, alert)).addAction(0, remindShort(), tap(ACTION_REMIND))
            else -> builder.addAction(0, "Open", open(context, alert)).addAction(0, "Stop", tap(ACTION_STOP))
        }
    }

    /**
     * Whether "Remind me later" is offered: test builds only, until the phone can ask "what waits for me" before it
     * rings again (handbook 4.13; cleanup 2.27a, 2.33c). A lost removal would otherwise ring on for ever. A real build
     * offers "Stop" instead, and the server's own reminders come while something waits.
     */
    fun remindOffered(): Boolean = offerRemind

    /** [remindOffered]'s value; a test sets it to play a real build. */
    @Volatile
    internal var offerRemind = BuildConfig.DEBUG

    /**
     * A real build sets no reminder and keeps none: one an older build left behind would ring every 2 hours with no
     * button to stop it (second review of b87ff11). True when reminders are not offered (and any was dropped).
     */
    private fun noReminders(context: Context): Boolean {
        if (remindOffered()) return false
        stopReminding(context)
        for (mark in snoozed(context).keys) unsnooze(context, mark)
        return true
    }

    /**
     * Opens the first of [pages] that [start] can open. A maker may leave a page out or refuse it to other apps: that
     * is written to the log (its kind only) and the next one is tried. False when none opened.
     */
    fun openFirst(pages: List<Intent>, start: (Intent) -> Unit): Boolean {
        for (page in pages) {
            try {
                start(page)
                return true
            } catch (e: android.content.ActivityNotFoundException) {
                android.util.Log.w("Alerts", "no such settings page: ${page.action}")
            } catch (e: SecurityException) {
                android.util.Log.w("Alerts", "settings page refused: ${page.action}")
            }
        }
        return false
    }

    /**
     * Goes up with every arriving alert that has a mark; [changedAt] is the number of each shown mark's last arrival.
     * In memory only: a reading of Inbox does not outlive the app's process. Never the server's `seq`.
     */
    private var generation = 0L
    private val changedAt = HashMap<String, Long>()

    /**
     * The marks of what this phone has an alert for that "what waits for me" lists (decisions and what came back),
     * with the count of arrivals and the kept `seq`s at this moment, for [noLongerWaiting].
     */
    @Synchronized
    fun waitingMarks(context: Context): KnownAlerts = state(context).let { KnownAlerts(it.deciding + it.rejected, generation, it.seqs, it.several) }

    /**
     * Inbox read "what waits for me" and these marks, which the phone had alerts for before that reading began, were
     * not in it: decided elsewhere, and their removal was lost. Each goes as its removal would (the owner's answer to
     * a lost removal, cleanup 2.33c), so counts and taps stay right. A mark whose alert arrived again after the reading
     * began is skipped: that alert is newer than the list (second review, 5 Dec). The removal carries the `seq` kept
     * when the reading began, so the ordering rule applies to it too.
     */
    @Synchronized // with receive(): no alert can arrive between the check and the removal
    fun noLongerWaiting(context: Context, known: KnownAlerts) {
        // A1: the person saw the whole list: the background check counts from it, and its backup alert has done its work.
        known.listed?.let { listed ->
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putStringSet(LISTED, listed.take(Alerts.MAX_MARKS).toSet()) }
            NotificationManagerCompat.from(context).cancel(MISSED_ID)
        }
        val now = state(context)
        for (mark in known.marks) {
            if ((changedAt[mark] ?: 0L) > known.generation) continue
            // N30 (the owner, 5 Dec): the list holds only `decide` records, and a `work` alert may carry a decision's mark (N29):
            // a mark whose decide alert is gone already must never take that work alert away.
            if (mark !in now.deciding && mark !in now.rejected && mark != now.several) continue
            receive(context, listOfNotNull("kind" to "remove", "mark" to mark, known.seqs[mark]?.let { "seq" to it.toString() }).toMap(), tell = false)
        }
    }

    /** Whether Android's battery optimisation leaves this app alone, so a closed app can be woken for an alert. */
    fun batteryFree(context: Context): Boolean = context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

    /**
     * Whether the ring page and the banner offer Approve, Reject and Delegate: only in a test build without a server,
     * whose stand-in Inbox has them. A real build, and a test build signed in to a server, offer "Open".
     */
    fun standInShortcuts(): Boolean =
        BuildConfig.DEBUG && !com.example.erp.core.SignInConfig(BuildConfig.SERVER, BuildConfig.CLIENT_ID, BuildConfig.APP_LINK_HOST, BuildConfig.APP_LINK_PATH).ready

    /** A choice was made, or the full page closed: the ringing stops. The quiet entry stays in the list. */
    fun stopRing(context: Context, slot: Slot) = NotificationManagerCompat.from(context).cancel(ringId(slot))

    /** The test's own "Stop": only the test's ring. */
    fun stopTest(context: Context) = NotificationManagerCompat.from(context).cancel(TEST_RING_ID)

    private fun reminder(context: Context) =
        PendingIntent.getBroadcast(context, 400, Intent(context, AlertReceiver::class.java).setAction(ACTION_REMIND_DUE), FLAGS)

    /** Kept by the phone's alarm service, so it comes when the app is closed; its time is written down for a restart. */
    private fun setReminder(context: Context, at: Long) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putLong(REMIND_AT, at) }
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, reminder(context))
    }

    private fun stopReminding(context: Context) {
        context.getSystemService(AlarmManager::class.java).cancel(reminder(context))
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { remove(REMIND_AT); remove(REMIND_ASKED) }
    }

    /**
     * "Remind me later" (B47): the ringing stops now and comes back, again and again, until nothing waits. b129: when
     * one thing rang ([item], the server's mark), it is reminded of on its own and its reminder opens it; several
     * (no [item]), or more than [com.example.erp.core.Snoozes.MAX] kept already: the list's one reminder, as before.
     */
    @Synchronized
    fun remindLater(context: Context, slot: Slot, asked: Boolean = false, item: String? = null, about: About? = null) {
        // b129: a reminder of one thing stops only that thing's ringing: a newer alert ringing now keeps ringing.
        if (item == null || context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(RINGING, null) == item) stopRing(context, slot)
        if (noReminders(context)) return
        if (slot == Slot.DECIDE && snooze(context, item, about)) return
        if (asked) context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putBoolean(REMIND_ASKED, true) }
        setReminder(context, System.currentTimeMillis() + remindMs())
    }

    /** The reminder's time has come: ring again and set the next one, or end when nothing waits any more. */
    @Synchronized
    fun remindDue(context: Context) {
        if (noReminders(context)) return
        val waiting = state(context)
        val alert = Alerts.remind(waiting, asked = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(REMIND_ASKED, false))
        if (!PhoneLock.hasKey(context) || alert !is AlertAction.Show) return stopReminding(context)
        show(context, alert, page = true) // the person asked for this reminder
        // What the phone knows to be waiting is reminded of again and again. A reminder asked for inside the app for
        // something the phone had no alert for comes once: the phone cannot learn when that thing is decided.
        if (waiting.deciding.isEmpty() && waiting.several == null) stopReminding(context) else setReminder(context, System.currentTimeMillis() + remindMs())
    }

    /** The phone forgets its alarms when it restarts: a reminder that was running is set again, and each thing's own. */
    @Synchronized
    fun afterRestart(context: Context) {
        if (noReminders(context)) return
        val at = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getLong(REMIND_AT, 0L)
        if (at > 0L) setReminder(context, maxOf(at, System.currentTimeMillis() + 60_000L))
        for (one in snoozed(context).values) alarm(context, one.mark, maxOf(one.at, System.currentTimeMillis() + 60_000L))
    }

    /** b129: the things reminded of one by one, by their mark ([com.example.erp.core.Snoozes]). */
    @Synchronized
    fun snoozed(context: Context): Map<String, com.example.erp.core.Snooze> =
        com.example.erp.core.Snoozes.read(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getStringSet(SNOOZES, emptySet()).orEmpty())

    private fun keepSnoozes(context: Context, kept: Map<String, com.example.erp.core.Snooze>) =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putStringSet(SNOOZES, kept.values.map(com.example.erp.core.Snoozes::write).toSet()) }

    /** One alarm per mark: the phone tells them apart by the intent's data. */
    private fun snoozeAlarm(context: Context, mark: String) =
        PendingIntent.getBroadcast(context, 401, Intent(context, AlertReceiver::class.java).setAction(ACTION_SNOOZE_DUE).setData(android.net.Uri.fromParts(SNOOZE_SCHEME, mark, null)), FLAGS)

    private fun alarm(context: Context, mark: String, at: Long) =
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, snoozeAlarm(context, mark))

    /** b129: [mark] rings again after the set hours (minutes in a test build); false when it cannot be kept on its own. */
    @Synchronized
    fun snooze(context: Context, mark: String?, about: About?): Boolean {
        if (!remindOffered() || mark == null) return false
        val at = System.currentTimeMillis() + remindMs()
        val kept = com.example.erp.core.Snoozes.add(snoozed(context), mark, at, about) ?: return false
        keepSnoozes(context, kept)
        alarm(context, mark, at)
        return true
    }

    /** b129: [mark] is decided or no longer waits: its own reminder goes. */
    @Synchronized
    fun unsnooze(context: Context, mark: String) {
        val kept = snoozed(context)
        context.getSystemService(AlarmManager::class.java).cancel(snoozeAlarm(context, mark))
        if (mark in kept) keepSnoozes(context, kept - mark)
    }

    /**
     * b129: Inbox read the whole list now: a reminder of a thing not in it goes (decided elsewhere, its removal lost).
     * Only one already set, at the same time, when the reading began ([before]): one set or moved since may be newer.
     */
    @Synchronized
    fun keepSnoozedOnly(context: Context, before: Map<String, Long>, listed: Set<String>) {
        for ((mark, one) in snoozed(context)) if (mark !in listed && before[mark] == one.at) unsnooze(context, mark)
    }

    /**
     * b129: one thing's reminder came due: it rings for that thing (its tap opens it). As [remindDue]: a thing the phone
     * knows to be waiting (an alert came for it, no removal since) is reminded of again and again; one asked for inside
     * the app that the phone has no alert for rings once and ends, since the phone cannot learn when it is decided.
     */
    @Synchronized
    fun snoozeDue(context: Context, mark: String?) {
        if (noReminders(context) || mark == null) return
        val one = snoozed(context)[mark] ?: return
        if (!PhoneLock.hasKey(context)) return unsnooze(context, mark)
        show(context, com.example.erp.core.Snoozes.due(one), page = true) // the person asked for this reminder
        if (mark !in state(context).deciding) return unsnooze(context, mark)
        val next = System.currentTimeMillis() + remindMs()
        keepSnoozes(context, snoozed(context) + (mark to one.copy(at = next)))
        alarm(context, mark, next)
    }

    /** Sign-out and a lost key: every alert goes, and what was remembered about them. */
    @Synchronized // with receive(), so a signal being handled cannot write back what is cleared here
    fun clear(context: Context) {
        RingActivity.close(null)
        context.getSystemService(AlarmManager::class.java).cancel(reminder(context))
        for (mark in snoozed(context).keys) context.getSystemService(AlarmManager::class.java).cancel(snoozeAlarm(context, mark))
        NotificationManagerCompat.from(context).cancelAll()
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { clear() }
        changedAt.clear()
    }

    /**
     * Makes a signal arrive after [seconds], also when the app is closed in between: the phone's alarm service
     * keeps it, not the app. Not exact (that would need a special permission): the phone may deliver it up to
     * about a minute late. Used for the tests on the Alerts screen.
     */
    fun schedule(context: Context, data: Map<String, String>, seconds: Int) {
        val show = Intent(context, AlertReceiver::class.java).setAction(ACTION_SHOW)
        for ((name, value) in data) show.putExtra(FIELD + name, value)
        val pending = PendingIntent.getBroadcast(context, data.hashCode(), show, FLAGS)
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + seconds * 1000L, pending)
    }

    /** The signal a scheduled alarm carries. */
    fun scheduled(intent: Intent): Map<String, String> =
        intent.extras?.let { extras -> extras.keySet().filter { it.startsWith(FIELD) }.associate { it.removePrefix(FIELD) to extras.getString(it).orEmpty() } }.orEmpty()

    /** b126 (A3): the kind "Approvals: ringing" at high importance; a phone without it yet: true (it is made at start). */
    fun approvalsLoud(context: Context): Boolean =
        (NotificationManagerCompat.from(context).getNotificationChannel(AlertKind.APPROVALS.id)?.importance ?: NotificationManager.IMPORTANCE_HIGH) >= NotificationManager.IMPORTANCE_HIGH

    /**
     * b126: how often the person refused the phone's question about alerts, kept per install: outside the store
     * [clear] empties at sign-out, since the phone itself keeps the refusal too.
     */
    fun refused(context: Context): Int = install(context).getInt(REFUSED, 0)

    /**
     * The answer to the phone's question ([results] as `onRequestPermissionsResult` gives them), with
     * `shouldShowRequestPermissionRationale` read [before] the question and [after] the answer. Empty: cancelled, not
     * counted. Refused: counted once. True before and false after: a final no (the phone will not ask again), so the
     * settings are offered at once. False both times (dismissed, or refused before the question): counted, never final.
     */
    fun answered(context: Context, results: IntArray, before: Boolean, after: Boolean) {
        if (results.isEmpty() || results[0] == PackageManager.PERMISSION_GRANTED) return
        val prefs = install(context)
        val count = prefs.getInt(REFUSED, 0) + 1
        prefs.edit(commit = true) { putInt(REFUSED, if (before && !after) maxOf(count, AlertAsk.ASKS) else count) }
    }

    /** b126 (review): whether the own page was shown on this install (a person without Inbox sees it once per install). */
    fun askSeen(context: Context): Boolean = install(context).getBoolean(ASK_SEEN, false)

    fun noteAskSeen(context: Context) = install(context).edit(commit = true) { putBoolean(ASK_SEEN, true) }

    private fun install(context: Context) = context.getSharedPreferences(INSTALL_PREFS, Context.MODE_PRIVATE)

    /** Why alerts cannot show right now, and what fixes it; null when they can. */
    fun blocked(context: Context): Pair<String, Fix>? {
        val manager = NotificationManagerCompat.from(context)
        return when {
            !allowed(context) -> "the phone has not been allowed to show this app's alerts." to Fix.ALLOW
            !manager.areNotificationsEnabled() -> "alerts for this app are switched off in the phone's settings." to Fix.APP_SETTING
            manager.getNotificationChannel(AlertKind.APPROVALS.id)?.importance == NotificationManager.IMPORTANCE_NONE ->
                "the kind \"Approvals: ringing\" is switched off in the phone's settings." to Fix.KIND_SETTING
            else -> null
        }
    }

    /** Android 14 and newer: whether the person allowed this app's full page over the locked screen. Earlier: always. */
    fun fullPageAllowed(context: Context): Boolean =
        Build.VERSION.SDK_INT < 34 || context.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()

    /**
     * Tells Google's messaging which app this is, from the values set privately for the build. There is no
     * settings file in the project. False when the build has no values: it then receives nothing.
     */
    fun connect(context: Context): Boolean {
        val values = listOf(BuildConfig.ALERTS_APP, BuildConfig.ALERTS_KEY, BuildConfig.ALERTS_PROJECT, BuildConfig.ALERTS_SENDER)
        if (values.any { it.isEmpty() }) return false
        if (FirebaseApp.getApps(context).isEmpty()) {
            FirebaseApp.initializeApp(
                context,
                FirebaseOptions.Builder().setApplicationId(BuildConfig.ALERTS_APP).setApiKey(BuildConfig.ALERTS_KEY)
                    .setProjectId(BuildConfig.ALERTS_PROJECT).setGcmSenderId(BuildConfig.ALERTS_SENDER).build(),
            )
        }
        return true
    }

    /** Asks Google for this phone's delivery address; the account tells the server once someone is signed in. */
    fun address(done: (String?) -> Unit) {
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task -> done(if (task.isSuccessful) task.result else null) }
    }

    /** The same, waiting at most [seconds]; null when Google gives none in time. Blocks: off the main thread only. */
    fun addressNow(seconds: Long = 5): String? =
        runCatching { com.google.android.gms.tasks.Tasks.await(FirebaseMessaging.getInstance().token, seconds, java.util.concurrent.TimeUnit.SECONDS) }.getOrNull()
}

/** Starts with the app's process, also when Google wakes the closed app for a signal. */
class ErpApp : Application() {
    override fun onCreate() {
        super.onCreate()
        // First: a crash anywhere after this is written down for the next start (P150, `Crashes`).
        Crashes.install(this)
        // ponytail: until 31 Jan 2027 only: a photo the camera-app path of the #212 build may have left behind
        // (the app ended while the camera app was open). The in-app camera writes no file (cleanup list).
        java.io.File(cacheDir, "photos").deleteRecursively()
        // b83 (DF14): opened files left by an earlier run go at every start, also one by a push alone (no screen).
        DriveOpen.sweep(this)
        AlertCenter.prepare(this)
        AlertCenter.connect(this)
    }
}

/**
 * Receives signals from Google. Only the signal's own short fields are read. The server must send data-only signals:
 * one that carries a ready-made notification text is shown by Google's library itself while the app is in the
 * background, without coming here.
 */
class AlertService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        // A test is the phone's own: one that comes from outside is dropped.
        if (message.data["kind"] == "test") return
        // S7 (BG-S9): a wake-up shows nothing and is not an alert; `send_wake` only runs the sending (this app has no
        // receiver module, so `receiver_wake` is dropped).
        if (message.data["kind"] in AlertCenter.WAKE_KINDS) {
            if (message.data["kind"] == com.example.erp.core.Alerts.SEND_WAKE) {
                AlertCenter.sendWake?.invoke()
                // BG-1: also with the app closed or locked: the job sends the send copies with the send-only token once a
                // network is there. Without Google's services this never comes; the job still runs at a network's return.
                SendJob.plan(this)
            }
            return
        }
        // A4: a repeat of a push already handled (a server retry) is dropped. The plain entry is shown at once, from the
        // push alone: nothing is fetched before it (the regrant below runs after it, and only while the app is open).
        AlertCenter.receive(this, message.data, once = true)
        // Contract round 6: `bootstrap` `granted` is read again on a decision's or work's alert (only while the app is
        // open; Account), off this thread; never for chat, mail, `read` or `remove`.
        if (message.data["kind"] in AlertCenter.REGRANT_KINDS) Account.of(this).regrantSoon()
    }

    /**
     * A2: Google threw away pushes kept for this phone (too many while it was offline, or too old). Firebase's answer:
     * read the server again. The background check runs once a network is there; an open app reads Inbox's number again.
     */
    override fun onDeletedMessages() {
        WaitCheck.now(this)
        if (Session.isOpen) AlertCenter.inAppGone?.invoke()
    }

    /** Google replaced this phone's address: the server is told, for the person signed in (never logged). */
    override fun onNewToken(token: String) = Account.of(this).alertsAt(token)
}

/**
 * A scheduled test signal arriving, the "Stop" and "Remind in 2 hours" buttons of a ringing alert, the reminder
 * coming due, and the phone having restarted. Not open to other apps: only this app and the phone itself reach it.
 */
class AlertReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val slot = Slot.entries.find { it.name == intent.getStringExtra(AlertCenter.SLOT) }
        when (intent.action) {
            AlertCenter.ACTION_SHOW -> AlertCenter.receive(context, AlertCenter.scheduled(intent))
            AlertCenter.ACTION_STOP -> if (intent.getBooleanExtra(AlertCenter.TEST, false)) AlertCenter.stopTest(context) else slot?.let { AlertCenter.stopRing(context, it) }
            AlertCenter.ACTION_REMIND -> slot?.let { AlertCenter.remindLater(context, it, asked = true, intent.getStringExtra(AlertCenter.ITEM), About.of(intent.getStringExtra(AlertCenter.ABOUT))) }
            AlertCenter.ACTION_REMIND_DUE -> AlertCenter.remindDue(context)
            AlertCenter.ACTION_SNOOZE_DUE -> AlertCenter.snoozeDue(context, intent.data?.schemeSpecificPart)
            Intent.ACTION_BOOT_COMPLETED -> AlertCenter.afterRestart(context)
        }
    }
}

/**
 * S7 (BG-S9): one send after a `send_wake`, [delay] later (the 0 to 60 s spread). A send already waiting is kept, so
 * wakes in a row never put it off. On one thread only (the main one).
 */
internal class WakeSend(
    private val post: (Runnable, Long) -> Unit, private val unpost: (Runnable) -> Unit, private val delay: () -> Long, private val send: () -> Unit,
) {
    private var waiting = false
    private val run = Runnable { waiting = false; send() }

    fun ask() {
        if (waiting) return
        waiting = true
        post(run, delay())
    }

    fun cancel() {
        unpost(run)
        waiting = false
    }
}
