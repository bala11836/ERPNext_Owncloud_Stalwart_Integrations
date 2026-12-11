package com.example.erp.app

import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Attendance
import com.example.erp.core.JobAnswer
import com.example.erp.core.Outcome
import com.example.erp.core.Pending
import com.example.erp.core.SendToken
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** The chip of the second safe, played (the test phone has no key store): it locks by a fixed pattern while its key lives. */
internal class PlayedChip(private val makes: Boolean = true, private val says: SendSafe.Made = SendSafe.Made(true, 256, false)) : SendSafe.Chip {
    var made = false
    var forgot = 0
    var strongBoxAsked: Boolean? = null

    override fun make(strongBox: Boolean): SendSafe.Made? {
        strongBoxAsked = strongBox
        made = makes
        return says.takeIf { makes }
    }

    override fun wrap(plain: ByteArray): ByteArray? = if (made) plain.map { (it.toInt() xor 0x5a).toByte() }.toByteArray() else null
    override fun unwrap(locked: ByteArray): ByteArray? = if (made) locked.map { (it.toInt() xor 0x5a).toByte() }.toByteArray() else null
    override fun forget() {
        made = false
        forgot++
    }
}

/** The second safe (BG-1 plan rows K1-K10, S1): made by the open app, sealed, emptied with every wipe. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SendSafeTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private lateinit var chip: PlayedChip
    private val me = "a@example.com"

    private fun item(id: String = "req-0000000000000001") =
        Pending(id, Attendance.CHECK_IN, mapOf("payload" to "{\"offline\":true}"), "Check in at Site A", "own|SITE-A|2026-12-06", "in", me, 1_800_000_000_000L)

    @Before
    fun setUp() {
        chip = PlayedChip()
        SendSafe.chip = chip
    }

    @After
    fun tearDown() {
        SendSafe.wipe(app)
    }

    private fun filled() {
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keep(app, item()))
        assertTrue(SendBox.keepToken(app, SendToken("A".repeat(43), me, 1L)))
        assertTrue(SendBox.keepOffset(app, 5))
    }

    private fun empty() {
        assertTrue("the file is empty", app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        assertFalse("the key is gone", chip.made)
        assertFalse("the copies are gone", java.io.File(app.noBackupFilesDir, "send-items").exists())
    }

    @Test
    fun k1_madeOnceAndSealed() {
        assertTrue(SendSafe.ready(app))
        assertTrue(SendSafe.ready(app))
        assertEquals("one key", 0, chip.forgot)
        assertTrue(SendBox.keep(app, item()))
        val raw = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).getString(SendSafe.ITEMS, null)!!
        assertFalse("sealed: nothing readable in the file", raw.contains("SITE-A") || raw.contains(me))
        assertEquals(listOf("req-0000000000000001"), SendBox.items(app)!!.items.map { it.id })
        assertEquals("never the words a screen shows", "", SendBox.items(app)!!.items.single().what)
        assertTrue("kept once", SendBox.keep(app, item()))
        assertEquals(1, SendBox.items(app)!!.items.size)
    }

    @Test
    fun k2_strongBoxIsAskedForWhereThePhoneHasIt() {
        assertTrue(SendSafe.ready(app))
        assertEquals("the test phone says it has none", false, chip.strongBoxAsked)
    }

    @Test
    fun k3_aKeyThePhoneCannotMakeAsAskedMeansNoBackgroundSending() {
        SendSafe.chip = PlayedChip(makes = false)
        assertFalse(SendSafe.ready(app))
        assertFalse("nothing is kept without the key", SendBox.keep(app, item()))
        assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
    }

    /** K3 (Opus review of dec9cbf7): a key the chip made in software, with a fingerprint or not AES-256 is deleted. */
    @Test
    fun k3b_aKeyNotMadeAsAskedIsDeletedAndNothingIsKept() {
        for (says in listOf(SendSafe.Made(false, 256, false), SendSafe.Made(true, 128, false), SendSafe.Made(true, 256, true))) {
            val weak = PlayedChip(says = says)
            SendSafe.chip = weak
            assertFalse(says.toString(), SendSafe.ready(app))
            assertEquals("$says: deleted", 1, weak.forgot)
            assertFalse("$says: no send copy without the key", SendBox.keep(app, item()))
            assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        }
        assertTrue(SendSafe.asAsked(true, 256, false))
    }

    /**
     * J0 (MD, 11 Dec 2026: every kept record goes in the background): each waiting item is copied whole, photos
     * included, in its own sealed file; it goes the moment it is removed, and every wipe takes all of them.
     */
    @Test
    fun j0_everyWaitingItemIsCopiedWholeAndGoesWhenSettledOrWiped() {
        assertTrue(SendSafe.ready(app))
        val photo = "data:image/jpeg;base64,AAAA"
        val capture = item("req-c").copy(method = Attendance.SAVE_CAPTURE, args = mapOf("photo" to photo, "employee" to "EMP-1"), online = true)
        val sync = item("req-s").copy(method = com.example.erp.core.TeamOffline.SYNC, args = mapOf("device_id" to "d", "captures" to "[{\"photo\":\"$photo\"}]"))
        val other = item("req-t").copy(method = com.example.erp.core.Tasks.ADD, args = mapOf("title" to "Fix", "responsible" to "b@example.com"))
        val online = item("req-o").copy(online = true)
        for (each in listOf(capture, sync, other, online)) assertTrue(each.method, SendBox.keep(app, each))
        assertEquals(listOf("req-c", "req-s", "req-t", "req-o"), SendBox.items(app)!!.items.map { it.id })
        assertEquals("exactly what it sends", capture.args, SendBox.items(app)!!.items.first().args)
        val folder = java.io.File(app.noBackupFilesDir, "send-items")
        assertEquals("one sealed file each", 4, folder.list()!!.size)
        assertFalse("sealed: no photo or person readable", folder.listFiles()!!.any { String(it.readBytes(), Charsets.ISO_8859_1).let { t -> "EMP-1" in t || "AAAA" in t || me in t } })
        assertTrue(SendBox.remove(app, "req-c"))
        assertEquals("settled: gone with its photo", 3, folder.list()!!.size)
        assertFalse(SendBox.items(app)!!.items.any { it.id == "req-c" })
        // A file left without its list entry (a stop in between) goes at the next tidy.
        assertTrue(SendSafe.putItem(app, "req-stray", "{}"))
        SendBox.tidy(app)
        assertEquals(3, folder.list()!!.size)
        SendSafe.wipe(app)
        assertFalse("every wipe takes them all", folder.exists())
    }

    @Test
    fun k4_signOutEmptiesIt() {
        filled()
        Account(app, SignInConfig("", "", "", ""), "0.1.0", PhoneLock(app), Tracer()).signOut()
        empty()
    }

    @Test
    fun k6_theMissesThatEraseTheKeyEmptyIt() {
        filled()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        val lock = PhoneLock(app)
        while (!lock.countMiss()) Unit
        empty()
    }

    @Test
    fun k6b_forgettingTheLockEmptiesIt() {
        filled()
        PhoneLock(app).forget()
        empty()
    }

    @Test
    fun k9_theServerEndingTheSignInTakesOnlyTheToken() {
        filled()
        SendBox.forgetToken(app)
        assertNull(SendBox.token(app))
        assertEquals("the send copies stay for the open app", 1, SendBox.items(app)!!.items.size)
        assertEquals(5L, SendBox.offset(app))
    }

    @Test
    fun s1_onlyTheFourValues() {
        filled()
        assertTrue(SendBox.answer(app, JobAnswer("req-0000000000000001", JobAnswer.Kind.ANSWERED, Outcome.SAVED, null, "Saved.")))
        val names = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.keys
        assertEquals(setOf("wrapped", SendSafe.ITEMS, SendSafe.CLOCK, SendSafe.TOKEN, SendSafe.ANSWERS), names)
        assertTrue("answered: the item goes", SendBox.items(app)!!.items.isEmpty())
        assertEquals(listOf("req-0000000000000001"), SendBox.answers(app)!!.map { it.id })
        val refused = runCatching { SendSafe.put(app, "erp-tokens", "x") }
        assertTrue("never the sign-in's tokens", refused.isFailure)
    }
}
