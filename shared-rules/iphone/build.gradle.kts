import org.jetbrains.kotlin.gradle.dsl.JvmTarget
import org.jetbrains.kotlin.gradle.targets.native.tasks.KotlinNativeTest

plugins {
    // The same Kotlin as the Android build (../../mobile-native/build.gradle.kts), so both read the rules by one language version.
    kotlin("multiplatform") version "2.2.10"
}

kotlin {
    // Only for the test that lays the iPhone's half beside Java's own classes (JavaBesideTest).
    jvm { compilerOptions { jvmTarget.set(JvmTarget.JVM_17) } }
    // The stand-in: the same compiler and memory as on the iPhone, on a computer without a Mac. Never part of an app.
    linuxX64()
    iosArm64()
    iosSimulatorArm64()

    sourceSets {
        // The rules and what Kotlin's JVM half gives them on Android. The JVM target holds only the iPhone's half of `platform`.
        nativeMain {
            kotlin.srcDir("../src/main/kotlin")
            // Android's half of `platform`, and what stays Android's alone (README.md says why).
            kotlin.exclude(
                "com/example/erp/core/platform/**",
                "com/example/erp/core/hybrid/**",
                "com/example/erp/core/Seal.kt",
            )
        }
        nativeTest {
            kotlin.srcDir("../src/test/kotlin")
            // Tests of the files above, of Java itself, or that need Java's keys and files (README.md lists what does not run).
            kotlin.exclude(
                "**/*JvmTest.kt",
                "com/example/erp/core/hybrid/**",
                "com/example/erp/core/SealTest.kt",
                "com/example/erp/core/AndroidJavaTest.kt",
                "com/example/erp/core/CrashReportTest.kt",
            )
        }
        jvmTest.dependencies { implementation("junit:junit:4.13.2") }
    }
}
