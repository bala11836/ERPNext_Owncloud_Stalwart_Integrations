package com.example.erp.core

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * The rules module is tested on the PC's Java, but runs on the phone's: parts of Java that newer PCs have and
 * Android does not compile and pass here, then crash on the phone. `LocalDate.EPOCH` did exactly that on the
 * Samsung (30 November 2026), and Android lint does not look at this module. So the rules' own code may not use
 * the parts below (each is missing from Android at the app's lowest version, Android 9).
 */
class AndroidJavaTest {
    private val missingOnAndroid = listOf(
        "LocalDate.EPOCH", "LocalTime.toEpochSecond", ".datesUntil(", "LocalDate.ofInstant", "LocalTime.ofInstant",
        ".toMinutesPart(", ".toHoursPart(", ".toSecondsPart(", ".toDaysPart(", ".toMillisPart(", "Duration.dividedBy(",
        "List.of(", "Set.of(", "Map.of(", "Map.entry(", "Optional.isEmpty", ".orElseThrow()", "String.lines",
        "Objects.requireNonNullElse", "Math.absExact", "Stream.toList",
        "InputStream.transferTo", "Files.readString", "Files.writeString", "Path.of(",
    )

    @Test
    fun theRulesUseOnlyPartsOfJavaThatAndroidHas() {
        val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }.toList()
        val found = sources.flatMap { file ->
            file.readLines().mapIndexedNotNull { i, line ->
                val code = line.substringBefore("//")
                missingOnAndroid.firstOrNull { it in code }?.let { "${file.name}:${i + 1} uses $it" }
            }
        }
        assertEquals("rules files were read", true, sources.size > 5)
        assertEquals(emptyList<String>(), found)
    }
}
