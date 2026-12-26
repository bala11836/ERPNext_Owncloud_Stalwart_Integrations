package com.example.erp.core.platform

import com.example.erp.core.Class
import kotlin.reflect.KClass

/** `X::class.java` for the tests in this package, as `Kotlin.kt` has it for the others. */
val <T : Any> KClass<T>.java: Class<T> get() = Class(this)
