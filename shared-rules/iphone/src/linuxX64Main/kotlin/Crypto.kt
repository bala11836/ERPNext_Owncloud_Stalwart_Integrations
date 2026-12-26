package com.example.erp.core.platform

// The checking computer's side only: it has no crypto library to ask, so SHA-256 (FIPS 180-4) and HMAC (RFC 2104) stand here in plain
// Kotlin. Never part of an app: the iPhone asks Apple (`iosMain/kotlin/Crypto.kt`), Android asks Java.

private val K = (
    "428a2f98 71374491 b5c0fbcf e9b5dba5 3956c25b 59f111f1 923f82a4 ab1c5ed5 d807aa98 12835b01 243185be 550c7dc3 72be5d74 80deb1fe 9bdc06a7 c19bf174 " +
    "e49b69c1 efbe4786 0fc19dc6 240ca1cc 2de92c6f 4a7484aa 5cb0a9dc 76f988da 983e5152 a831c66d b00327c8 bf597fc7 c6e00bf3 d5a79147 06ca6351 14292967 " +
    "27b70a85 2e1b2138 4d2c6dfc 53380d13 650a7354 766a0abb 81c2c92e 92722c85 a2bfe8a1 a81a664b c24b8b70 c76c51a3 d192e819 d6990624 f40e3585 106aa070 " +
    "19a4c116 1e376c08 2748774c 34b0bcb5 391c0cb3 4ed8aa4a 5b9cca4f 682e6ff3 748f82ee 78a5636f 84c87814 8cc70208 90befffa a4506ceb bef9a3f7 c67178f2"
).split(' ').map { it.toUInt(16).toInt() }.toIntArray()

private val START = "6a09e667 bb67ae85 3c6ef372 a54ff53a 510e527f 9b05688c 1f83d9ab 5be0cd19".split(' ').map { it.toUInt(16).toInt() }

actual fun sha256(bytes: ByteArray): ByteArray {
    val whole = bytes + 0x80.toByte() + ByteArray((119 - bytes.size % 64) % 64) + ByteArray(8) { (bytes.size * 8L ushr (56 - 8 * it)).toByte() }
    val h = START.toIntArray()
    val w = IntArray(64)
    for (block in whole.indices step 64) {
        for (i in 0..15) w[i] = (0..3).fold(0) { n, k -> (n shl 8) or (whole[block + 4 * i + k].toInt() and 0xff) }
        for (i in 16..63) {
            val a = w[i - 15]
            val b = w[i - 2]
            w[i] = w[i - 16] + (a.rotateRight(7) xor a.rotateRight(18) xor (a ushr 3)) + w[i - 7] + (b.rotateRight(17) xor b.rotateRight(19) xor (b ushr 10))
        }
        val v = h.copyOf()
        for (i in 0..63) {
            val (a, b, c) = v
            val e = v[4]
            val t1 = v[7] + (e.rotateRight(6) xor e.rotateRight(11) xor e.rotateRight(25)) + ((e and v[5]) xor (e.inv() and v[6])) + K[i] + w[i]
            val t2 = (a.rotateRight(2) xor a.rotateRight(13) xor a.rotateRight(22)) + ((a and b) xor (a and c) xor (b and c))
            v.copyInto(v, 1, 0, 7)
            v[4] += t1
            v[0] = t1 + t2
        }
        for (i in h.indices) h[i] += v[i]
    }
    return ByteArray(32) { (h[it / 4] ushr (24 - 8 * (it % 4))).toByte() }
}

internal actual fun hmacSha256(key: ByteArray, bytes: ByteArray): ByteArray {
    val block = (if (key.size > 64) sha256(key) else key).copyOf(64)
    fun pad(with: Int) = ByteArray(64) { (block[it].toInt() xor with).toByte() }
    return sha256(pad(0x5c) + sha256(pad(0x36) + bytes))
}
