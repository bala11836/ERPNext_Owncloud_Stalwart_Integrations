# The rules on the iPhone: what stands behind them

The rules name no Java class. What they need from the system (dates, exact decimals, web addresses, digests, locks) is in
the package `platform`, which exists twice with the same names:

- **Android's half**, `src/main/kotlin/com/example/erp/core/platform`: a `typealias` of the Java class, or a small function
  whose body is the Java call. On Android the same Java code runs as before.
- **The iPhone's half**, `iphone/src/commonMain/kotlin/platform`: the same answers in plain Kotlin, without a library.

No `expect class` stands between them: the iPhone's build takes the rules' own files, leaves Android's half out and puts its
own half in. A name that is missing or takes something else is a compile error there.

| Family | The iPhone's half | What holds it equal to Java |
|:--|:--|:--|
| Dates and times | our own reader, writer and calendar; the clock changes of a zone come from the phone | `JavaBesideTest`, over damaged texts, 8 zones and their clock changes from 2010 on. A server's date in a sloppy form (a year `026`) is refused, where Java takes it |
| Exact decimals | whole numbers of any length with a scale; never floating point | `JavaBesideTest`, digit for digit |
| Texts, Base64 | Kotlin's own, refusing the same damaged texts | `JavaBesideTest` |
| Web addresses | a small strict reader; an address with an IPv6 host in brackets is refused, and so is `%+a` in a form's text, where Java takes both | `JavaBesideTest` |
| Bytes, locks, random numbers | Kotlin byte arrays; one lock per object; the system's own semaphore, with its free places and who waits counted beside it; the phone's own random source | the rules' tests |
| SHA-256, HMAC | Apple's CommonCrypto | the rules' tests with their fixed answers |
| Whether a key is a point on P-256 | the curve's own sum, worked out in Kotlin over public numbers; anything else is refused | `JavaBesideTest` with Java's keys, `PointTest` with fixed points; it still needs the security review |
| Opening a face file (AES-GCM), a phone's certificate and its signature | **not built.** The call stops with an error, so nothing is taken for checked or opened | needs Apple's CryptoKit or Security, and a security review |
| A crash report's lines from an error | **not built** | comes with the iPhone app's own crash reports |

## Files that stay Android's

| File | Why |
|:--|:--|
| `hybrid/Hybrid.kt`, `hybrid/Session.kt` | the computer sign-in by QR code for phones below Android 14; it is retired with them and an iPhone never has it |
| `Seal.kt` | the lock of the safe. The iPhone gets its own, with the same byte layout, in a step with its own security review |
| `platform/*.kt` (6 files) | Android's half, see above |

## Changes in the rules for this, and for the security review

Each is the same call from another place, except where it says otherwise:

| Where | What |
|:--|:--|
| `WebAuthn` | Base64, SHA-256, the point on the curve, the certificate's key and the signature check go through `platform` |
| `SignIn`, `Signup`, `AuthFlow`, `PrivateNetwork`, `ChatConnect`, `FacePhone`, `HeldFaces`, `Attendance`, `SignedDecision`, `BackgroundSend`, `BoundaryWalk`, `DrawnFence`, `NumberReceiver`, `Spread` | digests, Base64, web addresses, signed times and random numbers go through `platform` |
| `AuthFlow.executorRedirect` | an address without a path is refused; before, Java's missing path would have stopped the app with an error |
| `Attendance`, `Trace`, `AccessWatch` | `synchronized(this) { }` instead of the annotation: the same lock |
| `Lanes` | the update's wait for the one place for big files goes through `platform` (`acquiredWithin`) |
| `ReadBack` | counts minutes with `Duration` instead of `ChronoUnit`; its times have whole seconds, where both agree |
| `FenceTimes` | writes its time through `OffsetDateTime` instead of `ZonedDateTime` |
| Lower and upper case | Kotlin's own (Java's `Locale.ROOT`) where some calls said `Locale.ENGLISH` |
| `PrivateNetwork.pinned` | a new SHA-256 for each certificate instead of using one again |

## Versions

Kotlin 2.2.10 and Gradle 9.9.2, as pinned for Android. Kotlin's own table
(<https://kotlinlang.org/docs/multiplatform/multiplatform-compatibility-guide.html>, read on 25 December 2026) lists the
multiplatform plugin 2.2.10 up to Gradle 8.14 and Xcode 16.3, so this pair is outside what JetBrains tests. A later Kotlin
is a change to the Android app too and gets its own check.
