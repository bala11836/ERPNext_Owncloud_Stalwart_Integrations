package com.example.erp.app

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The notices file the build bundles (mobile-native/THIRD-PARTY-NOTICES.md, copied by the build's copyNotices task). */
const val NOTICES_ASSET = "THIRD-PARTY-NOTICES.md"

/** The notices as paragraphs (split at blank lines), so a long file scrolls without drawing all of it at once. */
fun noticeParts(context: Context): List<String> =
    runCatching { context.assets.open(NOTICES_ASSET).bufferedReader().use { it.readText() } }.getOrNull()
        ?.split(Regex("\n[ \t]*\n"))?.map { it.trim('\n') }?.filter { it.isNotBlank() }
        ?: listOf("The notices are missing from this build. They are in THIRD-PARTY-NOTICES.md of the app's source.")

/**
 * Licences: the open-source licences and notices of everything in this app, word for word, as plain text in a fixed-width
 * font (as the licence files are written). The app's own code is AGPL-3.0-or-later; the libraries, the code ported from
 * OpenCV and the face add-on's files keep theirs. The file is 4.5 MB, so it is read and split away from the main thread (the IO dispatcher).
 */
@Composable
fun LicencesScreen() {
    val context = LocalContext.current
    val parts by produceState<List<String>?>(null) { value = withContext(Dispatchers.IO) { noticeParts(context) } }
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(Look.Gap),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item { Text("Licences", style = MaterialTheme.typography.headlineMedium, color = Look.Ink) }
        item {
            Text(
                "This app is free software (AGPL-3.0 or later). It is built with the open-source work below, each under its own licence; their notices follow, word for word.",
                Modifier.widthIn(max = 640.dp), style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
            )
        }
        val shown = parts
        if (shown == null) {
            item { Text("Loading the licences…", style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
        } else {
            items(shown) {
                Text(it, Modifier.widthIn(max = 640.dp).padding(bottom = 2.dp), style = MaterialTheme.typography.bodyMedium, fontFamily = FontFamily.Monospace, color = Look.Ink)
            }
        }
    }
}
