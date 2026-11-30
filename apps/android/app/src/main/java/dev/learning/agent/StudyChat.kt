package dev.learning.agent

import android.media.MediaPlayer
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.util.Locale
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
internal fun StudyChat(client: Client, openWorkspace: (JSONObject) -> Unit) {
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    var playbackNotice by remember { mutableStateOf("") }
    DisposableEffect(player) {
        val active = player
        onDispose { active?.release() }
    }
    val list = rememberLazyListState()
    val partialVisible = client.partial.isNotEmpty()
    LaunchedEffect(client.messages.size, partialVisible) {
        val count = client.messages.size + if (partialVisible) 1 else 0
        if (count != 0) list.scrollToItem(count - 1)
    }
    Column(Modifier.fillMaxSize().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        LazyColumn(
            state = list,
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            contentPadding = PaddingValues(vertical = 8.dp),
        ) {
            if (client.chatLoaded && client.messages.isEmpty() && !client.chatBusy) {
                item {
                    Text("想复习哪一节课？", style = MaterialTheme.typography.titleMedium)
                    Text("可以从课次、课件或课堂里的疑问开始。",
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            items(client.messages) { msg ->
                ChatBubble(msg.text, mine = msg.role == "user")
                if (msg.citations.isNotEmpty()) {
                    Column(Modifier.padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        msg.citations.forEach { ref ->
                            CitationCard(ref, play = {
                                playbackNotice = ""
                                player = client.playCitation(ref) {
                                    player = null
                                    playbackNotice = "录音播放失败，请重试。"
                                }?.apply {
                                    setOnCompletionListener { player = null }
                                }
                            }, openWorkspace)
                        }
                    }
                }
            }
            if (partialVisible) item { ChatBubble(client.partial, mine = false) }
        }
        if (player != null) TextButton(onClick = { player = null }) { Text("停止播放") }
        if (playbackNotice.isNotBlank()) Text(playbackNotice, color = MaterialTheme.colorScheme.error)
        if (client.chatBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (client.chatNotice.isNotBlank()) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    client.chatNotice,
                    Modifier.weight(1f),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall,
                )
                TextButton(onClick = client::loadChat, enabled = !client.chatBusy) { Text("刷新对话") }
            }
        }
        val suggestion = client.advice.firstOrNull { it.optString("state") == "published" }
        if (suggestion != null && !client.chatBusy && client.chatDraft.isBlank() && client.chatNotice.isBlank()) {
            SuggestionCard(suggestion) {
                client.chatDraft = "继续聊聊${suggestion.optString("course")}的这条建议：${suggestion.optString("body")}".take(4000)
            }
        }
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            OutlinedTextField(
                client.chatDraft,
                { if (it.length <= 4000) client.chatDraft = it },
                modifier = Modifier.weight(1f),
                label = { Text("向学习助手提问") },
                maxLines = 3,
            )
            Button(
                onClick = client::ask,
                enabled = client.chatLoaded && !client.chatBusy && !client.chatRunning &&
                    !client.chatNeedsRefresh && client.chatDraft.isNotBlank(),
                modifier = Modifier.padding(bottom = 2.dp),
                contentPadding = PaddingValues(horizontal = 13.dp, vertical = 8.dp),
            ) {
                Text("发送")
            }
        }
    }
}

@Composable
private fun SuggestionCard(suggestion: JSONObject, onContinue: () -> Unit) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(10.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
                Text(
                    if (suggestion.optString("kind") == "preview") "课前预习" else "课后巩固",
                    style = MaterialTheme.typography.labelLarge,
                )
                Text(
                    suggestion.optString("body"),
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            TextButton(onClick = onContinue, contentPadding = PaddingValues(horizontal = 5.dp)) { Text("接着聊") }
        }
    }
}

@Composable
private fun ChatBubble(text: String, mine: Boolean) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        Surface(
            color = if (mine) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface,
            shape = RoundedCornerShape(15.dp),
            modifier = Modifier.align(if (mine) Alignment.TopEnd else Alignment.TopStart).widthIn(max = maxWidth * .88f),
        ) {
            Text(text, modifier = Modifier.padding(horizontal = 13.dp, vertical = 10.dp))
        }
    }
}

private val pageReference = Regex("""^课件\s*·\s*(\d+)$""")

@Composable
private fun CitationCard(ref: Citation, play: () -> Unit, openWorkspace: (JSONObject) -> Unit) {
    val seconds = ref.milliseconds / 1000
    val time = String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60)
    val page = pageReference.matchEntire(ref.chapter.trim())?.groupValues?.get(1)?.toIntOrNull()?.takeIf { it > 0 }
    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(start = 10.dp, end = 10.dp, top = 6.dp)) {
            if (ref.quote.isNotBlank()) {
                Text(ref.quote, style = MaterialTheme.typography.bodySmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = play, modifier = Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 2.dp)) {
                    Text("课堂录音 · $time", maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                if (ref.material != null) TextButton(
                    onClick = {
                        val source = JSONObject().put("asset_id", ref.material)
                        if (page != null) source.put("page", page)
                        openWorkspace(source)
                    },
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(horizontal = 2.dp),
                ) {
                    Text(page?.let { "课件 · 第 $it 页" } ?: "打开课件", maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@Composable
internal fun LearningPreferences(client: Client, close: () -> Unit) {
    var pref by rememberSaveable { mutableStateOf("") }
    var loaded by rememberSaveable { mutableStateOf(false) }
    val reload: () -> Unit = {
        client.loadPreference {
            pref = it
            loaded = true
        }
    }
    LaunchedEffect(Unit) { if (!loaded) reload() }
    AlertDialog(
        onDismissRequest = close,
        title = { Text("学习偏好") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (client.preferenceBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (client.preferenceNotice.isNotBlank()) {
                    Text(client.preferenceNotice, color = MaterialTheme.colorScheme.error)
                }
                OutlinedTextField(
                    pref,
                    { if (it.length <= 1200) pref = it },
                    label = { Text("你希望助手怎样讲解？") },
                    enabled = loaded && !client.preferenceBusy,
                    minLines = 2,
                    maxLines = 5,
                )
                if (!loaded && !client.preferenceBusy) TextButton(onClick = reload) { Text("重试") }
            }
        },
        confirmButton = {
                TextButton(
                    onClick = { client.savePreference(pref, close) },
                    enabled = loaded && !client.preferenceBusy,
                ) {
                    Text("保存偏好")
                }
        },
        dismissButton = { TextButton(onClick = close) { Text("返回") } },
    )
}
