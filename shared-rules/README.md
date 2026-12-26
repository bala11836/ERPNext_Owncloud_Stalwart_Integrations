# Shared rules

## Purpose

What the phone app decides, without a screen and without a phone: money, days, attendance, approvals, what waits and is sent
again, what a server's answer means. Android and the iPhone read the same files, so both decide alike.

This module uses no other module. Neither phone app uses anything of the other one (`tests/test_phone_modules.py`).

That test also refuses the names `java.` and `javax.` in the rules outside Android's own part (`platform`, `hybrid`, `Seal.kt`),
and Android's names everywhere: a change that adds `java.time` to a rule, for example, fails the check and goes through
`platform` instead. This is part of the proposal in `docs/decisions.md`, for the owner to decide.

## Contents

| Path | What |
|:--|:--|
| `src/main` | the rules, and Android's half of the package `platform` |
| `src/test` | their tests |
| `build.gradle.kts` | the module as Android reads it: `mobile-native/settings.gradle.kts` takes this folder in as `:core` |
| `iphone` | a build of its own: the same rules with the iPhone's half of `platform`, for `iosArm64` and `iosSimulatorArm64` |
| `docs/iphone-map.md` | what stands behind the rules on each phone, what stays Android's, what is not built yet |

## Requirements

JDK 17 and Gradle 9.9.2, Kotlin 2.2.10. The iPhone's tests need a Mac with Xcode; a Linux computer compiles for the iPhone
but cannot link or run it.

## Reuse

The rules need nothing but Kotlin's standard library. Android: include the folder as a module. iPhone: see `iphone`.
Another system: write its half of `platform`; the compiler names what is missing.

## Configuration

None. No server address, key or name of a person or company belongs here.

## Tests

- With the Android app: `gradle -p mobile-native :core:test`.
- For the iPhone: `gradle -p shared-rules/iphone jvmTest iosSimulatorArm64Test` on a Mac, as `.github/workflows/ios.yml`
  does. Without a Mac: `linuxX64Test` runs the same tests with the same compiler on Linux, and `compileKotlinIosArm64`
  compiles for the iPhone.
- `jvmTest` lays the iPhone's half beside Java's own classes (`JavaBesideTest`).

The rules' tests are written with JUnit and Java's dates. For the iPhone `iphone/src/nativeTest` puts small test-only classes
with those names in their place, so the tests are not written twice. A test that needs Java itself (threads, keys, files,
stack traces) stands in a file `*JvmTest.kt`, or in `AndroidJavaTest`, `CrashReportTest`, `SealTest` or `hybrid`, and does
not run for the iPhone.

`iphone/gradle/verification-metadata.xml` holds the checksum of every file Gradle downloads, the Kotlin/Native compiler with
them. That compiler fetches some tools of its own (LLVM among them) from JetBrains' server; Gradle does not check those.

## Licenses

Our own code, AGPL-3.0-or-later like the repository. In an app: Kotlin's standard library 2.2.10 (Apache-2.0); on the iPhone
also the Kotlin/Native runtime (Apache-2.0, with parts under other free licences; their texts are in the folder `licenses`
of the compiler and must go with every iPhone app that is given to anybody). For tests only: JUnit 4.13.2 (EPL-1.0).

## AI-assisted development

Written with Claude under the maintainers' direction and reviewed before it is merged.
