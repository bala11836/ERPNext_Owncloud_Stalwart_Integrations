pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "erp-mobile-native"
include(":core", ":app")
// The rules both phones share stand in a folder of their own (shared-rules/README.md); here they keep the name `:core`.
project(":core").projectDir = file("../shared-rules")
