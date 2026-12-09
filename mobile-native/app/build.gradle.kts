import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.ZipFile

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The face models (the face add-on: AuraFace, MiniFASNet, the strangers, the ICT face, Kokoro's voice and its
// dictionaries) are never in this repository: a field test build takes them from a folder on the building PC
// (erpFaceModels=... in the user's own gradle.properties; MD, 1 Dec 2026, question 1 of the port plan). Such a build is
// for 64-bit phones only, as the face trial is (question 5). Without it the regular app is built: no recognition model,
// no voice files, and the face screens say the add-on is not on the phone.
val faceModels: String = providers.gradleProperty("erpFaceModels").getOrElse("")
// A folder that is not there (a shared folder offline) must stop the build, never give a build without the models.
require(faceModels.isEmpty() || listOf("auraface_glintr100.onnx", "MiniFASNetV2_float32.tflite", "MiniFASNetV1SE_float32.tflite").all { file("$faceModels/$it").isFile }) {
    "erpFaceModels names a folder without the face models: $faceModels"
}

/** Copies mobile-native/THIRD-PARTY-NOTICES.md into a generated assets folder: the app shows it under More → Licences. */
abstract class CopyNotices : DefaultTask() {
    @get:InputFile
    abstract val notices: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun copy() {
        val dir = outputDir.get().asFile
        dir.deleteRecursively()
        dir.mkdirs()
        notices.get().asFile.copyTo(File(dir, "THIRD-PARTY-NOTICES.md"))
    }
}

val copyNotices = tasks.register<CopyNotices>("copyNotices") {
    notices.set(rootProject.file("THIRD-PARTY-NOTICES.md"))
    outputDir.set(layout.buildDirectory.dir("generated/notices"))
}
androidComponents { onVariants { variant -> variant.sources.assets?.addGeneratedSourceDirectory(copyNotices, CopyNotices::outputDir) } }

android {
    namespace = "com.example.erp.app"
    compileSdk = 37
    defaultConfig {
        // Neutral default; a deployment sets its own ID in its private gradle.properties (erpAppId=...).
        applicationId = providers.gradleProperty("erpAppId").getOrElse("com.example.erp.next")
        minSdk = 28 // Android 9
        // Phones only (64-bit and older 32-bit ones): the face finder's engine is about 15 MB for each kind, and no
        // phone runs the computer kinds (x86); the screen tests run on the computer without it.
        ndk { abiFilters += if (faceModels.isEmpty()) setOf("arm64-v8a", "armeabi-v7a") else setOf("arm64-v8a") }
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        // The one server this build talks to. Set privately (erpServer=... in the user's own gradle.properties),
        // never in this repository. Empty: the build reaches no server.
        val server = providers.gradleProperty("erpServer").getOrElse("")
        require(server.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:\\d{1,5})?").matches(server)) { "erpServer must be https, a host and nothing else" }
        buildConfigField("String", "SERVER", "\"$server\"")
        // Sign-in: the server's public client ID for this app, and the https App Link through which the browser
        // hands the person back (its host and path, as registered on the server for that client). Set privately like
        // the server address (erpClientId, erpAppLinkHost, erpAppLinkPath), never in this repository. Without a
        // client ID the build signs in nowhere. The link's host is the server's own unless set otherwise.
        val client = providers.gradleProperty("erpClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(client)) { "erpClientId holds a character that does not belong in it" }
        buildConfigField("String", "CLIENT_ID", "\"$client\"")
        val linkHost = providers.gradleProperty("erpAppLinkHost").getOrElse(server.removePrefix("https://").substringBefore(":").ifEmpty { "app.invalid" })
        require(Regex("[a-z0-9]([a-z0-9.-]*[a-z0-9])?").matches(linkHost)) { "erpAppLinkHost must be a host name in small letters and nothing else" }
        // The return path is `/signed-in` (sir, #225, 1 Dec 2026, contract 64089e43b406: `/app/signed-in` is refused once
        // the test site runs that deploy). The App Link filter in the manifest takes the same value (appLinkPath).
        val linkPath = providers.gradleProperty("erpAppLinkPath").getOrElse("/signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(linkPath)) { "erpAppLinkPath must be a plain path" }
        buildConfigField("String", "APP_LINK_HOST", "\"$linkHost\"")
        buildConfigField("String", "APP_LINK_PATH", "\"$linkPath\"")
        // The chat sign-in's return (sir, C2, 6 Dec 2026): an https App Link on the same host, path `/chat-signed-in` by
        // default; no private scheme in any build. The manifest's filter takes the same value (chatLinkPath).
        val chatLinkPath = providers.gradleProperty("erpChatLinkPath").getOrElse("/chat-signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(chatLinkPath) && chatLinkPath != linkPath) { "erpChatLinkPath must be a plain path of its own" }
        buildConfigField("String", "CHAT_LINK_PATH", "\"$chatLinkPath\"")
        // The chat server, the chat sign-in service (its issuer) and this app's public client ID there. Set privately
        // (erpChatServer, erpChatIssuer, erpChatClientId), never in this repository. Any of them empty: chat stays shut
        // (the Chat place says "Open this on the web for now.").
        for ((field, property) in listOf("CHAT_SERVER" to "erpChatServer", "CHAT_ISSUER" to "erpChatIssuer")) {
            val value = providers.gradleProperty(property).getOrElse("")
            require(value.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:\\d{1,5})?(/[A-Za-z0-9._~/-]*)?").matches(value)) { "$property must be https, a host and at most a plain path" }
            buildConfigField("String", field, "\"$value\"")
        }
        val chatClient = providers.gradleProperty("erpChatClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(chatClient)) { "erpChatClientId holds a character that does not belong in it" }
        buildConfigField("String", "CHAT_CLIENT_ID", "\"$chatClient\"")
        // The app's own sign-in key (P82): the one relying party its keys are for, this deployment's sign-in host. Set
        // privately (erpSignInHost), never in this repository. Empty: no sign-in key is made or used.
        val signInHost = providers.gradleProperty("erpSignInHost").getOrElse("")
        // The same rule as the relying-party check (core WebAuthn.rpIdOk): labels of 1 to 63 small letters, digits and
        // hyphens, no hyphen at either end, at least one dot, a letter in the last label, at most 253 characters.
        require(signInHost.length <= 253 && Regex("(([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+(?=[a-z0-9-]*[a-z])[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)?").matches(signInHost)) {
            "erpSignInHost must be empty or the sign-in host name in small letters, and nothing else"
        }
        buildConfigField("String", "SIGN_IN_HOST", "\"$signInHost\"")
        manifestPlaceholders["appLinkHost"] = linkHost
        manifestPlaceholders["appLinkPath"] = linkPath
        manifestPlaceholders["chatLinkPath"] = chatLinkPath
        // Mail (b61; plan #226): the mail sign-in's return, an https App Link on the same host, `/mail-signed-in` by
        // default; the webmail's own client at the sign-in service (erpMailClientId) and the JMAP session address
        // (erpMailSession), both set privately, never in this repository. Either empty: Mail says "Open this on the web for now."
        val mailLinkPath = providers.gradleProperty("erpMailLinkPath").getOrElse("/mail-signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(mailLinkPath) && mailLinkPath != linkPath && mailLinkPath != chatLinkPath) { "erpMailLinkPath must be a plain path of its own" }
        buildConfigField("String", "MAIL_LINK_PATH", "\"$mailLinkPath\"")
        manifestPlaceholders["mailLinkPath"] = mailLinkPath
        val mailClient = providers.gradleProperty("erpMailClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(mailClient)) { "erpMailClientId holds a character that does not belong in it" }
        buildConfigField("String", "MAIL_CLIENT_ID", "\"$mailClient\"")
        val mailSession = providers.gradleProperty("erpMailSession").getOrElse("")
        require(mailSession.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?").matches(mailSession)) { "erpMailSession must be https, a host and at most a plain path" }
        buildConfigField("String", "MAIL_SESSION", "\"$mailSession\"")
        // Alerts: the four values Google's messaging needs to know this app. Set privately like the server address
        // (erpAlertsApp, erpAlertsKey, erpAlertsProject, erpAlertsSender), never in this repository; there is no
        // settings file in the project and no build plug-in for it. Empty: the build receives no alerts.
        for ((field, property) in listOf("ALERTS_APP" to "erpAlertsApp", "ALERTS_KEY" to "erpAlertsKey", "ALERTS_PROJECT" to "erpAlertsProject", "ALERTS_SENDER" to "erpAlertsSender")) {
            val value = providers.gradleProperty(property).getOrElse("")
            require(Regex("[A-Za-z0-9:_.-]*").matches(value)) { "$property holds a character that does not belong in it" }
            buildConfigField("String", field, "\"$value\"")
        }
    }
    buildTypes {
        // The real build. The test material lives in src/debug and is not in it (production plan, piece 1).
        // ponytail: signed with the debug key until the owner's release key exists (P137; cleanup 2.12); no shrinking yet.
        release { signingConfig = signingConfigs.getByName("debug") }
    }
    if (faceModels.isNotEmpty()) sourceSets["main"].assets.srcDir(faceModels)
    // Chat's library is for 64-bit ARM only (plan, Q4: 32-bit phones are left out first; core ChatConnect.ABI): its
    // 32-bit part (35 MB) is not packed, so a 32-bit phone has no chat engine and its Chat place says so.
    packaging { jniLibs { excludes += setOf("lib/armeabi-v7a/libmatrix_sdk_ffi.so", "lib/armeabi-v7a/libjnidispatch.so") } }
    // The models are read straight from the APK: never squeezed.
    androidResources { noCompress += listOf("task", "onnx", "bin", "tflite") }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        // Screen tests run on the computer (Robolectric), with the app's real resources.
        unitTests {
            isIncludeAndroidResources = true
            // The face rules' test reads the strangers from the models folder; without it the test is skipped, and says so.
            all { it.systemProperty("erpFaceModels", faceModels) }
        }
    }
    lint {
        // One narrow exception, for the test builds' OpenCV only (lint.xml); the 16 KB check stays on for the rest.
        lintConfig = file("lint.xml")
        abortOnError = true
        warningsAsErrors = true
        // Version nags are handled by the dependency review, not by lint.
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
        // The app is for phones only (see abiFilters): no Chromebook build.
        disable += "ChromeOsAbiSupport"
    }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.09.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material3:material3-adaptive-navigation-suite")
    implementation("androidx.activity:activity-compose:1.12.4")
    implementation("androidx.biometric:biometric:1.1.0")
    // Alerts when the app is closed. The messaging part only: no analytics, no crash reports, no advertising ID.
    implementation("com.google.firebase:firebase-messaging:26.0.2")
    // The in-app camera and the face finder for good photos (face plan, piece F-1): the same versions the face trial
    // ran on the Samsung; Apache-2.0; OSV: no advisories (30 Nov 2026). The recognition models come with the face
    // add-on (erpFaceModels), never in this repository. MediaPipe sends usage statistics to Google with no switch
    // (tasks-core 1.2.3's TaskRunner): blocked in the manifest and the network security config (MD, 30 Nov 2026).
    implementation("androidx.camera:camera-camera2:1.5.3")
    implementation("androidx.camera:camera-lifecycle:1.5.3")
    implementation("androidx.camera:camera-view:1.5.3")
    implementation("com.google.mediapipe:tasks-vision:1.2.3")
    // ONNX Runtime runs AuraFace and Kokoro's voice; the same version the trial ran on the Samsung; MIT.
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
    // OpenCV is out of the app (MD, 1 Dec 2026: "1 a"): every step it did is in Kotlin, proven equal first
    // (FaceImageTest). Test builds keep it, only for the comparison page that runs the old steps beside the new ones on a
    // phone; a release has none (checkReleaseContents).
    debugImplementation("org.opencv:opencv:5.0.0")
    // MiniFASNet (the photo-or-screen check) in float32 LiteRT (MD, 1 Dec 2026: "2 a"): the 1.x line, whose only
    // dependency is its own litert-api; the 2.x line pulls Play services' model delivery. Apache-2.0; OSV: none
    // (1 Dec 2026); no manifest parts, no permissions, its bundled runtime only (never the Play services one).
    implementation("com.google.ai.edge.litert:litert:1.4.2")
    // The own QR route's code reader (P82; MD, 5 Dec 2026: ZXing on the app's own CameraX, cleanup 2.66 (a)): ZXing's
    // core only, read for QR codes only. Apache-2.0; no dependencies (its POM names only JUnit, for its own tests);
    // OSV and GitHub advisories: none (5 Dec 2026). Never ZXing's Android wrapper, ML Kit or Play services.
    implementation("com.google.zxing:core:3.5.4")
    // Chat (MD, 8 Dec 2026: 26.11.17 now, with the uniffi workaround, cleanup row 2.85): matrix-rust-sdk's Kotlin
    // bindings, Apache-2.0, with JNA 5.18.1 (taken under Apache-2.0). Vetted in the chat library vetting plan (V1-V8;
    // SHA-256 in verification-metadata.xml). Only MatrixChat.kt may use it (a repository test), every call there
    // through `held`. Its own TLS trusts only the four bundled roots (ChatTrust); Sentry is never given a DSN.
    implementation("org.matrix.rustcomponents:sdk-android:26.11.17")
    // MediaPipe brings older helpers with known advisories: the fixed versions are used instead (MD, 30 Nov 2026;
    // OSV: none for these). protobuf-javalite 4.26.1 (GHSA-735f-pc8j-v9w8), guava 27.0.1 (GHSA-5mg8-w23w-74h3,
    // GHSA-7g45-4rm6-3mm3, GHSA-xxph-c9ww-hj94).
    constraints {
        implementation("com.google.protobuf:protobuf-javalite:4.28.2") { because("GHSA-735f-pc8j-v9w8 is fixed in 4.28.2") }
        implementation("com.google.guava:guava:33.7.2-android") { because("GHSA-xxph-c9ww-hj94 is fixed in 33.7.2") }
        // The fingerprint library brings fragment 1.2.5, whose FragmentActivity refuses the request codes of the
        // Activity Result API: every permission question crashed the app (camera, location; Samsung, 30 Nov 2026).
        implementation("androidx.fragment:fragment:1.8.9") { because("fragment 1.3+ accepts the Activity Result API's request codes") }
    }
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

// A release APK must hold none of the test material: the stand-ins, the made-up data, the face trial page, the
// comparison page and OpenCV; and its 64-bit libraries must suit 16 KB memory pages.
// ponytail: reads class names in the dex files; needs the mapping file once shrinking renames classes.
val releaseApks = layout.buildDirectory.dir("outputs/apk/release")

/** Where each entry's data starts in a zip file, read from its central directory; null for a compressed entry. */
fun storedOffsets(file: File): Map<String, Long?> {
    val bytes = file.readBytes()
    val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
    val end = (bytes.size - 22 downTo maxOf(0, bytes.size - 65557)).first { b.getInt(it) == 0x06054b50 }
    var at = b.getInt(end + 16).toLong() and 0xFFFFFFFFL
    val out = LinkedHashMap<String, Long?>()
    repeat(b.getShort(end + 10).toInt() and 0xFFFF) {
        val p = at.toInt()
        check(b.getInt(p) == 0x02014b50) { "not a zip central directory entry at $p" }
        val method = b.getShort(p + 10).toInt()
        val nameLength = b.getShort(p + 28).toInt() and 0xFFFF
        val extra = b.getShort(p + 30).toInt() and 0xFFFF
        val comment = b.getShort(p + 32).toInt() and 0xFFFF
        val local = (b.getInt(p + 42).toLong() and 0xFFFFFFFFL).toInt()
        val name = String(bytes, p + 46, nameLength, Charsets.UTF_8)
        val data = local + 30L + (b.getShort(local + 26).toInt() and 0xFFFF) + (b.getShort(local + 28).toInt() and 0xFFFF)
        out[name] = if (method == 0) data else null
        at += 46L + nameLength + extra + comment
    }
    return out
}
tasks.register("checkReleaseContents") {
    group = "verification"
    description = "Fails when test-build material or OpenCV is inside the release APK, or a 64-bit library is not 16 KB aligned."
    dependsOn("assembleRelease")
    val apks = releaseApks
    val notices = rootProject.file("THIRD-PARTY-NOTICES.md")
    val graph = configurations.named("releaseRuntimeClasspath").flatMap { it.incoming.resolutionResult.rootComponent }
    doLast {
        // Every module of the release build has its row in the notices' section 2, and no other module does: adding or
        // bumping a library stops the build until tools/notices.py has made its notices.
        val inBuild = sortedSetOf<String>()
        val seen = mutableSetOf<org.gradle.api.artifacts.component.ComponentIdentifier>()
        fun walk(c: org.gradle.api.artifacts.result.ResolvedComponentResult) {
            if (!seen.add(c.id)) return
            (c.id as? org.gradle.api.artifacts.component.ModuleComponentIdentifier)?.let { inBuild += "${it.group}:${it.module}:${it.version}" }
            c.dependencies.filterIsInstance<org.gradle.api.artifacts.result.ResolvedDependencyResult>().forEach { walk(it.selected) }
        }
        walk(graph.get())
        val section = notices.readText().substringAfter("## 2. Libraries in the app").substringBefore("## 3.")
        val inNotices = Regex("""^\| ([\w.\-]+:[\w.\-]+) \| ([^ |]+) \|""", RegexOption.MULTILINE).findAll(section)
            .map { "${it.groupValues[1]}:${it.groupValues[2]}" }.toSortedSet()
        check(inBuild == inNotices) { "THIRD-PARTY-NOTICES.md is not the release build's: not in the notices ${inBuild - inNotices}, not in the build ${inNotices - inBuild}; run tools/notices.py" }
        val apk = apks.get().asFile.listFiles { f -> f.extension == "apk" }.orEmpty().single()
        val found = ZipFile(apk).use { zip ->
            val dex = zip.entries().asSequence().filter { it.name.endsWith(".dex") }
                .joinToString("") { zip.getInputStream(it).readBytes().toString(Charsets.ISO_8859_1) }
            // Class names only (Lpackage/Name;): a real setting may be called "standIn" and is false in a real build.
            Regex("""L[\w/$]*(StandIn|Pretend|PreviewKt|FaceTestPage|FasCompare|FasSynthetic|ImageCompare|AuraCompare)[\w$]*;""").findAll(dex).map { it.value }.toSet() +
                listOf("madeUpTraces", "Lorg/opencv/").filter { it in dex }
        }
        check(found.isEmpty()) { "Test material inside the release APK: $found" }
        // The licences the app shows (More → Licences) are inside, and are the repository's file as it is.
        ZipFile(apk).use { zip ->
            val entry = zip.getEntry("assets/THIRD-PARTY-NOTICES.md") ?: error("The open-source notices are not inside the release APK")
            check(zip.getInputStream(entry).readBytes().contentEquals(notices.readBytes())) { "The notices inside the release APK are not the repository's" }
        }
        // OpenCV only in test builds (its comparison page), and every 64-bit engine aligned for 16 KB memory pages: each
        // loadable segment of each arm64 library starts on a 16 KB boundary (ELF p_align), as Android 15+ phones need.
        ZipFile(apk).use { zip ->
            val libs = zip.entries().asSequence().filter { it.name.startsWith("lib/") && it.name.endsWith(".so") }.toList()
            check(libs.none { "opencv" in it.name }) { "OpenCV inside the release APK: ${libs.filter { "opencv" in it.name }.map { it.name }}" }
            val unaligned = libs.filter { it.name.startsWith("lib/arm64-v8a/") }.filter { entry ->
                val b = ByteBuffer.wrap(zip.getInputStream(entry).readBytes()).order(ByteOrder.LITTLE_ENDIAN)
                // An ELF file of 64 bits, little-endian, or it is refused as unaligned.
                if (b.capacity() < 64 || b.getInt(0) != 0x464c457f || b.get(4).toInt() != 2 || b.get(5).toInt() != 1) return@filter true
                val phoff = b.getLong(0x20).toInt()
                val size = b.getShort(0x36).toInt()
                (0 until b.getShort(0x38).toInt()).any { i -> b.getInt(phoff + i * size) == 1 && b.getLong(phoff + i * size + 0x30) < 16384 }
            }.map { it.name }
            check(unaligned.isEmpty()) { "Libraries not aligned for 16 KB pages: $unaligned" }
            // Each library stored (not compressed) at a 16 KB boundary of the APK, so the phone maps it in place.
            val misplaced = storedOffsets(apk).filter { (name, at) -> name.startsWith("lib/") && name.endsWith(".so") && (at == null || at % 16384 != 0L) }.keys
            check(misplaced.isEmpty()) { "Libraries not stored at a 16 KB boundary: $misplaced" }
        }
    }
}
