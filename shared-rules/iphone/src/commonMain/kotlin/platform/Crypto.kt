package com.example.erp.core.platform

// The iPhone's half of `core/platform/Crypto.kt`. The digest and the keyed digest are Apple's own (CommonCrypto, `iosMain`), the
// steps around them are RFC 5869's. Whether a point is on the curve is worked out here ([onP256]): a sum over public numbers, no
// secret in it. What has no iPhone version yet stops with an error that says so ([notBuilt]); no check here answers yes without
// checking. All of it needs a security review before an iPhone app uses it.

/** Why a call stops: this part has no iPhone version yet. */
internal fun notBuilt(what: String): Nothing = throw NotImplementedError("iPhone: not built yet ($what)")

/** What the phone's crypto throws when a key, a tag or a length does not fit. */
open class GeneralSecurityException(message: String? = null) : Exception(message)

expect fun sha256(bytes: ByteArray): ByteArray

internal expect fun hmacSha256(key: ByteArray, bytes: ByteArray): ByteArray

/** SHA-256 as 64 small hex letters. */
fun sha256Hex(bytes: ByteArray): String = sha256(bytes).joinToString("") { (it.toInt() and 0xff).toString(16).padStart(2, '0') }

/** Compared in full whatever the first difference, so the time taken says nothing about the expected bytes. */
fun sameBytes(a: ByteArray, b: ByteArray): Boolean {
    var apart = a.size xor b.size
    for (i in a.indices) apart = apart or (a[i].toInt() xor (if (b.isEmpty()) 0 else b[i % b.size].toInt()))
    return apart == 0
}

/** HKDF-SHA256 (RFC 5869) to [length] bytes; an empty [salt] is 32 zero bytes. */
fun hkdfSha256(secret: ByteArray, salt: ByteArray, info: ByteArray, length: Int): ByteArray {
    val prk = hmacSha256(if (salt.isEmpty()) ByteArray(32) else salt, secret)
    var out = ByteArray(0)
    var t = ByteArray(0)
    var i = 1
    while (out.size < length) {
        t = hmacSha256(prk, t + info + i.toByte())
        out += t
        i++
    }
    return out.copyOf(length)
}

/** Apple opens AES-GCM only from Swift (CryptoKit), so this comes with the app's Swift part. */
@Suppress("UNUSED_PARAMETER")
fun openAesGcm(key: ByteArray, nonce: ByteArray, aad: ByteArray, sealed: ByteArray): ByteArray = notBuilt("openAesGcm")

interface PublicKey

/** The sign-in key's public half as two numbers. Any two can stand here, as in Java: [onP256] says whether they are a P-256 key. */
class ECPublicKey(internal val x: BigInteger, internal val y: BigInteger) : PublicKey

private fun number32(hex: String): ByteArray = hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray()

// P-256's prime p and its b (NIST SP 800-186, 3.2.1.3). Numbers below p are 32 bytes here, the highest first.
private val P256_P = number32("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff")
private val P256_B = number32("5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b")

/**
 * Whether [key] is a point on P-256 (SEC 1, 3.2.2.1): both numbers below p, and y^2 = x^3 - 3x + b (mod p). Two zeros
 * (a common way to write "no point") do not fit the sum. Every such point is a key: the curve has no smaller group.
 */
// ponytail: bit by bit, about 1,200 sums of 32 bytes for a key made or checked once, and not in constant time (a public key is no
// secret). Apple's Security can take its place when it opens certificates here too.
fun onP256(key: ECPublicKey): Boolean {
    val x = belowP(key.x) ?: return false
    val y = belowP(key.y) ?: return false
    val right = sumModP(timesModP(timesModP(x, x), x), P256_B)
    return right.contentEquals(sumModP(timesModP(y, y), sumModP(x, sumModP(x, x)))) // the 3x stands on this side
}

private fun belowP(number: BigInteger): ByteArray? {
    if (number.bitLength() > 256) return null
    val bytes = ByteArray(32) + number.toByteArray()
    return bytes.copyOfRange(bytes.size - 32, bytes.size).takeIf(::isBelowP)
}

private fun isBelowP(number: ByteArray): Boolean {
    val i = number.indices.firstOrNull { number[it] != P256_P[it] } ?: return false
    return (number[i].toInt() and 0xff) < (P256_P[i].toInt() and 0xff)
}

/** a + b mod p, for two numbers below p. */
private fun sumModP(a: ByteArray, b: ByteArray): ByteArray {
    val sum = ByteArray(32)
    var carry = 0
    for (i in 31 downTo 0) {
        val s = (a[i].toInt() and 0xff) + (b[i].toInt() and 0xff) + carry
        sum[i] = s.toByte()
        carry = s shr 8
    }
    if (carry == 0 && isBelowP(sum)) return sum
    var borrow = 0
    for (i in 31 downTo 0) {
        val d = (sum[i].toInt() and 0xff) - (P256_P[i].toInt() and 0xff) - borrow
        sum[i] = d.toByte()
        borrow = if (d < 0) 1 else 0
    }
    return sum
}

/** a * b mod p, for two numbers below p: doubled for each bit of [b], and [a] added where the bit is set. */
private fun timesModP(a: ByteArray, b: ByteArray): ByteArray {
    var out = ByteArray(32)
    for (bit in 0 until 256) {
        out = sumModP(out, out)
        if (((b[bit / 8].toInt() shr (7 - bit % 8)) and 1) == 1) out = sumModP(out, a)
    }
    return out
}

fun affineX(key: ECPublicKey): BigInteger = key.x

fun affineY(key: ECPublicKey): BigInteger = key.y

/** Only for the check of an Android key's certificate; an iPhone's key is attested another way (App Attest). */
fun certificateKey(@Suppress("UNUSED_PARAMETER") certificate: ByteArray): PublicKey = notBuilt("certificateKey")

@Suppress("UNUSED_PARAMETER")
fun ecdsaSha256Verifies(key: PublicKey, signed: ByteArray, signature: ByteArray): Boolean = notBuilt("ecdsaSha256Verifies")
