package com.example.erp.core.platform

class URISyntaxException(message: String) : Exception(message)

/**
 * A web address, taken apart as `java.net.URI` does it (RFC 2396). Sign-in, chat and the private network decide by its host,
 * so this refuses every address Java refuses (`JavaBesideTest` compares them), and also every address with `[` in its host
 * (a literal IPv6 address), which no server of ours has.
 */
class URI private constructor(
    val scheme: String?, val rawAuthority: String?, val rawUserInfo: String?, val host: String?, val port: Int,
    /** Null for an address without a hierarchy (`mailto:x`). */
    val rawPath: String?, val rawQuery: String?, val rawFragment: String?, private val opaque: String?,
    /** The text it was read from, which Java gives back as it was. */
    private val written: String?,
) {
    private constructor(other: URI) : this(other.scheme, other.rawAuthority, other.rawUserInfo, other.host, other.port, other.rawPath, other.rawQuery, other.rawFragment, other.opaque, other.written)

    constructor(text: String) : this(read(text))

    /** [link] as this page would follow it; an [IllegalArgumentException] when it is no address. */
    fun resolve(link: String): URI {
        val to = try {
            URI(link)
        } catch (e: URISyntaxException) {
            throw IllegalArgumentException(e.message, e)
        }
        if (to.opaque != null || opaque != null || to.scheme != null) return to
        if (to.rawAuthority != null) return to.with(scheme, to, to.rawPath, to.rawQuery)
        val path = to.rawPath.orEmpty()
        if (path.isEmpty() && to.rawFragment != null && to.rawQuery == null) return to.with(scheme, this, rawPath, rawQuery)
        val base = rawPath.orEmpty()
        val merged = when {
            path.startsWith('/') -> path
            path.isEmpty() -> base.substring(0, base.lastIndexOf('/') + 1)
            '/' in base || scheme == null -> base.substring(0, base.lastIndexOf('/') + 1) + path
            else -> "/$path"
        }
        return to.with(scheme, this, withoutDots(merged), to.rawQuery)
    }

    private fun with(scheme: String?, home: URI, path: String?, query: String?) = URI(scheme, home.rawAuthority, home.rawUserInfo, home.host, home.port, path, query, rawFragment, null, null)

    override fun equals(other: Any?): Boolean = other is URI && whole() == other.whole()
    override fun hashCode(): Int = whole().hashCode()
    override fun toString(): String = written ?: whole()
    private fun whole(): String = (scheme?.let { "$it:" } ?: "") + (opaque ?: ((rawAuthority?.let { "//$it" } ?: "") + rawPath.orEmpty() + (rawQuery?.let { "?$it" } ?: ""))) + (rawFragment?.let { "#$it" } ?: "")

    private companion object {
        const val UNRESERVED = "-_.!~*'()"
        const val USER = "$UNRESERVED;:&=+$,"
        const val NAME = "$UNRESERVED$,;:@&=+"
        const val PATH = "$UNRESERVED:@&=+$,;/"
        const val ANY = "$UNRESERVED;/?:@&=+$,[]"

        fun bad(what: String): Nothing = throw URISyntaxException("Not a web address: $what")

        fun Char.isPlain() = this in 'a'..'z' || this in 'A'..'Z' || this in '0'..'9'

        /** Letters, digits, [more], a whole `%XX`, and letters beyond ASCII that are neither spaces nor control characters. */
        fun fits(text: String, more: String): Boolean {
            var i = 0
            while (i < text.length) {
                val c = text[i]
                when {
                    c.isPlain() || c in more -> i++
                    c == '%' -> if (i + 2 < text.length && text[i + 1].isHex() && text[i + 2].isHex()) i += 3 else bad("a broken %XX")
                    c.code > 0x80 && c.category !in BLANK -> i++
                    else -> return false
                }
            }
            return true
        }

        val BLANK = setOf(CharCategory.SPACE_SEPARATOR, CharCategory.LINE_SEPARATOR, CharCategory.PARAGRAPH_SEPARATOR, CharCategory.CONTROL)

        fun need(text: String, more: String, what: String) {
            if (!fits(text, more)) bad(what)
        }

        fun read(text: String): URI {
            val end = text.indexOfAny(charArrayOf('/', '?', '#')).let { if (it < 0) text.length else it }
            val colon = text.indexOf(':').takeIf { it in 0 until end }
            val scheme = colon?.let { text.substring(0, it) }
            if (scheme != null && (scheme.isEmpty() || !scheme[0].isLetter() || scheme.any { !it.isPlain() && it !in "+-." })) bad("the scheme")
            val rest = if (colon == null) text else text.substring(colon + 1)
            val fragment = rest.substringAfter('#', "").takeIf { '#' in rest }
            fragment?.let { need(it, ANY, "the fragment") }
            val main = rest.substringBefore('#')
            if (scheme != null && !main.startsWith('/')) {
                if (main.isEmpty()) bad("nothing after the scheme")
                need(main, ANY, "the address")
                return URI(scheme, null, null, null, -1, null, null, fragment, main, text)
            }
            val query = main.substringAfter('?', "").takeIf { '?' in main }
            query?.let { need(it, ANY, "the query") }
            val before = main.substringBefore('?')
            val twice = before.startsWith("//")
            val authority = if (twice) before.substring(2).substringBefore('/') else null
            val path = if (twice) before.substring(2 + authority!!.length) else before
            if (twice && authority!!.isEmpty() && path.isEmpty() && query == null && fragment == null) bad("no host")
            need(path, PATH, "the path")
            val server = authority?.takeIf { it.isNotEmpty() }?.let(::server)
            return URI(scheme, authority?.ifEmpty { null }, server?.user, server?.host, server?.port ?: -1, path, query, fragment, null, text)
        }

        class Server(val user: String?, val host: String, val port: Int)

        /** Null for a name that is no host (`a_b`): Java keeps such an authority too, without a host. */
        fun server(authority: String): Server? {
            if ('[' in authority || ']' in authority) bad("the host")
            need(authority, NAME, "the host")
            val user = authority.substringBefore('@', "").takeIf { '@' in authority }
            if (user != null && !fits(user, USER)) return null
            val place = if (user == null) authority else authority.substring(user.length + 1)
            val host = place.substringBefore(':')
            val port = place.substringAfter(':', "")
            if (port.any { it !in '0'..'9' } || !(isNumbers(host) || isName(host))) return null
            return Server(user, host, if (port.isEmpty()) -1 else port.toIntOrNull() ?: return null)
        }

        fun isNumbers(host: String) = host.split('.').let { all -> all.size == 4 && all.all { n -> n.isNotEmpty() && n.all { it in '0'..'9' } && (n.toIntOrNull() ?: 256) < 256 } }

        /** Labels of letters, digits and inner hyphens; the last of several starts with a letter; one dot may follow it. */
        fun isName(host: String): Boolean {
            val labels = host.removeSuffix(".").split('.')
            return labels.all { it.isNotEmpty() && it.first().isPlain() && it.last().isPlain() && it.all { c -> c.isPlain() || c == '-' } } && (labels.size == 1 || labels.last()[0].let { it in 'a'..'z' || it in 'A'..'Z' })
        }

        /** `/a/./b/../c` is `/a/c`; steps above the top fall away. A path without dots and double slashes stays as it is. */
        fun withoutDots(path: String): String {
            val steps = path.split('/')
            if (steps.none { it == "." || it == ".." } && "//" !in path) return path
            val kept = ArrayDeque<String>()
            for (step in steps) if (step == "..") kept.removeLastOrNull() else if (step.isNotEmpty() && step != ".") kept.addLast(step)
            val open = steps.last().let { it.isEmpty() || it == "." || it == ".." }
            return (if (path.startsWith('/')) "/" else "") + kept.joinToString("/") + if (open && kept.isNotEmpty()) "/" else ""
        }
    }
}
