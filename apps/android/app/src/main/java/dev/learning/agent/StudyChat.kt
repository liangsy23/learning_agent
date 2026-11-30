package dev.learning.agent

import android.media.MediaPlayer
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject

data class Citation(
    val recording: String,
    val milliseconds: Long,
    val course: String,
    val quote: String,
    val material: String?,
    val chapter: String,
)

data class ChatMessage(
    val role: String,
    val text: String,
    val citations: List<Citation> = emptyList(),
) {
    companion object {
        fun from(row: JSONObject): ChatMessage {
            val refs = row.getJSONArray("sources")
            return ChatMessage(
                row.getString("role"),
                row.getString("text"),
                List(refs.length()) { i ->
                    val ref = refs.getJSONObject(i)
                    Citation(
                        ref.getString("recording_id"),
                        ref.getLong("start_ms"),
                        ref.getString("course"),
                        ref.getString("quote"),
                        if (ref.isNull("material_id")) null else ref.getString("material_id"),
                        ref.optString("chapter"),
                    )
                },
            )
        }
    }
}

@Composable
fun StudyChat(client: Client, back: () -> Unit, download: (Asset) -> Unit) {
    var draft by remember { mutableStateOf("") }
    var editing by remember { mutableStateOf(false) }
    var pref by remember { mutableStateOf("") }
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    DisposableEffect(player) {
        val active = player
        onDispose { active?.release() }
    }
    val list = rememberLazyListState()
    LaunchedEffect(client.messages.size) {
        if (client.messages.isNotEmpty()) list.scrollToItem(client.messages.lastIndex)
    }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row {
            TextButton(onClick = back) { Text("返回课堂") }
            TextButton(onClick = client::loadChat, enabled = !client.busy) { Text("刷新对话") }
            TextButton(
                onClick = {
                    pref = client.preference
                    editing = true
                },
                enabled = client.chatLoaded && !client.busy,
            ) {
                Text("学习偏好")
            }
        }
        Text("学习助手", style = MaterialTheme.typography.titleLarge)
        LazyColumn(state = list, modifier = Modifier.weight(1f)) {
            items(client.messages) { msg ->
                Text(
                    if (msg.role == "user") "我" else "学习助手",
                    style = MaterialTheme.typography.labelLarge,
                )
                Text(msg.text, modifier = Modifier.padding(bottom = 8.dp))
                msg.citations.forEachIndexed { i, ref ->
                    Text("出处 ${i+1} · ${ref.course} · ${ref.milliseconds/1000} 秒")
                    Text(ref.quote)
                    TextButton(onClick = { player = client.playCitation(ref) }) { Text("播放课堂原声") }
                    val asset = client.files.find { it.id == ref.material }
                    if (asset != null)
                        TextButton(onClick = { download(asset) }) {
                            Text(ref.chapter.ifBlank { "保存课件" })
                        }
                }
            }
            if (client.partial.isNotEmpty()) item { Text(client.partial) }
        }
        if (player != null) TextButton(onClick = { player = null }) { Text("停止播放") }
        if (client.busy) LinearProgressIndicator()
        if (client.notice.isNotBlank()) Text(client.notice)
        OutlinedTextField(
            draft,
            { if (it.length <= 4000) draft = it },
            label = { Text("向学习助手提问") },
            maxLines = 3,
        )
        Button(
            onClick = {
                client.ask(draft.trim())
                draft = ""
            },
            enabled = client.chatLoaded && !client.busy && draft.isNotBlank(),
        ) {
            Text("发送")
        }
    }
    if (editing)
        AlertDialog(
            onDismissRequest = { editing = false },
            title = { Text("学习偏好") },
            text = {
                OutlinedTextField(
                    pref,
                    { if (it.length <= 1200) pref = it },
                    label = { Text("你希望助手怎样讲解？") },
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        client.savePreference(pref)
                        editing = false
                    }
                ) {
                    Text("保存偏好")
                }
            },
            dismissButton = { TextButton(onClick = { editing = false }) { Text("返回") } },
        )
}
