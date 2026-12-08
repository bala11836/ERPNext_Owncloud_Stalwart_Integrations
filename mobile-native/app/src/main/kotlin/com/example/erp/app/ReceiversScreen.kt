package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import com.example.erp.core.AdminLists
import com.example.erp.core.Format
import com.example.erp.core.NumberCheck
import com.example.erp.core.ReceiverRow
import java.time.LocalDateTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private fun details(row: ReceiverRow): String {
    val now = LocalDateTime.now()
    return listOfNotNull(
        AdminLists.numberEnding(row.number),
        AdminLists.batteryWords(row),
        row.lastHeard?.let { "Last check-in: ${Format.dateTime(it, now)}" } ?: "No check-in yet",
        row.lastUsedAt?.let { "Last used for a check: ${Format.dateTime(it, now)}" },
    ).joinToString("\n")
}

/**
 * Admin: number-check receivers (AD6), read only: each receiver phone, on or off, its state, battery and last
 * check-in; only the number's last four digits. "Send the test message" for one that waits for it opens the messaging
 * app with the text ready (the admin presses Send there), then the list is read again. Adding or removing a receiver
 * stays on the computer (MD-2).
 */
@Composable
fun ReceiversScreen(server: ServerAdminLists, onLeave: () -> Unit) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.receivers() }
    // The receiver whose test message is being asked for; the answer of the last one in words.
    var asking by remember { mutableStateOf<String?>(null) }
    var answer by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var opened by remember { mutableStateOf(false) }
    val again: () -> Unit = { answer = null; opened = false; version++ }

    fun test(row: ReceiverRow) {
        if (asking != null) return
        asking = row.name
        answer = null
        scope.launch {
            try {
                val (message, problem) = withContext(Dispatchers.IO) { server.testMessage(row.name) }
                answer = when {
                    message == null -> StatusKind.BAD to (problem ?: NumberCheck.BAD_NUMBER)
                    server.openSms(message.to, message.text) -> {
                        opened = true
                        StatusKind.INFO to "Your messaging app opens with the text ready. Press Send there, then come back and read the list again."
                    }
                    else -> StatusKind.BAD to NumberCheck.NO_MESSAGING
                }
            } finally {
                asking = null
            }
        }
    }

    AdminPage(onLeave, "Number-check receivers") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the receivers.")
            read.value == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                val list = read.value
                Notice(if (AdminLists.header(list) == AdminLists.NOBODY_CAN_VERIFY) StatusKind.WARN else StatusKind.OK, AdminLists.header(list))
                Text("Phones that receive the text messages of number checks. Add or remove them on a computer.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                answer?.let { (kind, words) -> Notice(kind, words) }
                if (opened) MainButton("Read again", again)
                for (row in list.items) {
                    val (tone, words) = AdminLists.stateWords(row)
                    RowCard(R.drawable.ic_phone, row.person, details(row), pill = adminTone(tone) to words)
                    if (AdminLists.canTest(row) && read.problem == null) {
                        if (asking == row.name) Status(StatusKind.WAIT, "Asking for the test message.")
                        else OutlineButton("Send the test message to ${row.person}", { test(row) })
                    }
                }
            }
        }
    }
}
