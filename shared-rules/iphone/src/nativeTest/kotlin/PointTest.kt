package com.example.erp.core.platform

import com.example.erp.core.WebAuthn
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

/** The iPhone's check that a sign-in key is a point on P-256, with fixed numbers and through the rule that uses it. */
class PointTest {
    private val p = "ffffffff00000001000000000000000000000000ffffffffffffffffffffffff"
    private val zero = "00".repeat(32)
    /** The curve's point with x = 0: a square root of b. */
    private val rootOfB = "66485c780e2f83d72433bd5d84a06bb6541c2af31dae871728bf856a174f93f4"
    private val exampleX = "60fed4ba255a9d31c961eb74c6356d68c049b8923b61fa6ce669622e60f29fb6" // RFC 6979, A.2.5
    private val exampleY = "7903fe1008b8bc99a41ae9e95628bc64f2f1b20c2d7e9f5177a3c294d4462299"

    private fun key(x: String, y: String): ECPublicKey {
        fun number(hex: String) = BigInteger(1, hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray())
        return ECPublicKey(number(x), number(y))
    }

    @Test
    fun aPointOnTheCurveIsAKey() {
        val base = key("6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296", "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5")
        for (good in listOf(key(exampleX, exampleY), base, key(zero, rootOfB))) {
            assertEquals(true, onP256(good))
            WebAuthn.coseKey(good)
        }
    }

    @Test
    fun anythingElseIsRefused() {
        val bad = mapOf(
            "off the curve by one bit" to key(exampleX, exampleY.dropLast(1) + "8"),
            "x and y changed over" to key(exampleY, exampleX),
            "no point" to key(zero, zero),
            "x is p instead of 0" to key(p, rootOfB),
            "a byte too long" to key("01$exampleX", exampleY),
            "the other number a byte too long" to key(exampleX, "01$exampleY"),
        )
        for ((what, key) in bad) {
            assertEquals(false, onP256(key), what)
            assertFailsWith<IllegalArgumentException>(what) { WebAuthn.coseKey(key) }
        }
    }
}
