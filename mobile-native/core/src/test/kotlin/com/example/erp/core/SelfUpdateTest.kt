package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rules of the path table in SelfUpdate.kt (U rows); the rest of the rows are in the app's AppUpdateTest. */
class SelfUpdateTest {
    private val server = "https" + "://erp.example.com"
    private val sum = "a".repeat(64)
    private val key = "c".repeat(64)
    private val ours = ApkFacts("com.example.erp.next", 10001, setOf(key))
    private val newer = ours.copy(versionCode = 10002)
    private val release = UpdateOffer("1.0.2", sum)

    private fun offer(app: String = "1.0.1", latest: String? = "1.0.2", sha: String? = sum, minimum: String? = "0.0.0", at: String = server) =
        SelfUpdate.offer(app, latest, sha, minimum, at)

    @Test
    fun u1_aNewerReleaseIsOfferedAndRequiredBelowTheMinimum() {
        assertEquals(release, offer())
        assertEquals("spaces and capitals are the same sum", release, offer(latest = " 1.0.2 ", sha = " ${sum.uppercase()} "))
        assertEquals(release.copy(required = true), offer(minimum = "1.0.2"))
        assertEquals("a mistyped minimum locks nobody out", release, offer(minimum = "soon"))
        // Test builds of one release are told apart by their number.
        assertEquals("1.0.0-test.100513263", offer(app = "1.0.0-test.100512930", latest = "1.0.0-test.100513263")?.version)
    }

    @Test
    fun u2_nothingNewerIsNotOffered() {
        for (latest in listOf("1.0.1", "1.0.0", null, "", "latest", "1.0", "1.0.2+" + "a".repeat(40))) assertNull("$latest", offer(latest = latest))
        assertNull(offer(app = "1.0.0-test.100513263", latest = "1.0.0-test.100512930"))
    }

    @Test
    fun u3_withoutTheOwnersSha256NothingIsOffered() {
        for (sha in listOf(null, "", "a".repeat(63), "a".repeat(65), "g".repeat(64))) assertNull("$sha", offer(sha = sha))
    }

    @Test
    fun u4_aServerThatIsNotEncryptedOffersNothing() {
        assertNull(offer(at = "http" + "://erp.example.com"))
        assertNull(offer(at = ""))
    }

    @Test
    fun u8_theSpaceCountsAndroidsOwnCopy() {
        assertEquals(162_000_000L * 2 + FaceAddon.HEADROOM, SelfUpdate.spaceNeeded(162_000_000, 162_000_000))
        assertEquals("what is here already is not counted twice", 62_000_000L + 162_000_000 + FaceAddon.HEADROOM, SelfUpdate.spaceNeeded(62_000_000, 162_000_000))
    }

    @Test
    fun u12_aRefusalOfTheFile() {
        for (status in listOf(301, 302, 307)) assertEquals(UpdateStep.REDIRECTED, SelfUpdate.refused(status))
        assertEquals(UpdateStep.GONE, SelfUpdate.refused(404))
        assertEquals(UpdateStep.TOO_MANY, SelfUpdate.refused(429))
        for (status in listOf(400, 401, 403, 500, 502, 503)) assertEquals(UpdateStep.SERVER, SelfUpdate.refused(status))
    }

    @Test
    fun u13_onlyTheRangeAskedForToTheEndOfTheFileCounts() {
        assertEquals(10L, SelfUpdate.total(200, null, 10, 4))
        assertNull("no size said", SelfUpdate.total(200, null, -1, 0))
        assertEquals(10L, SelfUpdate.total(206, "bytes 4-9/10", 6, 4))
        for (range in listOf("bytes 5-9/10", "bytes 4-8/10", "bytes 4-9/11", "bytes 4-9/*", "4-9/10", null, "bytes 4-9/1" + "0".repeat(20))) {
            assertNull("$range", SelfUpdate.total(206, range, 6, 4))
        }
    }

    @Test
    fun u15_anotherSha256IsRefusedWhateverElseIsRight() {
        assertNull(SelfUpdate.problem(newer, ours, sum, release))
        assertEquals(UpdateStep.NOT_THE_RELEASE, SelfUpdate.problem(newer, ours, "b".repeat(64), release))
        assertEquals("checked first", UpdateStep.NOT_THE_RELEASE, SelfUpdate.problem(null, ours, "b".repeat(64), release))
    }

    @Test
    fun u16_aFileAndroidCannotReadIsRefused() = assertEquals(UpdateStep.UNREADABLE, SelfUpdate.problem(null, ours, sum, release))

    @Test
    fun u17_anotherPackageIsRefused() =
        assertEquals(UpdateStep.OTHER_APP, SelfUpdate.problem(newer.copy(packageName = "com.example.other"), ours, sum, release))

    @Test
    fun u18_everySignerMustBeTheInstalledAppsOwn() {
        val d = "d".repeat(64)
        fun check(file: Set<String>, app: Set<String>) = SelfUpdate.problem(newer.copy(signers = file), ours.copy(signers = app), sum, release)
        assertEquals("another", UpdateStep.OTHER_KEY, check(setOf(d), setOf(key)))
        assertEquals("one more", UpdateStep.OTHER_KEY, check(setOf(key, d), setOf(key)))
        assertEquals("one fewer", UpdateStep.OTHER_KEY, check(setOf(key), setOf(key, d)))
        assertEquals("none read", UpdateStep.OTHER_KEY, check(emptySet(), emptySet()))
        assertNull(check(setOf(d, key), setOf(key, d)))
    }

    @Test
    fun u19_aVersionCodeNotHigherIsRefused() {
        assertEquals(UpdateStep.NOT_NEWER, SelfUpdate.problem(ours, ours, sum, release))
        assertEquals(UpdateStep.NOT_NEWER, SelfUpdate.problem(ours.copy(versionCode = 10000), ours, sum, release))
    }

    @Test
    fun aFileThatFailedACheckNeverStays() {
        for (step in listOf(UpdateStep.NOT_THE_RELEASE, UpdateStep.UNREADABLE, UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER, UpdateStep.DAMAGED)) assertFalse("$step", step.keeps)
        for (step in listOf(UpdateStep.LOST, UpdateStep.CANCELLED, UpdateStep.BLOCKED, UpdateStep.NO_ROOM, UpdateStep.ALLOW, UpdateStep.UNSENT)) assertTrue("$step", step.keeps)
    }
}
