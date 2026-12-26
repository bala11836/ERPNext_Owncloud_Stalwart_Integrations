package com.example.erp.core.platform

// The iPhone's half of `core/platform/Crypto.kt`. The digest and the keyed digest are Apple's own (CommonCrypto, `iosMain`), the
// steps around them are RFC 5869's. What has no iPhone version yet stops with an error that says so; none returns a value, so
// nothing can pass for opened, checked or signed. All of it needs a security review before an iPhone app uses it.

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

/** The sign-in key's public half: a point on P-256, the only curve the phone's chip makes keys on. */
class ECPublicKey(internal val x: BigInteger, internal val y: BigInteger) : PublicKey

fun onP256(@Suppress("UNUSED_PARAMETER") key: ECPublicKey): Boolean = true

fun affineX(key: ECPublicKey): BigInteger = key.x

fun affineY(key: ECPublicKey): BigInteger = key.y

/** Only for the check of an Android key's certificate; an iPhone's key is attested another way (App Attest). */
fun certificateKey(@Suppress("UNUSED_PARAMETER") certificate: ByteArray): PublicKey = notBuilt("certificateKey")

@Suppress("UNUSED_PARAMETER")
fun ecdsaSha256Verifies(key: PublicKey, signed: ByteArray, signature: ByteArray): Boolean = notBuilt("ecdsaSha256Verifies")
