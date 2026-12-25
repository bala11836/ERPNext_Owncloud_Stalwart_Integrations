# `core` and the iPhone: what still belongs to the JVM

`core` holds the app's rules in plain Kotlin. An iPhone app can share them only when they name nothing that exists only
on the Java virtual machine. This page says what does, and what replaces it. Count it again at any time:

    python mobile-native/tools/kmp_core_map.py --table

The script leaves out comments and texts, and fails when a file names an `android.*` class. Today none does.

## How it is moved

What belongs to the JVM goes to the package `core/platform`, one file per family. A type keeps its name there as a
`typealias` of the Java class, and a call that Kotlin cannot share (a Java `static`, a `getInstance`) becomes a small
function whose body is that same Java call. So on Android the same Java code runs, the app keeps passing Java's own dates
and decimals to the rules, and no rule names a Java class. In a multiplatform module those files become the Android half
(`actual typealias`, `actual fun`), and the iPhone gets a second half behind the same names.

What an alias does **not** solve yet: the rules call members of the aliased types (`day.year`, `at.plusSeconds(...)`,
`amount.signum()`). An `expect class` must list each member used, and Kotlin does not accept a Java getter as an `actual`
property, so `year`, `nano`, `hour` and the comparison signs (`<`, `in a..b`, `sortedBy`) need small `expect` extensions.
Only a real multiplatform compile proves that part. It is step 7 below.

## The families

Files that named each family before the move (one file can name several):

| Family | Files | What the rules use it for | The iPhone's half | Risk |
|:--|--:|:--|:--|:--|
| `java.time` | 44 | server times, days, waiting times, the date forms shown | the same functions over `kotlinx-datetime`; the shown forms from our own month table | medium: how strictly a text is read, clock changes, the months' names |
| `java.math` | 18 | money, leave days, distances as exact decimals | a small exact decimal of our own on whole numbers, or one over `NSDecimalNumber`; never floating point | high: scale, `HALF_UP` and `stripTrailingZeros` must match digit for digit, and `NSDecimalNumber` holds 38 digits at most |
| `java.util` | 25 | Base64, lower case, locks, random numbers, one UUID | Kotlin's own `Base64`, `lowercase()` and `Uuid`; a lock of the iPhone | low; Base64 must refuse the same damaged texts |
| `java.net` | 8 | taking web addresses apart, `%20` forms | a small strict reader of our own, tested with the same cases | high: sign-in and the private network decide by host, so a more lenient reader would be a hole. Never `NSURL` as it is |
| `java.io`, `java.nio` | 6 | the kept faces' byte format, numbers as bytes, one text decoder | Kotlin byte arrays | low: the byte formats have tests |
| `java.security`, `javax.crypto` | 14 | SHA-256, equal-time comparison, HMAC, AES-GCM, P-256 | the iPhone's own crypto library through a thin layer; keys in its secure chip | high, locked: a security review for each step |

Kotlin's own library has a JVM half too, and it needs no import, so an import list alone looks better than it is. The
script counts these names as a second measure: `synchronized`, `Math`, `Character`, `String.format`, `Charsets`,
`toBigDecimal`, `javaClass` and a few more.

## Is a date library needed?

`kotlinx-datetime` is Apache-2.0, which `deployment/licence-policy.json` lists as suitable. It is not added now. On
Android it would only wrap `java.time` in its own types, every screen that hands a date to the rules would have to convert
it, and nothing would get better there. It belongs in the iPhone's half, together with its entry in the notices and the
checksums.

## Files that stay on the JVM side

| File | Why it is not moved |
|:--|:--|
| `hybrid/Hybrid.kt`, `hybrid/Session.kt` | the computer sign-in by QR code for phones below Android 14; it is retired with them and an iPhone never has it |
| `Seal.kt` | the safe's lock, already one small file with two functions, so it is the seam itself. The iPhone gets its own `Seal` with the same byte layout |
| `WebAuthn.kt` | the sign-in key's bytes and the check of an Android key certificate. The bytes can be shared later; splitting the file is a sign-in change with its own review |

## Where it stands

Steps 1 to 6 are done. Of 85 rule files, 24 named no `java.*` class before and 81 do now; the other 4 are the files above
that stay. By the stricter count (also no name of Kotlin's JVM half) it was 15 and is 52. Neither number says that a file
compiles for the iPhone: step 7 does.

Four places do not make the very same Java call as before. The answers are the same, and `PlatformTest` or the rules' own
tests hold them:

- `ReadBack` counts minutes with `Duration` instead of `ChronoUnit`. Its times have whole seconds, where both agree.
- `FenceTimes` writes its time through `OffsetDateTime` instead of `ZonedDateTime`, as the outbox does.
- Lower and upper case use Kotlin's own functions (Java's `Locale.ROOT`) where some calls said `Locale.ENGLISH`, and one
  decimal number is written with `ENGLISH` where it said `ROOT`.
- `PrivateNetwork.pinned` makes a new SHA-256 for each certificate instead of using one again.

## For the security review

These functions of the locked areas now call `platform` instead of Java directly. Each was a move of the call and nothing else, apart from the one SHA-256 per certificate named above:

| Where | Functions | Now goes through |
|:--|:--|:--|
| `SignIn` | `secret`, `challenge`, `enc` (used by `form`), `same`, `checkReturn`, `serverTimeMs` | `base64Url`, `sha256`, `asciiBytes`, `formEncoded`, `formDecoded`, `sameBytes`, `parseOffsetTimeMs` |
| `Signup` | `installId`, `invitation`, `instant`, `cueLifeMs` | `base64Url`, `formDecoded`, `parseInstant`, `millisBetween` |
| `AuthFlow` | `executor`, `decode` | `formEncoded`, `fromBase64Url` |
| `PrivateNetwork` | `pinOk`, `pinned` | `fromBase64`, `base64`, `sha256` |
| `ChatConnect` | `ChatTrust.sha256`, `ChatSession.sealed` and `parse`, `query`, `same` | `sha256Hex`, `base64Url`, `fromBase64Url`, `formDecoded`, `sameBytes` |
| `FacePhone` | `hkdf`, `open`, `bytes`, `aad`, `registerArgs`, `template` | `hkdfSha256`, `openAesGcm`, `fromBase64`, `base64`, `littleEndianFloats` |
| `HeldFaces` | `encode`, `decode`, `word` | `putLittleEndian`, `littleEndianFloats` |
| `Attendance` | `photoSha256`, `signed`, `signatureInput`, `signedFields`, `Cue.random` | `fromBase64`, `sha256Hex`, `base64Url`, `fromBase64Url` |
| `SignedDecision` | `digest`, `signedAt`, `document`, `header` | `sha256Hex`, `isoWithOffset`, `base64Url` |
| `BackgroundSend`, `BoundaryWalk`, `DrawnFence`, `NumberReceiver` | what each signs, and its Base64 | `base64Url`, `base64`, `fromBase64` |
| `Spread` | its random numbers | `secureDoubles` |

The safe (`Seal`), the sign-in key (`WebAuthn`), the QR route (`hybrid`) and the lock's rules (`Lock`) were not touched.

## What the plugin switch needs

Step 7 cannot be done with today's versions. The table on
<https://kotlinlang.org/docs/multiplatform/multiplatform-compatibility-guide.html> (read on 25 December 2026) says:

| Kotlin (its multiplatform plugin) | Gradle | Android plugin | Xcode |
|:--|:--|:--|:--|
| 2.2.0 to 2.2.10 | 7.6.3 to 8.14 | 7.3.1 to 8.10.0 | 16.3 |
| 2.4.20 to 2.4.21 | 7.6.3 to 9.7.0 | 8.5.2 to 9.3.1 | 26.4 |
| 2.5.0 | 8.14 to 9.8.1 | 8.8.2 to 9.4.1 | 27.0 |
| **this repository: 2.2.10** | **9.9.2** | **9.2.1** | `macos-15`: 16.4 by default, up to 26.3 |

- Kotlin 2.2.10's multiplatform plugin is listed for neither our Gradle nor our Android plugin, so Kotlin goes up first.
  That is a change to the Android app too: a full check and its own review. The Compose compiler plugin has the same version.
- **No Kotlin version in the table is listed for Gradle 9.9.2.** The newest one stops at 9.8.1. So either Gradle goes back
  to 9.8.1 or lower, or the newest Kotlin is tried on 9.9.2 outside the table. The page does not say what happens outside it.
- The Android plugin 9.2.1 fits Kotlin 2.4.20 and 2.5.0 only. They name Xcode 26.4 and 27.0, and the `macos-15` build
  computer has none newer than 26.3 (its list, image 20261215:
  <https://github.com/actions/runner-images/blob/main/images/macos/macos-15-arm64-Readme.md>). So today no choice fits
  every column. Whether these Kotlin versions build with Xcode 26.3 has to be tried on the build computer.
- `gradle/verification-metadata.xml` needs checksums for the new Kotlin version, its multiplatform plugin and the
  Kotlin/Native compiler that the plugin downloads. Without them the build stops, as it should.
- The switched-off iPhone job expects these tasks: `:core:compileKotlinIosArm64`, `:core:compileKotlinIosSimulatorArm64`
  and `:core:iosSimulatorArm64Test`. So the targets are named `iosArm64` and `iosSimulatorArm64`.
- `core` stays a plain JVM target beside them. It does not need the Android plugin.

## Order

1. This map.
2. Time (`platform/Time.kt`).
3. Decimals and numbers (`platform/Numbers.kt`).
4. Texts, Base64, web addresses (`platform/Text.kt`).
5. Bytes, locks and random numbers (`platform/Bytes.kt`).
6. Digests and ciphers (`platform/Crypto.kt`), listed for the security review.
7. The version changes above, on their own. Then the module becomes multiplatform with a JVM half only, all tests
   unchanged, and the `expect` declarations as above.
8. The names of Kotlin's JVM half that are left (`Character` for Unicode classes, `synchronized`, thread locals).
9. The iPhone's half, family by family, against the same tests.

## Before the move, file by file

| File | `java.*` names | Kotlin names of the JVM only |
|:--|:--|:--|
| `Access.kt` | `java.time`: LocalDateTime |  |
| `AdminConsole.kt` | `java.time`: LocalDateTime |  |
| `AdminLists.kt` | `java.time`: LocalDateTime | codePoints |
| `AdminPhone.kt` |  | decimal helpers |
| `Alerts.kt` | `java.security`: MessageDigest; `java.time`: Instant, LocalDateTime, ZoneId, ZoneOffset | format, toByteArray() |
| `ApprovalDocument.kt` | `java.math`: BigDecimal; `java.util`: Locale | Character, Integer, codePoints |
| `ApprovedDays.kt` | `java.time`: LocalDate | decimal helpers |
| `AppSettings.kt` |  | Math |
| `Attendance.kt` | `java.math`: BigDecimal; `java.security`: MessageDigest; `java.time`: DateTimeFormatter, DateTimeParseException, Duration, LocalDate, LocalDateTime; `java.util`: Base64, Locale, Random | synchronized, Math, format, Charsets, String(bytes) |
| `AuthFlow.kt` | `java.net`: URI, URISyntaxException, URLEncoder; `java.util`: Base64 | javaClass |
| `BackgroundSend.kt` | `java.util`: Base64, UUID | Charsets, String(bytes) |
| `BoundaryWalk.kt` | `java.math`: BigDecimal, RoundingMode; `java.util`: Base64 | Math, Charsets, String(bytes), decimal helpers |
| `Chat.kt` | `java.time`: LocalDate, LocalDateTime | codePoints |
| `ChatConnect.kt` | `java.net`: URI, URISyntaxException, URLDecoder; `java.security`: MessageDigest; `java.util`: Base64 | format, Charsets, String(bytes), toByteArray() |
| `Cockpit.kt` | `java.math`: BigDecimal |  |
| `ComputerChange.kt` | `java.time`: LocalDateTime |  |
| `CrashReport.kt` | `java.time`: ChronoUnit, Instant | javaClass |
| `DayWords.kt` | `java.time`: ChronoUnit, DateTimeFormatter, LocalDate, LocalDateTime, YearMonth; `java.util`: Locale |  |
| `Delegation.kt` | `java.time`: LocalDateTime |  |
| `DocLists.kt` | `java.math`: BigDecimal; `java.time`: LocalDate |  |
| `DrawnFence.kt` | `java.math`: BigDecimal, RoundingMode; `java.net`: URLDecoder; `java.time`: LocalDate; `java.util`: Base64, Locale | Math, format, Charsets, String(bytes), decimal helpers |
| `DriveFiles.kt` | `java.time`: DateTimeFormatter, DateTimeParseException, LocalDateTime, ZoneId, ZonedDateTime; `java.util`: Locale | format, codePoints |
| `Exceptions.kt` | `java.math`: BigDecimal; `java.time`: LocalDate, LocalDateTime | Character, Integer, codePoints |
| `FaceAddon.kt` |  | Math |
| `FacePhone.kt` | `java.io`: ByteArrayOutputStream; `java.nio`: ByteBuffer, ByteOrder; `java.security`: GeneralSecurityException; `java.util`: Base64; `javax.crypto`: Cipher, GCMParameterSpec, Mac, SecretKeySpec | ThreadLocal, Thread, Charsets, String(bytes), toByteArray() |
| `FacePicks.kt` | `java.util`: Locale |  |
| `FaceQueue.kt` | `java.time`: LocalDate, LocalDateTime | Math, codePoints |
| `FaceRegistration.kt` | `java.math`: BigDecimal, RoundingMode; `java.time`: LocalDate, LocalDateTime | codePoints, decimal helpers |
| `FenceTimes.kt` | `java.time`: ChronoUnit, DateTimeFormatter, DateTimeParseException, Instant, LocalDate, LocalDateTime, LocalTime, ZoneId; `java.util`: Locale | format |
| `Format.kt` | `java.time`: ChronoField, DateTimeFormatter, DateTimeFormatterBuilder, Duration, LocalDate, LocalDateTime, TemporalAccessor; `java.util`: Locale |  |
| `HeldFaces.kt` | `java.io`: ByteArrayInputStream, ByteArrayOutputStream, DataInputStream, DataOutputStream, IOException; `java.nio`: ByteBuffer, ByteOrder | Charsets, String(bytes), toByteArray() |
| `HrRead.kt` | `java.math`: BigDecimal; `java.time`: LocalDate, YearMonth | Character, Integer, Charsets, String(bytes) |
| `HrRequests.kt` | `java.math`: BigDecimal; `java.time`: LocalDate | toSortedMap |
| `HrWrites.kt` | `java.math`: BigDecimal; `java.time`: Instant, LocalDate, LocalDateTime, ZoneId | toSortedMap, decimal helpers |
| `Hybrid.kt` | `java.math`: BigInteger; `java.nio`: ByteBuffer, ByteOrder, CharacterCodingException, CodingErrorAction; `java.security`: ECGenParameterSpec, ECParameterSpec, ECPoint, ECPublicKey, ECPublicKeySpec, GeneralSecurityException, KeyFactory, KeyPair, KeyPairGenerator, MessageDigest, PrivateKey; `javax.crypto`: Cipher, GCMParameterSpec, KeyAgreement, Mac, SecretKeySpec | synchronized, format, Charsets, String(bytes), toByteArray() |
| `Session.kt` | `java.security`: GeneralSecurityException, SecureRandom | synchronized |
| `Inbox.kt` | `java.time`: LocalDateTime | Character, Integer, codePoints |
| `Jmap.kt` | `java.net`: URI, URISyntaxException, URLEncoder; `java.nio`: Charset; `java.time`: DateTimeParseException, Instant; `java.util`: Locale | Character, Integer, Charsets, String(bytes) |
| `Lanes.kt` | `java.util`: ConcurrentHashMap, Semaphore | synchronized, ThreadLocal, Thread, System, collections of the JVM |
| `Mail.kt` | `java.net`: URI; `java.time`: LocalDateTime |  |
| `Money.kt` | `java.math`: BigDecimal, RoundingMode; `java.util`: Locale |  |
| `MyHr.kt` | `java.math`: BigDecimal; `java.time`: DateTimeFormatter, LocalDate, LocalDateTime, LocalTime, YearMonth; `java.util`: Locale |  |
| `Notices.kt` | `java.time`: DateTimeParseException, LocalDate, LocalDateTime |  |
| `NumberCheck.kt` |  | codePoints |
| `NumberReceiver.kt` | `java.time`: DateTimeFormatter, Instant, ZoneOffset; `java.util`: Base64 | Math, Charsets, String(bytes), codePoints |
| `OfflineCopies.kt` | `java.security`: MessageDigest; `java.time`: LocalDateTime | format, toByteArray(), toSortedMap |
| `OtherApprovals.kt` | `java.math`: BigDecimal; `java.time`: LocalDateTime |  |
| `Outbox.kt` | `java.time`: ChronoUnit, DateTimeFormatter, Instant, LocalDate, LocalDateTime, OffsetDateTime, ZoneId |  |
| `OwnFace.kt` | `java.io`: ByteArrayOutputStream, DataInputStream, DataOutputStream, IOException | toByteArray() |
| `PhotoCheck.kt` |  | Math |
| `Presence.kt` | `java.time`: LocalDate | Character, Integer, codePoints |
| `PrivateNetwork.kt` | `java.net`: URI; `java.security`: MessageDigest; `java.util`: Base64 |  |
| `ReadBack.kt` | `java.math`: BigDecimal; `java.time`: ChronoUnit, DateTimeFormatter, LocalDateTime |  |
| `Saver.kt` |  | javaClass |
| `Seal.kt` | `java.security`: GeneralSecurityException, SecureRandom; `javax.crypto`: Cipher, GCMParameterSpec, SecretKeySpec | toByteArray() |
| `Sessions.kt` | `java.time`: DateTimeParseException, Instant, LocalDateTime, ZoneId |  |
| `SignedDecision.kt` | `java.security`: MessageDigest; `java.time`: ChronoUnit, DateTimeFormatter, Instant, OffsetDateTime, ZoneId; `java.util`: Base64 | format, Charsets, String(bytes), toSortedMap |
| `SignIn.kt` | `java.net`: URI, URISyntaxException, URLDecoder, URLEncoder; `java.security`: MessageDigest; `java.time`: DateTimeParseException, OffsetDateTime; `java.util`: Base64 | Charsets, String(bytes), toByteArray() |
| `Signup.kt` | `java.net`: URI, URISyntaxException, URLDecoder; `java.time`: DateTimeParseException, Duration, Instant; `java.util`: Base64 |  |
| `SignupCheck.kt` | `java.time`: LocalDateTime |  |
| `SpeedRecord.kt` |  | synchronized, System, javaClass |
| `Spread.kt` | `java.security`: SecureRandom; `java.time`: DateTimeFormatter, ZonedDateTime; `java.util`: ConcurrentHashMap |  |
| `Tasks.kt` | `java.security`: MessageDigest; `java.time`: ChronoUnit, DateTimeParseException, LocalDate, LocalDateTime; `java.util`: Base64 | format, toByteArray() |
| `TeamDecisions.kt` | `java.time`: LocalDateTime |  |
| `TeamOffline.kt` | `java.time`: Duration, LocalDate, LocalDateTime |  |
| `TeamRequests.kt` |  | codePoints |
| `Today.kt` | `java.time`: LocalDateTime, LocalTime |  |
| `Trace.kt` |  | synchronized, System |
| `WebAuthn.kt` | `java.io`: ByteArrayOutputStream; `java.math`: BigInteger; `java.security`: CertificateFactory, ECPublicKey, MessageDigest, Signature; `java.util`: Base64 | Character, Integer, Charsets, String(bytes), toByteArray(), codePoints, javaClass |
| `Zones.kt` | `java.math`: BigDecimal, RoundingMode; `java.time`: Instant, LocalDateTime, ZoneId | decimal helpers |
