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
        val linkPath = providers.gradleProperty("erpAppLinkPath").getOrElse("/app/signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(linkPath)) { "erpAppLinkPath must be a plain path" }
        buildConfigField("String", "APP_LINK_HOST", "\"$linkHost\"")
        buildConfigField("String", "APP_LINK_PATH", "\"$linkPath\"")
        manifestPlaceholders["appLinkHost"] = linkHost
        manifestPlaceholders["appLinkPath"] = linkPath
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
    // The models are read straight from the APK: never squeezed.
    androidResources { noCompress += listOf("task", "onnx", "bin", "tflite") }
    // OpenCV and ONNX Runtime each bring the same C++ library.
    packaging { jniLibs.pickFirsts += "**/libc++_shared.so" }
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
        abortOnError = true
        warningsAsErrors = true
        // Version nags are handled by the dependency review, not by lint.
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
        // The app is for phones only (see abiFilters): no Chromebook build.
        disable += "ChromeOsAbiSupport"
        // ponytail: OpenCV 5.0.0 ships its C++ library aligned for 4 KB memory pages only (its own engine is aligned
        // for 16 KB). Phones with 16 KB pages (some Android 15 and newer) cannot load it: the face check then says it
        // could not start; nothing else breaks. Remove when OpenCV ships an aligned one (cleanup 2.48).
        disable += "Aligned16KB"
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
    // The face trial's engine, copied as it is (MD, 1 Dec 2026): OpenCV runs AuraFace and brightens a dark picture for
    // the face finder; ONNX Runtime runs Kokoro's voice. The same versions the trial ran on the Samsung; Apache-2.0 and MIT.
    implementation("org.opencv:opencv:5.0.0")
    // MiniFASNet (the photo-or-screen check) in float32 LiteRT (MD, 1 Dec 2026: "2 a"): the 1.x line, whose only
    // dependency is its own litert-api; the 2.x line pulls Play services' model delivery. Apache-2.0; OSV: none
    // (1 Dec 2026); no manifest parts, no permissions, its bundled runtime only (never the Play services one).
    implementation("com.google.ai.edge.litert:litert:1.4.2")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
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

// A release APK must hold none of the test material: the stand-ins, the made-up data, the face trial page.
// ponytail: reads class names in the dex files; needs the mapping file once shrinking renames classes.
val releaseApks = layout.buildDirectory.dir("outputs/apk/release")
tasks.register("checkReleaseContents") {
    group = "verification"
    description = "Fails when test-build material is inside the release APK."
    dependsOn("assembleRelease")
    val apks = releaseApks
    doLast {
        val apk = apks.get().asFile.listFiles { f -> f.extension == "apk" }.orEmpty().single()
        val found = ZipFile(apk).use { zip ->
            val dex = zip.entries().asSequence().filter { it.name.endsWith(".dex") }
                .joinToString("") { zip.getInputStream(it).readBytes().toString(Charsets.ISO_8859_1) }
            // Class names only (Lpackage/Name;): a real setting may be called "standIn" and is false in a real build.
            Regex("""L[\w/$]*(StandIn|Pretend|PreviewKt|FaceTestPage|FasCompare|FasSynthetic|ImageCompare|AuraCompare)[\w$]*;""").findAll(dex).map { it.value }.toSet() +
                listOf("madeUpTraces").filter { it in dex }
        }
        check(found.isEmpty()) { "Test material inside the release APK: $found" }
    }
}
