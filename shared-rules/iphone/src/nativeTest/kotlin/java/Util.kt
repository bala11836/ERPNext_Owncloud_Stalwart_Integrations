package java.util

import com.example.erp.core.platform.base64
import com.example.erp.core.platform.base64Url
import com.example.erp.core.platform.fromBase64
import com.example.erp.core.platform.fromBase64Url
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.sqrt

object Base64 {
    class Encoder internal constructor(private val write: (ByteArray) -> String, private val bare: Encoder? = null) {
        fun encodeToString(bytes: ByteArray): String = write(bytes)
        fun withoutPadding(): Encoder = bare!!
    }

    class Decoder internal constructor(private val read: (String) -> ByteArray) {
        fun decode(text: String): ByteArray = read(text)
    }

    fun getEncoder() = Encoder(::base64, Encoder({ base64(it).trimEnd('=') }))
    fun getUrlEncoder() = Encoder({ base64(it).replace('+', '-').replace('/', '_') }, Encoder(::base64Url))
    fun getDecoder() = Decoder(::fromBase64)
    fun getUrlDecoder() = Decoder(::fromBase64Url)
}

/** The same numbers for the same [seed] every time, but not Java's own row of them. */
class Random(seed: Long) : kotlin.random.Random() {
    private val from = kotlin.random.Random(seed)
    override fun nextBits(bitCount: Int): Int = from.nextBits(bitCount)
    fun nextGaussian(): Double = sqrt(-2 * ln(1 - from.nextDouble())) * cos(2 * PI * from.nextDouble())
}
