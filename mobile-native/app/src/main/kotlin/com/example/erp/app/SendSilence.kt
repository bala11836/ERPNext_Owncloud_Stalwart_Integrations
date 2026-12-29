package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.ClockMark
import com.example.erp.core.Outbox

/**
 * P410's follow-up (the owner, 28 Dec 2026; the MD, 29 Dec 2026): a key store that never answers for the second safe
 * ([SendSafe]) would block background sending and site times for ever. Counted here, outside every sealed value:
 *
 * | | |
 * |:--|:--|
 * | One start | the first look of the open, unlocked app in one run of its process; later looks and tries of the same run add nothing |
 * | Back to nothing | any answer of the key store ("the key is lost" is one too), and any wipe of that safe |
 * | [due] | no answer at [STARTS] such starts in a row, the first at least a day ago |
 * | A day ago | by the time since boot, or by the server's time ([OutboxStore.trustedNowMs]); never by the phone's own clock and date alone |
 * | Once | after an emptying for this reason ([EMPTYING], then [EMPTIED]) none follows until the key store has answered: a dead chip never empties again and again |
 *
 * No content and no person in it, so no wipe needs to take it.
 */
internal object SendSilence {
    private const val FILE = "send-silence"
    private const val COUNT = "starts"
    private const val SINCE_BOOT = "since-boot"
    private const val BOOT = "boot"
    private const val SERVER = "server-ms"
    private const val STEP = "step"
    private const val EMPTYING = 1
    private const val EMPTIED = 2
    const val STARTS = 3

    /** This run of the process was counted, or had an answer: it is no further silent start. A test sets it back for a new start. */
    @Volatile
    internal var seen = false

    /** The last [answered] did not reach the phone's storage (full): the next answer writes it again. */
    private var unwritten = false

    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /** The key store answered: nothing is counted any more, and a later silence may empty again. */
    @SuppressLint("UseKtx") // the suggested form hides whether it was written
    @Synchronized
    fun answered(context: Context) {
        seen = true
        val prefs = prefs(context)
        if (unwritten || prefs.all.isNotEmpty()) unwritten = !prefs.edit().clear().commit()
    }

    /** That safe was emptied, whatever for. */
    @Synchronized
    fun wiped(context: Context) {
        val prefs = prefs(context)
        if (prefs.all.isEmpty()) return
        val step = prefs.getInt(STEP, 0)
        prefs.edit(commit = true) {
            clear()
            if (step != 0) putInt(STEP, EMPTIED)
        }
    }

    /**
     * The open app met no answer: [clock] the phone's clocks, [serverMs] the server's time now where it is known. True: that
     * safe is to be emptied now ([begin] first).
     */
    @Synchronized
    fun due(context: Context, clock: ClockMark, serverMs: Long?): Boolean {
        val prefs = prefs(context)
        when (prefs.getInt(STEP, 0)) {
            EMPTIED -> return false
            EMPTYING -> return true // stopped half way: finished now
        }
        val count = prefs.getInt(COUNT, 0)
        val next = if (seen) count else count + 1
        val edit = prefs.edit()
        if (!seen && next == 1) edit.putLong(SINCE_BOOT, clock.sinceBootMs).putInt(BOOT, clock.boot)
        // Known only later, or first given too far ahead: the day runs from now.
        if (next > 0 && serverMs != null && serverMs < prefs.getLong(SERVER, Long.MAX_VALUE)) edit.putLong(SERVER, serverMs)
        // First of all: Android keeps a count it could not write in its memory, so a later run of this start must not add another.
        seen = true
        if (!edit.putInt(COUNT, next).commit()) return false
        if (next < STARTS) return false
        val sameBoot = clock.boot >= 0 && prefs.getInt(BOOT, -1) == clock.boot && clock.sinceBootMs - prefs.getLong(SINCE_BOOT, clock.sinceBootMs) >= Outbox.ONE_DAY_MS
        return sameBoot || (serverMs != null && serverMs - prefs.getLong(SERVER, serverMs) >= Outbox.ONE_DAY_MS)
    }

    /**
     * Noted before the emptying, so a stop in the middle finishes it and none follows it. False, and nothing may be emptied:
     * not written, or the key store answered since [due] (nothing is counted any more).
     */
    @SuppressLint("UseKtx") // the suggested form hides whether the write succeeded
    @Synchronized
    fun begin(context: Context): Boolean {
        val prefs = prefs(context)
        if (prefs.getInt(STEP, 0) != EMPTYING && prefs.getInt(COUNT, 0) < STARTS) return false
        return prefs.edit().putInt(STEP, EMPTYING).commit()
    }
}
