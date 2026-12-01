package com.example.erp.core

import com.example.erp.core.Screen.ALERTS
import com.example.erp.core.Screen.CHAT
import com.example.erp.core.Screen.COCKPIT
import com.example.erp.core.Screen.DISPLAY
import com.example.erp.core.Screen.FACES
import com.example.erp.core.Screen.INBOX
import com.example.erp.core.Screen.MAIL
import com.example.erp.core.Screen.MORE
import com.example.erp.core.Screen.MY_ATTENDANCE
import com.example.erp.core.Screen.MY_HR
import com.example.erp.core.Screen.MY_TEAM
import com.example.erp.core.Screen.PHONE
import com.example.erp.core.Screen.TASKS
import com.example.erp.core.Screen.TRACE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of the path table in Access.kt. */
class AccessTest {
    private val all = AppSettings.MODULE_NAMES.toSet()
    private val base = setOf(COCKPIT, TASKS, INBOX, CHAT, MORE, ALERTS, DISPLAY, PHONE)

    private fun answer(vararg extra: Pair<String, Any?>): Map<String, Any?> = mapOf("user" to "a@example.com", *extra)
    private fun site(vararg flags: String) = mapOf("name" to "S1", "label" to "Site A") + flags.associateWith { true }
    private fun seen(answer: Map<String, Any?>, faceFiles: Boolean = false, modules: Set<String> = all) =
        Access.screens(Access.facts(answer), faceFiles, modules)

    @Test
    fun r1_staffSeeTheirAttendanceAndHr() =
        assertEquals(base + MY_ATTENDANCE + MY_HR, seen(answer("employee" to "E1", "check_in_sites" to listOf(site()))))

    @Test
    fun r2_aSupervisorMarksTheTeamAndRegistersFacesOnlyWithTheFaceFiles() {
        val a = answer("employee" to "E1", "sites" to listOf(site("supervisor")))
        assertEquals(base + MY_HR + MY_TEAM, seen(a))
        assertEquals(base + MY_HR + MY_TEAM + FACES, seen(a, faceFiles = true))
    }

    @Test
    fun r3_anEngineerToo() =
        assertEquals(base + MY_HR + MY_TEAM + FACES, seen(answer("employee" to "E1", "sites" to listOf(site("verifier"))), faceFiles = true))

    @Test
    fun r4_aProjectManagerNeitherMarksNorRegistersFaces() {
        // #218 c27242c1 (G1): a PM marks nobody and registers no face; they approve in Inbox.
        val a = answer("employee" to "E1", "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR, seen(a))
        assertEquals("even if face files were on the phone", base + MY_HR, seen(a, faceFiles = true))
    }

    @Test
    fun r5_hrRegistersFacesAtTheOfficeWithTheFiles() {
        val a = answer("employee" to "E1", "roles" to listOf("Employee", "HR User"))
        assertEquals(base + MY_HR, seen(a))
        assertEquals(base + MY_HR + FACES, seen(a, faceFiles = true))
        assertEquals(base + MY_HR + FACES, seen(answer("employee" to "E1", "roles" to listOf("HR Manager")), faceFiles = true))
    }

    @Test
    fun r6_anAdminSeesTheTeamFacesAndTheDataTrace() =
        assertEquals(base + MY_HR + MY_TEAM + FACES + TRACE, seen(answer("employee" to "E1", "manager" to true), faceFiles = true))

    @Test
    fun r7_managementWithoutASiteRoleSeesTheFivePlacesOnly() =
        assertEquals(base, seen(answer("roles" to listOf("Management", "Employee"))))

    @Test
    fun r8_noEmployeeRecordMeansNoAttendanceAndNoHr() =
        assertEquals(base, seen(answer("check_in_sites" to listOf(site()))))

    @Test
    fun r9_mailOnlyWithAMailbox() {
        assertEquals(base + MAIL, seen(answer("has_mailbox" to true)))
        assertEquals("only a real true counts", base, seen(answer("has_mailbox" to "yes")))
    }

    @Test
    fun r10_aSupervisorWithoutTheFaceFilesMarksByHandAndHasNoFacesScreen() {
        val got = seen(answer("employee" to "E1", "sites" to listOf(site("supervisor"))), faceFiles = false)
        assertEquals(true, MY_TEAM in got)
        assertEquals(false, FACES in got)
    }

    @Test
    fun r12_aProjectManagerAnywhereHasNoFaceWorkAnywhere() {
        // Ravi supervises site A and is the project manager of site B (MD, Q1, 1 Dec): no face work and no marking at A
        // either. The server now sends `supervisor` false for him everywhere; an older answer that still says true at A
        // changes nothing.
        val ravi = answer("employee" to "E1", "sites" to listOf(site("supervisor"), mapOf("name" to "S2", "label" to "Site B", "approver" to true)))
        assertEquals(base + MY_HR, seen(ravi, faceFiles = true))
        val asSent = answer("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "supervisor" to false, "verifier" to false), mapOf("name" to "S2", "approver" to true)))
        assertEquals(base + MY_HR, seen(asSent, faceFiles = true))
        assertEquals(false, Access.faceWork(Access.facts(ravi)!!))
        // An engineer elsewhere, the same.
        val engineer = answer("employee" to "E1", "sites" to listOf(site("verifier"), mapOf("name" to "S2", "label" to "Site B", "approver" to true)))
        assertEquals(false, Access.faceWork(Access.facts(engineer)!!))
    }

    @Test
    fun r13_hrOrTheAdminWhoIsAlsoAProjectManager_hasNoFaceWorkEither() {
        // #218 c27242c1 (G1): "whatever other roles they hold, HR and admin included".
        val hr = answer("employee" to "E1", "roles" to listOf("HR Manager"), "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR, seen(hr, faceFiles = true))
        // The admin keeps My team (HR and the admin move workers), but marks nobody there (TeamFacts.marks).
        val admin = answer("employee" to "E1", "manager" to true, "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR + MY_TEAM + TRACE, seen(admin, faceFiles = true))
        // Since P158 the admin's sites say what the admin really is: an admin who is nobody's PM keeps face work.
        assertEquals(true, FACES in seen(answer("employee" to "E1", "manager" to true, "sites" to listOf(mapOf("name" to "S1", "managed" to true))), faceFiles = true))
    }

    @Test
    fun r5_hrAsTheServerSendsIt_theYesNoFieldHr() {
        // `bootstrap` at c27242c1 (API.md "bootstrap"): `hr` true, no `roles`, no employee record, no sites.
        val server = mapOf("user" to "hr@example.com", "full_name" to "HR A", "employee" to null, "manager" to false, "hr" to true,
            "sites" to emptyList<Any>(), "check_in_sites" to emptyList<Any>(), "contract" to "296332beea50")
        val facts = Access.facts(server)!!
        assertEquals(true, facts.hr)
        assertEquals(true, Access.mayRemoveFace(facts))
        assertEquals(base + FACES, seen(server, faceFiles = true))
        assertEquals("hr false is no HR", false, Access.facts(server + ("hr" to false))!!.hr)
        // `hr` decides alone when it is there; `roles` only when it is not.
        assertEquals(false, Access.facts(server + mapOf("hr" to false, "roles" to listOf("HR Manager")))!!.hr)
        assertEquals(true, Access.facts(server - "hr" + ("roles" to listOf("HR Manager")))!!.hr)
    }

    @Test
    fun r15_faceWorkWithdrawn_wipesTheFacesOnThePhone() {
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "sites" to listOf(site("approver"))))))
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "hr" to true, "sites" to listOf(site("approver"))))))
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1"))))
        assertEquals(false, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "sites" to listOf(site("supervisor"))))))
        assertEquals(false, Access.faceWithdrawn(Access.facts(answer("hr" to true))))
        assertEquals("nobody known: nothing is wiped on a guess", false, Access.faceWithdrawn(null))
    }

    @Test
    fun r14_onlyHrAndTheAdminRemoveAFace() {
        fun may(vararg a: Pair<String, Any?>) = Access.mayRemoveFace(Access.facts(answer("employee" to "E1", *a))!!)
        assertEquals(true, may("roles" to listOf("HR User")))
        assertEquals(true, may("manager" to true))
        assertEquals(false, may("sites" to listOf(site("supervisor"))))
        assertEquals(false, may("sites" to listOf(site("verifier"))))
        assertEquals(false, may("sites" to listOf(site("approver"))))
    }

    @Test
    fun r11_aDamagedAnswerShowsOnlyThePhonesOwnScreens() {
        assertNull(Access.facts(mapOf("user" to "Guest", "manager" to true)))
        assertNull(Access.facts(emptyMap()))
        assertEquals(Access.PHONE_ONLY, Access.screens(null, faceFiles = true, modules = all))
        // Flags of the wrong kind are not taken as yes.
        assertEquals(base, seen(answer("manager" to "true", "sites" to listOf(mapOf("supervisor" to "1")), "roles" to "HR User")))
    }

    @Test
    fun aModuleSwitchedOffIsNotShownButThePhonesOwnScreensStay() {
        val a = answer("employee" to "E1", "check_in_sites" to listOf(site()), "sites" to listOf(site("supervisor")), "has_mailbox" to true)
        assertEquals(setOf(MORE, ALERTS, DISPLAY, PHONE, COCKPIT), seen(a, faceFiles = true, modules = setOf("cockpit")))
    }
}
