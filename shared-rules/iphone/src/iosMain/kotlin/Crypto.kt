@file:OptIn(ExperimentalForeignApi::class)

package com.example.erp.core.platform

import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.refTo
import platform.CoreCrypto.CCHmac
import platform.CoreCrypto.CC_SHA256
import platform.CoreCrypto.kCCHmacAlgSHA256

// Apple's own digests (CommonCrypto). Never written here: a change in this file needs a security review.

actual fun sha256(bytes: ByteArray): ByteArray = UByteArray(32).also { CC_SHA256(bytes.start(), bytes.size.toUInt(), it.refTo(0)) }.toByteArray()

internal actual fun hmacSha256(key: ByteArray, bytes: ByteArray): ByteArray =
    ByteArray(32).also { CCHmac(kCCHmacAlgSHA256, key.start(), key.size.toULong(), bytes.start(), bytes.size.toULong(), it.refTo(0)) }

/** An empty array has no first byte to point at; Apple takes no address with the length 0. */
private fun ByteArray.start() = if (isEmpty()) null else refTo(0)
