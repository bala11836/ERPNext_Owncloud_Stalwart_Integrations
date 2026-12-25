package com.example.erp.core.platform

import java.nio.ByteBuffer
import java.nio.ByteOrder

// Reading and writing kept bytes: the one place in the rules that names `java.io` and `java.nio` (docs/kmp-core-map.md).
// An iPhone's half must write the same bytes: numbers with the highest byte first, `writeUTF` with its two-byte length.

typealias ByteArrayOutputStream = java.io.ByteArrayOutputStream
typealias ByteArrayInputStream = java.io.ByteArrayInputStream
typealias DataOutputStream = java.io.DataOutputStream
typealias DataInputStream = java.io.DataInputStream

/** Also thrown when the bytes end too soon. */
typealias IOException = java.io.IOException

/** The float32 numbers in [bytes], 4 bytes each, the lowest byte first (as the server sends face templates). */
fun littleEndianFloats(bytes: ByteArray): FloatArray =
    FloatArray(bytes.size / 4).also { ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(it) }

/** Writes [floats] into [bytes] (4 bytes each), the reverse of [littleEndianFloats]. */
fun putLittleEndian(floats: FloatArray, bytes: ByteArray) {
    ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().put(floats)
}
