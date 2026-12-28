package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Addresses are written from parts, so no host stands in the source as a link (repository rule). */
private const val WEB = "https:" + "//"
private const val PLAIN = "http:" + "//"

/** Row FL21 of the path table in AuthFlow.kt; it reads its sample page from a file with Java, so it does not run for the iPhone. */
class AuthFlowJvmTest {
    @Test
    fun fl21_theConsentValueIsReadOnlyFromThisAttemptsOwnPage() {
        // The page as the pinned template writes it (tests/test_chat_mas_templates.py holds the two together).
        val sample = java.io.File("src/test/resources/consent-page.html").readText(Charsets.UTF_8)
        val base = "${WEB}chat-auth.example.invalid"
        val at = "$base/consent/01KBCONSENT0000000000000AA"
        val state = "c3RhdGUtb2YtdGhpcy1vbmU"
        val csrf = "Zm9ybS12YWx1ZS1vZi10aGUtY29uc2VudC1wYWdlLTE"
        val open = """<form method="POST" class="cpd-form-root" id="cloud-continue">"""
        val input = """<input type="hidden" name="csrf" value="$csrf" />"""
        fun read(html: String? = sample, place: String = at, status: Int = 200, mine: String = state, name: String = "name") =
            AuthFlow.consentCsrf(place, Page(status, null, null, html), base, ConsentFor(mine, name))
        /** The sample with [from] (which must stand in it) replaced once. */
        fun with(from: String, to: String): String = sample.also { assertTrue(from, from in it) }.replaceFirst(from, to)
        assertEquals(csrf, read())
        assertEquals("a base with a slash at its end", csrf, AuthFlow.consentCsrf(at, Page(200, null, null, sample), "$base/", ConsentFor(state, "name")))
        // Whose consent it is: another attempt's page, another person's, or nothing to compare with.
        for (other in listOf("c3RhdGUtb2YtdGhlLW90aGVy", state.dropLast(1), state.drop(1), "", "c3Rh", "$state\"")) assertNull(other, read(mine = other))
        assertNull("the state elsewhere on the page is not the cancel link's", read(with("state=$state", "x=$state")))
        for (other in listOf("other", "nam", "ame", "", " ")) assertNull(other, read(name = other))
        // Where it stands.
        for (other in listOf(
            "${WEB}sso.example.invalid/consent/01KBCONSENT0000000000000AA", "${PLAIN}chat-auth.example.invalid/consent/01KBCONSENT0000000000000AA",
            "$base.evil.example/consent/01KBCONSENT0000000000000AA", "$base:444/consent/01KBCONSENT0000000000000AA", "$base/device/01KBCONSENT0000000000000AA",
            "$base/consent/01KBCONSENT0000000000000A", "$base/consent/01KBCONSENT0000000000000AAA", "$at/", "$at?x=1", "$at#x", "$base/x/consent/01KBCONSENT0000000000000AA",
        )) assertNull(other, read(place = other))
        // What came: only a 200 page.
        for (status in listOf(201, 303, 403, 500)) assertNull("$status", read(status = status))
        assertNull("no page", read(html = null))
        // Its form: one, a POST with no address, one hidden csrf and nothing else.
        assertNull("a refusal page has only the logout form", read(with(open, """<form method="POST" action="/logout">""")))
        assertNull("two such forms", read(with(open, "$open</form>$open")))
        assertNull("two, the other written differently", read(with("<body>", "<body><form id='cloud-continue'></form>")))
        assertNull("an address of its own", read(with(open, open.dropLast(1) + """ action="/x">""")))
        assertNull("a GET", read(with(open, open.replace("POST", "GET"))))
        assertNull("only an id that starts so", read(with(open, open.replace("cloud-continue", "cloud-continue-2"))))
        assertNull("never the logout form's value", read(with(input, "")))
        assertNull("a second field", read(with(input, """$input<input type="checkbox" name="all" />""")))
        assertNull("a field the person would see", read(with(input, input.replace("hidden", "text"))))
        assertNull("another field", read(with(input, input.replace("name=\"csrf\"", "name=\"token\""))))
        for (bad in listOf("", "a&amp;b=c", "a b", "a%20b")) assertNull(bad, read(with(input, input.replace(csrf, bad))))
        assertNull("cut short", read(sample.replace("</form>", "")))
        assertNull("a form inside the form", read(with(input, "$input<form>")))
        // Nothing of it is ever printed.
        assertEquals("ConsentFor(…)", ConsentFor(state, "name").toString())
        assertEquals("Page(200)", Page(200, null, null, sample).toString())
    }
}
