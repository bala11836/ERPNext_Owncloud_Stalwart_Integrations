package java.security

import com.example.erp.core.platform.BigInteger
import com.example.erp.core.platform.ECPublicKey

object MessageDigest {
    fun getInstance(name: String) = apply { require(name == "SHA-256") }
    fun digest(bytes: ByteArray): ByteArray = com.example.erp.core.platform.sha256(bytes)
}

class KeyPair(val public: ECPublicKey)

/**
 * Makes no key: it always hands out the public half of the example key of RFC 6979, A.2.5 (P-256), for the tests that only need the
 * bytes of one. A test that signs or verifies is in a `*JvmTest.kt` file and does not run here.
 */
class KeyPairGenerator private constructor() {
    fun initialize(curve: java.security.spec.ECGenParameterSpec) = require(curve.name == "secp256r1") { "only P-256" }
    fun generateKeyPair() = KeyPair(ECPublicKey(number("60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6"), number("7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299")))
    private fun number(hex: String) = BigInteger(1, hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray())

    companion object {
        fun getInstance(name: String) = KeyPairGenerator().also { require(name == "EC") }
    }
}
