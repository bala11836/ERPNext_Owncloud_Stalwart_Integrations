package com.example.erp.app

import android.os.SystemClock
import com.example.erp.core.SignedDecision
import java.time.ZoneId

/**
 * S10 (core `SignedDecision`): the one unlocked signature of the decision the person just confirmed (SD4), and the
 * header made for each request ID (SD5), so a Try again, a renewal's second try and the outbox's resend carry the same
 * signature and nothing is signed again. In memory only; the outbox keeps a decision's header in the safe (SD6).
 */
internal class Decisions(
    private val since: () -> Long = SystemClock::elapsedRealtime,
    private val wall: () -> Long = System::currentTimeMillis,
    private val zone: () -> ZoneId = ZoneId::systemDefault,
) {
    private var armed: AppKey.Armed? = null
    private var armedAt = 0L

    /** By request ID: the method and body digest it was signed for, and its header. */
    private val made = LinkedHashMap<String, Pair<String, String>>()

    /** SD4: the decision question's answer; the next decision call (within [ARMED_MS]) signs with it, once. */
    @Synchronized
    fun arm(signature: AppKey.Armed) {
        armed = signature
        armedAt = since()
    }

    /**
     * SD5: the header for [requestId]'s decision with this exact [body]: the one already made (kept in the outbox, or
     * made in this run), else one signed now with the armed signature, used once; null when there is none (sent
     * without, the server refuses `signature_needed`).
     */
    @Synchronized
    fun header(method: String, requestId: String, body: String, user: String?, clockOffsetS: Long?, kept: String?): String? {
        if (kept != null) return kept
        val mark = method + "\n" + SignedDecision.digest(body)
        made[requestId]?.let { (was, header) -> if (was == mark) return header }
        val key = armed?.takeIf { since() - armedAt in 0..ARMED_MS }
        armed = null
        if (key == null || user == null) return null
        val document = SignedDecision.document(user, method, requestId, body, SignedDecision.signedAt(wall(), zone()), clockOffsetS)
        val header = SignedDecision.header(document, key.sign(document) ?: return null)
        made[requestId] = mark to header
        while (made.size > MOST) made.remove(made.keys.first())
        return header
    }

    /** The header made in this run for [requestId], or null. */
    @Synchronized
    fun made(requestId: String): String? = made[requestId]?.second

    /** At the lock, the sign-out and another person: nothing of it stays in memory. */
    @Synchronized
    fun forget() {
        armed = null
        made.clear()
    }

    companion object {
        /** From the fingerprint to the call: the screen sends at once; an armed signature older than this signs nothing. */
        const val ARMED_MS = 60_000L
        private const val MOST = 50
    }
}

/** The app's one record (the screens' question arms it, the connection signs with it). */
internal val DECISIONS = Decisions()
