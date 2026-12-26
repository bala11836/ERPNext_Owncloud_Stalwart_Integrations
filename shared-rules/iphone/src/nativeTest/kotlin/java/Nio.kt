package java.nio

enum class ByteOrder { BIG_ENDIAN, LITTLE_ENDIAN }

/** Four bytes of a number put at a place, the highest first unless told otherwise. */
class ByteBuffer private constructor(private val bytes: ByteArray) {
    private var order = ByteOrder.BIG_ENDIAN
    private var next = 0
    fun order(order: ByteOrder) = apply { this.order = order }
    fun putInt(at: Int, value: Int) = apply {
        for (i in 0..3) bytes[at + i] = (value ushr (if (order == ByteOrder.BIG_ENDIAN) 24 - 8 * i else 8 * i)).toByte()
    }
    fun putFloat(at: Int, value: Float) = putInt(at, value.toRawBits())

    /** One number after the other, from the start. */
    fun putFloat(value: Float) = putFloat(next, value).also { next += 4 }
    fun array(): ByteArray = bytes

    companion object {
        fun wrap(bytes: ByteArray) = ByteBuffer(bytes)
        fun allocate(size: Int) = ByteBuffer(ByteArray(size))
    }
}
