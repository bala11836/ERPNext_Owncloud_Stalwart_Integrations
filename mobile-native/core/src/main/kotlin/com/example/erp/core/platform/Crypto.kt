package com.example.erp.core.platform

import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

// Digests, HKDF and opening AES-GCM: moved here unchanged from the rules that used them (docs/kmp-core-map.md). The crypto is
// the phone's own, never written here. A change in this file needs a security review. The safe (`Seal`), the sign-in key's bytes
// (`WebAuthn`) and the QR route (`hybrid`) keep their own calls.

/** What the phone's crypto throws when a key, a tag or a length does not fit. */
typealias GeneralSecurityException = java.security.GeneralSecurityException

fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

/** SHA-256 as 64 small hex letters. */
fun sha256Hex(bytes: ByteArray): String = sha256(bytes).joinToString("") { "%02x".format(it) }

/** Compared in full whatever the first difference, so the time taken says nothing about the expected bytes. */
fun sameBytes(a: ByteArray, b: ByteArray): Boolean = MessageDigest.isEqual(a, b)

/** HKDF-SHA256 (RFC 5869) to [length] bytes; an empty [salt] is 32 zero bytes. */
fun hkdfSha256(secret: ByteArray, salt: ByteArray, info: ByteArray, length: Int): ByteArray {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(SecretKeySpec(if (salt.isEmpty()) ByteArray(32) else salt, "HmacSHA256"))
    val prk = mac.doFinal(secret)
    mac.init(SecretKeySpec(prk, "HmacSHA256"))
    val out = ByteArrayOutputStream()
    var t = ByteArray(0)
    var i = 1
    while (out.size() < length) {
        mac.update(t)
        mac.update(info)
        mac.update(i.toByte())
        t = mac.doFinal()
        out.write(t)
        i++
    }
    return out.toByteArray().copyOf(length)
}

/** Opens [sealed] (its 16-byte tag at the end) with AES-GCM; a [GeneralSecurityException] when the key, [aad] or a byte does not fit. */
fun openAesGcm(key: ByteArray, nonce: ByteArray, aad: ByteArray, sealed: ByteArray): ByteArray {
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
    cipher.updateAAD(aad)
    return cipher.doFinal(sealed)
}
