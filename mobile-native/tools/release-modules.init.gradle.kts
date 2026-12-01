// Prints every module of the app's release runtime classpath (for tools/notices.py):
//   gradle -I tools/release-modules.init.gradle.kts :app:printReleaseModules -Dout=modules.txt --no-configuration-cache
allprojects {
    if (path == ":app") afterEvaluate {
        tasks.register("printReleaseModules") {
            val conf = configurations.getByName("releaseRuntimeClasspath")
            doLast {
                val out = conf.incoming.resolutionResult.allComponents.mapNotNull { it.id as? org.gradle.api.artifacts.component.ModuleComponentIdentifier }
                    .map { "${it.group}:${it.module}:${it.version}" }.sorted()
                file(System.getProperty("out")).writeText(out.joinToString("\n"))
            }
        }
    }
}
