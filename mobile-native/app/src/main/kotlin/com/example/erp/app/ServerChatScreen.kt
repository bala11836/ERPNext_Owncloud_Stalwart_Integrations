package com.example.erp.app

import android.os.SystemClock
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.ChatGate
import java.time.LocalDateTime

/**
 * Chat against the library (P1b), for the frame: the activity's [link], started with the facts only the activity has
 * ([start]: the modules, the chat name, the lock, the offline limit). [open] gives the phone's browser a chat sign-in
 * address (false: no browser). [version] moves when a chat sign-in's return was used, so the place starts chat again.
 */
class ChatHere(val link: ChatLink, val version: Int, val start: () -> ChatGate, val open: (String) -> Boolean)

/** The chat sign-in button. */
const val SIGN_IN_TO_CHAT = "Sign in to chat"

/**
 * The Chat place with the real chat: its gate's sentence, the chat sign-in, or the chat screen. While it is in front a
 * read that failed is tried again ([ChatLink.front]); otherwise only what the library tells changes it.
 */
@Composable
fun ServerChatScreen(here: ChatHere, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings, asked: String?, onOpened: () -> Unit) {
    val link = here.link
    var tick by remember { mutableIntStateOf(0) }
    var gate by remember { mutableStateOf<ChatGate?>(null) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(here.version, tick) {
        gate = here.start()
        link.front(true) // after the start: the client is there now
    }
    DisposableEffect(link) { onDispose { link.front(false) } }
    Column(Modifier.fillMaxSize()) {
        when (val g = gate) {
            null -> Unit
            ChatGate.RUN -> {
                // Drawn again whenever the library said something changed.
                link.changes()?.collectAsState()?.value
                link.trouble()?.let { Notice(StatusKind.WARN, it, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp)) }
                link.actions(sign)?.let { actions ->
                    Box(Modifier.weight(1f)) {
                        // Phase 1 reads only: nothing is written, so the signal and who may make a task do not count yet.
                        ChatScreen(link.spaces(), LocalDateTime.now(), online = true, manager = false, people = emptyMap(), actions = actions, asked = asked, onOpened = onOpened, settings = settings)
                    }
                }
            }
            ChatGate.SIGN_IN, ChatGate.ENDED -> Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                g.sentence?.let { Notice(StatusKind.WARN, it) }
                link.signInNote?.let { Notice(StatusKind.WARN, it) }
                MainButton(SIGN_IN_TO_CHAT, {
                    busy = true
                    link.signIn(SystemClock::elapsedRealtime, here.open) {
                        busy = false
                        tick++
                    }
                }, enabled = !busy)
            }
            else -> g.sentence?.let { Notice(StatusKind.WARN, it, Modifier.padding(Look.Gap)) }
        }
    }
}
