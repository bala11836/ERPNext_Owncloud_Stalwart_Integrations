package com.example.erp.core.platform

// The iPhone's half of `core/platform/Bytes.kt`: the same bytes as Java's data streams write, the highest byte first.

/** Also thrown when the bytes end too soon. */
open class IOException(message: String? = null, cause: Throwable? = null) : Exception(message, cause)

class ByteArrayOutputStream(size: Int = 32) {
    private var bytes = ByteArray(size)
    private var used = 0

    fun write(one: Int) {
        room(1)
        bytes[used++] = one.toByte()
    }

    fun write(more: ByteArray) {
        room(more.size)
        more.copyInto(bytes, used)
        used += more.size
    }

    fun size(): Int = used
    fun toByteArray(): ByteArray = bytes.copyOf(used)

    private fun room(more: Int) {
        if (used + more > bytes.size) bytes = bytes.copyOf(maxOf(bytes.size * 2, used + more))
    }
}

class DataOutputStream(private val out: ByteArrayOutputStream) : AutoCloseable {
    fun write(one: Int) = out.write(one)
    fun write(bytes: ByteArray) = out.write(bytes)
    fun writeBoolean(value: Boolean) = out.write(if (value) 1 else 0)
    fun writeInt(value: Int) = highFirst(value.toLong(), 4)
    fun writeLong(value: Long) = highFirst(value, 8)
    fun writeFloat(value: Float) = writeInt(value.toBits())
    fun writeDouble(value: Double) = writeLong(value.toBits())

    /** Java's own form: a two-byte length, then each UTF-16 unit in one to three bytes; U+0000 in two. */
    fun writeUTF(text: String) {
        val bytes = ByteArrayOutputStream(text.length)
        for (c in text) {
            val n = c.code
            when {
                n in 1..0x7f -> bytes.write(n)
                n < 0x800 -> { bytes.write(0xc0 or (n shr 6)); bytes.write(0x80 or (n and 0x3f)) }
                else -> { bytes.write(0xe0 or (n shr 12)); bytes.write(0x80 or ((n shr 6) and 0x3f)); bytes.write(0x80 or (n and 0x3f)) }
            }
        }
        if (bytes.size() > 0xffff) throw IOException("a text that is too long")
        highFirst(bytes.size().toLong(), 2)
        out.write(bytes.toByteArray())
    }

    /** Nothing waits here: every byte is already in [out]. */
    fun flush() = Unit
    override fun close() = Unit

    private fun highFirst(value: Long, bytes: Int) {
        for (i in bytes - 1 downTo 0) out.write((value shr (8 * i)).toInt())
    }
}

class ByteArrayInputStream(private val bytes: ByteArray) {
    private var at = 0

    /** The next byte (0 to 255), or -1 at the end. */
    fun read(): Int = if (at < bytes.size) bytes[at++].toInt() and 0xff else -1
}

class DataInputStream(private val from: ByteArrayInputStream) : AutoCloseable {
    fun read(): Int = from.read()
    fun readBoolean(): Boolean = next() != 0
    fun readInt(): Int = highFirst(4).toInt()
    fun readLong(): Long = highFirst(8)
    fun readFloat(): Float = Float.fromBits(readInt())
    fun readDouble(): Double = Double.fromBits(readLong())

    fun readFully(into: ByteArray) {
        for (i in into.indices) into[i] = next().toByte()
    }

    fun readUTF(): String {
        val bytes = ByteArray(highFirst(2).toInt()).also(::readFully)
        val text = StringBuilder(bytes.size)
        var i = 0
        fun more(): Int = (if (i < bytes.size) bytes[i++].toInt() and 0xff else 0).also { if (it and 0xc0 != 0x80) throw IOException("a damaged text") } and 0x3f
        while (i < bytes.size) {
            val first = bytes[i++].toInt() and 0xff
            text.append(
                when (first shr 4) {
                    in 0..7 -> first
                    12, 13 -> ((first and 0x1f) shl 6) or more()
                    14 -> ((first and 0x0f) shl 12) or (more() shl 6) or more()
                    else -> throw IOException("a damaged text")
                }.toChar(),
            )
        }
        return text.toString()
    }

    override fun close() = Unit

    private fun next(): Int = from.read().also { if (it < 0) throw IOException("the bytes end too soon") }

    private fun highFirst(bytes: Int): Long {
        var value = 0L
        repeat(bytes) { value = (value shl 8) or next().toLong() }
        return value
    }
}

/** The float32 numbers in [bytes], 4 bytes each, the lowest byte first (as the server sends face templates). */
fun littleEndianFloats(bytes: ByteArray): FloatArray = FloatArray(bytes.size / 4) { n ->
    Float.fromBits((0..3).fold(0) { sum, i -> sum or ((bytes[4 * n + i].toInt() and 0xff) shl (8 * i)) })
}

/** Writes [floats] into [bytes] (4 bytes each), the reverse of [littleEndianFloats]. */
fun putLittleEndian(floats: FloatArray, bytes: ByteArray) {
    require(floats.size <= bytes.size / 4) { "no room for the numbers" }
    floats.forEachIndexed { n, f -> for (i in 0..3) bytes[4 * n + i] = (f.toRawBits() shr (8 * i)).toByte() }
}
