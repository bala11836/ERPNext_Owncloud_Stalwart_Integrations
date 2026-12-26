// The shared rules (../src) for the iPhone: a small build of its own, so the Android build does not change by one byte.
pluginManagement {
    repositories {
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositories { mavenCentral() }
}
rootProject.name = "erp-ios-core"
