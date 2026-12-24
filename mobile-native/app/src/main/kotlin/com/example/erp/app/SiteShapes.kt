package com.example.erp.app

import android.util.JsonReader
import android.util.JsonToken
import java.io.ByteArrayInputStream
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.GZIPInputStream

/**
 * What a site's map file carries to draw beside its picture: the building outlines in the file's own details (P298,
 * `tools/site_map/make_site_map.py`: PMTiles v3, gzip JSON, `buildings`). [buildings] is GeoJSON written again by us from the
 * places that were read, every block with a `height` in metres: the known one (`height_m`), else [LOW_BLOCK_M].
 */
class SiteShapes private constructor(val buildings: String) {
    companion object {
        /** The most the details may unpack to (the server's site_map.MAX_DETAILS); nothing past it is unpacked. */
        const val MAX_DETAILS = 8 shl 20

        /** How high a block is drawn when its height is not known. Not a measurement: the page says so under "Map data". */
        const val LOW_BLOCK_M = 6

        private const val HEADER = 127
        private const val MAX_HEIGHT_M = 1000.0
        private const val MAX_NESTING = 4

        /**
         * The shapes of the map [file]; null when it has none, or its details are missing, damaged or too large: the page
         * then shows the picture only. A single shape that is not a real outline is left out. Call it off the main thread.
         */
        fun read(file: ByteArray): SiteShapes? = try {
            details(file)?.let { shapes(JsonReader(it.reader())) }
        } catch (e: IOException) {
            null // cut off, not gzip, not JSON, or more than MAX_DETAILS
        } catch (e: IllegalStateException) {
            null // JSON of another shape
        } catch (e: NumberFormatException) {
            null
        }

        private fun details(file: ByteArray): InputStream? {
            if (file.size < HEADER || !"PMTiles\u0003".toByteArray().contentEquals(file.copyOf(8))) return null
            val header = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN)
            val at = header.getLong(24)
            val length = header.getLong(32)
            if (at < HEADER || length !in 1L..MAX_DETAILS || at > file.size - length) return null
            val packed = ByteArrayInputStream(file, at.toInt(), length.toInt())
            return when (file[97].toInt()) {
                1 -> packed
                2 -> AtMost(GZIPInputStream(packed), MAX_DETAILS)
                else -> null
            }
        }

        private fun shapes(json: JsonReader): SiteShapes? {
            var buildings: String? = null
            json.fields { name -> if (name == "buildings") buildings = json.collection() else json.skipValue() }
            if (json.peek() != JsonToken.END_DOCUMENT) return null
            return buildings?.let(::SiteShapes)
        }

        /** Every field of an object ([each] reads its value); anything else is stepped over. */
        private inline fun JsonReader.fields(each: (String) -> Unit) {
            if (peek() != JsonToken.BEGIN_OBJECT) return skipValue()
            beginObject()
            while (hasNext()) each(nextName())
            endObject()
        }

        private fun JsonReader.collection(): String? {
            val out = StringBuilder()
            fields { name ->
                if (name == "features" && peek() == JsonToken.BEGIN_ARRAY) {
                    beginArray()
                    while (hasNext()) feature()?.let { out.append(if (out.isEmpty()) "" else ",").append(it) }
                    endArray()
                } else skipValue()
            }
            return if (out.isEmpty()) null else """{"type":"FeatureCollection","features":[$out]}"""
        }

        private fun JsonReader.feature(): String? {
            var type: String? = null
            var places: Any? = null
            var height: Double? = null
            fields { part ->
                when (part) {
                    "geometry" -> fields { name -> if (name == "type") type = text() else if (name == "coordinates") places = numbers() else skipValue() }
                    "properties" -> fields { name -> if (name == "height_m") height = numbers() as? Double else skipValue() }
                    else -> skipValue()
                }
            }
            val outline = places.takeIf { type == "Polygon" }?.let(::polygon) ?: return null
            val high = height?.takeIf { it > 0 && it <= MAX_HEIGHT_M } ?: LOW_BLOCK_M
            return """{"type":"Feature","properties":{"height":$high},"geometry":{"type":"Polygon","coordinates":$outline}}"""
        }

        private fun JsonReader.text(): String? = if (peek() == JsonToken.STRING) nextString() else null.also { skipValue() }

        /** A number, or lists of them as deep as an outline goes; anything else is null. */
        private fun JsonReader.numbers(depth: Int = 0): Any? = when {
            peek() == JsonToken.NUMBER -> nextDouble()
            peek() == JsonToken.BEGIN_ARRAY && depth < MAX_NESTING -> {
                beginArray()
                val all = mutableListOf<Any?>()
                while (hasNext()) all += numbers(depth + 1)
                endArray()
                all
            }
            else -> null.also { skipValue() }
        }

        private fun polygon(rings: Any): String? =
            (rings as? List<*>)?.takeIf { it.isNotEmpty() }?.map { line(it, 4) ?: return null }?.joinToString(",", "[", "]")

        private fun line(places: Any?, least: Int): String? =
            (places as? List<*>)?.takeIf { it.size >= least }?.map { place(it) ?: return null }?.joinToString(",", "[", "]")

        private fun place(at: Any?): String? {
            val (lon, lat) = (at as? List<*>)?.takeIf { it.size >= 2 } ?: return null
            return if (lon is Double && lat is Double && lon in -180.0..180.0 && lat in -85.0..85.0) "[$lon,$lat]" else null
        }
    }

    /** A stream that ends in an error past [most] bytes: a small packed file can hold gigabytes. */
    private class AtMost(from: InputStream, private val most: Int) : FilterInputStream(from) {
        private var count = 0L

        override fun read(): Int = super.read().also { if (it >= 0) counted(1) }
        override fun read(b: ByteArray, off: Int, len: Int): Int = super.read(b, off, len).also { if (it > 0) counted(it) }

        private fun counted(n: Int) {
            count += n
            if (count > most) throw IOException("larger than $most bytes")
        }
    }
}
