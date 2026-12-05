package com.example.erp.app

import com.example.erp.core.Page
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.io.IOException
import java.io.InputStream
import java.net.CookieManager
import java.net.HttpURLConnection
import java.net.URI
import org.json.JSONArray
import org.json.JSONObject

/**
 * The one real connection to the server. Every call of the app goes through here, so these hold for all of them:
 * - it talks to the one configured server and to nothing else (and, for the app's own sign-in and key enrolment
 *   only, the sign-in service: [hop]): a redirect is never followed, it is handed back (the saving layer reads it as
 *   "signed out");
 * - encrypted only (https). The single exception is the device's own loopback address, which the tests' pretend
 *   server uses; nothing sent there leaves the device;
 * - the tracking number travels with every call (`X-Request-ID`): each caller passes the write's own request ID as
 *   the tracking number, so the header and the argument never differ (API.md "Every write, once", P157);
 * - the app's version travels with every call (`X-App-Version`, P158): from here only, the app's own API client, never
 *   from a web page the app shows (the app shows none: sign-in and web pages open in the phone's browser);
 * - the sign-in token, when there is one, goes only into the Authorization header, never into an address.
 * It must be called off the main thread.
 */
class HttpTransport(
    base: String,
    private val appVersion: String = BuildConfig.VERSION_NAME,
    /** The sign-in service's https address (scheme and host), the one other place [hop] goes (P82); empty: none. */
    signIn: String = "",
    private val token: () -> String? = { null },
) : Transport {
    private val root: URI
    private val signInRoot: URI?

    init {
        // API.md: at most 40 of A-Z a-z 0-9 . _ + -; a build with another version name is a build fault.
        require(VERSION.matches(appVersion)) { "the app version is 1 to 40 of A-Z a-z 0-9 . _ + -" }
        val uri = runCatching { URI(base) }.getOrNull()
        require(
            uri != null && uri.host != null && uri.userInfo == null && uri.query == null && uri.fragment == null &&
                uri.path.orEmpty().trim('/').isEmpty(),
        ) { "the server address is a host and nothing else" }
        require(uri.scheme == "https" || (uri.scheme == "http" && uri.host == LOOPBACK)) { "the server is reached encrypted only" }
        root = uri
        signInRoot = signIn.takeIf { it.isNotEmpty() }?.let { URI(it) }?.also {
            require(it.host != null && it.userInfo == null && it.query == null && it.path.orEmpty().isEmpty()) { "the sign-in address is a host and nothing else" }
            require(it.scheme == "https" || (it.scheme == "http" && it.host == LOOPBACK)) { "the sign-in service is reached encrypted only" }
        }
    }

    /**
     * One step of the app's own sign-in or key enrolment (P82, [KeyFlow]): a GET, or a POST of [json], to the ERP or
     * the sign-in service only, in the session [jar] (its cookies sent and kept; on a POST the `authentik_csrf`
     * cookie's value as `X-authentik-CSRF`, as the sign-in service asks). A redirect is never followed: its Location
     * is handed back for the rules to decide. No `X-App-Version` or token goes with it, and nothing of it is logged.
     * Null: no answer (no connection, a timeout, an address that is not one of the two).
     */
    fun hop(jar: CookieManager, address: String, json: Map<String, Any?>? = null): Page? {
        val uri = try {
            URI(address)
        } catch (e: java.net.URISyntaxException) {
            return null
        }
        if (uri.rawUserInfo != null || listOfNotNull(root, signInRoot).none { it.scheme == uri.scheme && it.rawAuthority == uri.rawAuthority }) return null
        val connection = try {
            uri.toURL().openConnection() as HttpURLConnection
        } catch (e: IOException) {
            return null
        } catch (e: IllegalArgumentException) {
            return null
        }
        try {
            connection.requestMethod = if (json == null) "GET" else "POST"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            // JSON for every step, as sir's reference client (p82/android-key-reference) does against the same service.
            connection.setRequestProperty("Accept", "application/json")
            jar.get(uri, emptyMap())["Cookie"]?.takeIf { it.isNotEmpty() }?.let { connection.setRequestProperty("Cookie", it.joinToString("; ")) }
            if (json != null) {
                jar.cookieStore.get(uri).firstOrNull { it.name == "authentik_csrf" }?.let { connection.setRequestProperty("X-authentik-CSRF", it.value) }
                val bytes = JSONObject(json).toString().toByteArray()
                connection.setRequestProperty("Content-Type", "application/json")
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.outputStream.use { it.write(bytes) }
            }
            val status = connection.responseCode
            jar.put(uri, connection.headerFields)
            val text = (if (status < 400) connection.inputStream else connection.errorStream)?.use(::readCapped).orEmpty()
            val body = try {
                settingsMap(JSONObject(text))
            } catch (e: org.json.JSONException) {
                null // a page, not an answer of the flow API: the rules read it as such
            }
            return Page(status, connection.getHeaderField("Location"), body)
        } catch (e: IOException) {
            return null
        } catch (e: RuntimeException) {
            return null // some phones' network code throws unchecked errors (as in [send])
        } finally {
            connection.disconnect()
        }
    }

    override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply = callAs(token(), method, args, trackingId)

    /**
     * One call with exactly this sign-in token, so whoever renews tokens knows which one the server refused.
     * [read]: a call that only reads, sent as GET with its arguments in the address (some reading calls of the
     * server accept nothing else). The token still goes only into the header.
     */
    fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean = false): Reply {
        if (read) {
            val query = args.entries.filter { it.value != null }.joinToString("&") { (name, value) -> encode(name) + "=" + encode(value!!) }
            return send(method, query, trackingId, null, null, bearer, wrapped = true)
        }
        val body = JSONObject()
        for ((name, value) in args) body.put(name, value ?: JSONObject.NULL)
        return send(method, "", trackingId, "application/json", body.toString(), bearer, wrapped = true)
    }

    /**
     * The sign-in's own calls (a code for tokens, a renewal, a revoke): a form, as the OAuth standard asks, and an
     * answer whose fields are the JSON itself, not under "message". [fields] is `name=value&...`, already encoded.
     * [bearer] only where the gateway lets nothing through without it (the revoke).
     */
    fun form(method: String, fields: String, trackingId: String, bearer: String? = null): Reply =
        send(method, "", trackingId, "application/x-www-form-urlencoded", fields, bearer, wrapped = false)

    /** A POST of [body] (of [type]), or a GET when there is no body; [query] is already encoded. */
    private fun send(method: String, query: String, trackingId: String, type: String?, body: String?, bearer: String?, wrapped: Boolean): Reply {
        require(METHOD.matches(method)) { "not a server method name" }
        require(TRACKING.matches(trackingId)) { "not a tracking number" }
        val started = System.nanoTime()
        fun took() = (System.nanoTime() - started) / 1_000_000
        val connection = try {
            root.resolve("/api/method/$method" + if (query.isEmpty()) "" else "?$query").toURL().openConnection() as HttpURLConnection
        } catch (e: IOException) {
            return Reply.NoConnection(e.javaClass.simpleName, took())
        }
        // Set once the whole request has gone out: an answer lost after that may mean it was done (review, 1 Dec).
        var sent = false
        try {
            connection.requestMethod = if (body == null) "GET" else "POST"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            type?.let { connection.setRequestProperty("Content-Type", it) }
            connection.setRequestProperty("X-Request-ID", trackingId)
            connection.setRequestProperty("X-App-Version", appVersion)
            bearer?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            if (body != null) {
                val bytes = body.toByteArray()
                connection.doOutput = true
                // Streamed with its length, so the body really leaves while it is written, not at the answer.
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.outputStream.use { it.write(bytes) }
                sent = true
            }
            val status = connection.responseCode
            val text = (if (status < 400) connection.inputStream else connection.errorStream)?.use(::readCapped).orEmpty()
            return answer(status, text, took(), wrapped)
        } catch (e: IOException) {
            // No signal, a timeout, an unknown host, a certificate that is not the server's; or, after the request
            // went out whole, an answer that never came.
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } catch (e: RuntimeException) {
            // Some phones' network code throws unchecked errors (a security refusal, a broken socket): the same
            // answer, saying whether the request had gone out.
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val LOOPBACK = "127.0.0.1"
        const val CONNECT_MS = 10_000
        const val READ_MS = 30_000
        const val MAX_BYTES = 1_048_576
        val METHOD = Regex("[A-Za-z0-9_]+(\\.[A-Za-z0-9_]+)*")
        val TRACKING = Regex("[A-Za-z0-9_-]{16,80}")
        val VERSION = Regex("[A-Za-z0-9._+-]{1,40}")

        fun encode(text: String): String = java.net.URLEncoder.encode(text, Charsets.UTF_8.name())

        /** An answer larger than any real one is cut, so a faulty server cannot fill the phone's memory. */
        fun readCapped(stream: InputStream): String {
            val buffer = ByteArray(8192)
            val out = java.io.ByteArrayOutputStream()
            while (out.size() < MAX_BYTES) {
                val n = stream.read(buffer, 0, minOf(buffer.size, MAX_BYTES - out.size()))
                if (n < 0) break
                out.write(buffer, 0, n)
            }
            return out.toString(Charsets.UTF_8.name())
        }

        fun answer(status: Int, text: String, tookMs: Long, wrapped: Boolean): Reply {
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (json == null) {
                // The server's functions always answer in JSON. A "success" that is a page came from something in
                // between (a sign-in page, a hotspot's page), so the function was not reached: never "saved".
                return Reply.Answer(if (status in 200..299) 502 else status, tookMs = tookMs)
            }
            val message = if (wrapped) json.opt("message") else json
            val fields: Map<String, String?> = when (message) {
                is JSONObject -> message.keys().asSequence().associateWith { if (message.isNull(it)) null else plain(message.get(it)) }
                null, JSONObject.NULL -> emptyMap()
                else -> mapOf("value" to plain(message))
            }
            // A refusal's `code` stands at the top of the answer, beside the sentence ([com.example.erp.core.RefusalCodes]).
            // A decision on a record that changed since it was opened has no code of its own, only its kind (API.md).
            val code = when {
                status < 400 || !wrapped -> emptyMap()
                json.has("code") && !json.isNull("code") -> mapOf("code" to plain(json.get("code")))
                json.optString("exc_type") == "TimestampMismatchError" -> mapOf("code" to "changed")
                else -> emptyMap()
            }
            // P118: `approval_decide`'s `decided` and `changed` carry `now` beside the code (who decided, the state now).
            val now = if (status >= 400 && wrapped && json.has("now") && !json.isNull("now")) mapOf("now" to plain(json.get("now"))) else emptyMap()
            // A refusal of the sign-in's own calls has no sentence for a person: the app says its own.
            return Reply.Answer(status, if (status >= 400 && wrapped) sentence(json) else null, fields + code + now, tookMs)
        }

        /**
         * A value as text. Numbers are written out in full: the reader's own form for large and small numbers
         * ("1.25E7") is not an amount anyone can read or compare.
         * ponytail: the reader keeps about 15 significant digits of a decimal; enough for any amount in rupees and
         * paise. Read the number's original text (android.util.JsonReader) if a longer number ever matters.
         */
        fun plain(value: Any): String = when (value) {
            is Double, is Float -> java.math.BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
            else -> value.toString()
        }

        /** The server's own words for a refusal. Whether a person may read them is decided by the saving layer. */
        fun sentence(json: JSONObject): String? {
            val first = runCatching { JSONObject(JSONArray(json.getString("_server_messages")).getString(0)).getString("message") }.getOrNull()
            return first ?: (json.opt("message") as? String) ?: (json.opt("exception") as? String)
        }
    }
}

/**
 * The server's `bootstrap.settings` object as the plain values `AppSettings.parse` reads: `JSONObject.NULL` becomes
 * null (so a field left empty on the desk is the default, not a wrong type), a `JSONArray` becomes a List, and a
 * nested object a Map. Nothing is guessed or converted besides.
 */
fun settingsMap(json: JSONObject): Map<String, Any?> = json.keys().asSequence().associateWith { plain(json.opt(it)) }

private fun plain(value: Any?): Any? = when (value) {
    null, JSONObject.NULL -> null
    is JSONArray -> (0 until value.length()).map { plain(value.opt(it)) }
    is JSONObject -> settingsMap(value)
    else -> value
}
