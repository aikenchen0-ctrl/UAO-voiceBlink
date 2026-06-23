plugins {
    id("com.android.application") version "8.7.3" apply false
    id("com.chaquo.python") version "17.0.0" apply false
}

val twinkleSourceDir = providers.gradleProperty("twinkleSourceDir")
    .orElse(providers.provider {
        val localProperties = file("local.properties")
        if (!localProperties.exists()) {
            return@provider file("../twinkle").absolutePath
        }
        val match = localProperties.readLines()
            .firstOrNull { it.startsWith("twinkle.source.dir=") }
            ?.substringAfter("=")
            ?.replace("\\:", ":")
            ?.replace("\\\\", "\\")
        match ?: file("../twinkle").absolutePath
    })

val pythonExecutable = providers.gradleProperty("pythonExecutable")
    .orElse(providers.provider { "python" })

tasks.register<Exec>("syncCoreFromTwinkle") {
    group = "twinkle"
    description = "Copy the core Python algorithm files from the source twinkle project."
    workingDir = rootDir
    environment("PYTHONDONTWRITEBYTECODE", "1")
    commandLine(
        pythonExecutable.get(),
        file("tools/sync_core.py").absolutePath,
        twinkleSourceDir.get(),
    )
}

tasks.register<Exec>("verifyCoreSync") {
    group = "twinkle"
    description = "Verify Android core Python algorithm files are byte-identical to twinkle."
    workingDir = rootDir
    environment("PYTHONDONTWRITEBYTECODE", "1")
    dependsOn("syncCoreFromTwinkle")
    commandLine(
        pythonExecutable.get(),
        file("tools/verify_core_sync.py").absolutePath,
        twinkleSourceDir.get(),
    )
}

subprojects {
    tasks.matching { it.name == "preBuild" }.configureEach {
        dependsOn(rootProject.tasks.named("verifyCoreSync"))
    }
}
