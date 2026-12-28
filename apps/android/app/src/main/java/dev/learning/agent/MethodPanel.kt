package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

@Composable
internal fun MethodPanel(client: Client) {
    val mode = client.mode
    val current = client.teaching
    var history by remember(client.conversationId, mode) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(mode.label + (current?.let { " · 第 " + (it.step + 1) + " 轮" } ?: ""),
                Modifier.weight(1f), color = CalmBlue, fontSize = 14.sp)
            if (current != null) TextButton(onClick = { history = true },
                enabled = !client.chatBusy && !client.chatNeedsRefresh && !client.chatWaiting) {
                Text(if (current.step > 1) "对照与续学" else "继续上次")
            }
            CalmIcon("close", "返回普通对话") { client.chooseMode(LearningMode.Auto) }
        }
        val error = client.methodError
        val hint = when {
            error != null -> error
            mode.engine == "deeptutor" && (client.chatAttachmentIds.isNotEmpty() || client.chatContext != null) ->
                "这项工具只读取可提取的文字。需要查看原图时请切回普通对话。"
            mode == LearningMode.Research -> "先拟定提纲，你可以调整范围，再开始后台研究。"
            else -> null
        }
        if (hint != null) Text(hint, fontSize = 13.sp, lineHeight = 18.sp,
            color = if (error != null) MaterialTheme.colorScheme.error else CalmMuted)
    }
    if (history && current != null) TeachingHistory(client, mode, current) { history = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TeachingHistory(client: Client, mode: LearningMode, current: TeachingSession, close: () -> Unit) {
    var sessions by remember { mutableStateOf(emptyList<TeachingSession>()) }
    var status by remember { mutableStateOf("正在查找这段对话中的讨论…") }
    LaunchedEffect(client.conversationId, mode) {
        try {
            val data = client.apiCall("workspace/methods", extraQuery = mapOf(
                "conversation_id" to client.conversationId, "method" to current.kind)) as JSONObject
            sessions = data.getJSONArray("items").objects().map { saved ->
                TeachingSession(current.kind, saved.getString("id"), saved.getJSONObject("state").getInt("step"),
                    saved.optString("first"), saved.optString("latest"))
            }
            status = if (sessions.isEmpty()) "这段对话还没有讨论记录。" else ""
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { status = "暂时无法读取讨论记录，当前输入已保留。" }
    }
    ModalBottomSheet(onDismissRequest = close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 22.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(mode.label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                TextButton(onClick = { client.chooseMode(mode); close() }) { Text("换个话题") }
            }
            val comparison = sessions.firstOrNull { it.id == current.id && it.step > current.step } ?: current
            if (comparison.first.isNotBlank()) {
                Text("我的第一轮", color = CalmBlue)
                Text(comparison.first)
                if (comparison.step > 1) {
                    Text("我的第 " + comparison.step + " 轮", color = CalmBlue)
                    Text(comparison.latest)
                }
                HorizontalDivider()
            }
            if (status.isNotEmpty()) Text(status, color = CalmMuted)
            sessions.forEach { entry ->
                OutlinedButton(modifier = Modifier.fillMaxWidth(), onClick = {
                    client.chooseMode(mode, entry); close()
                }) {
                    Text("接着第 " + entry.step + " 轮继续 · " + entry.first,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun BackgroundResearch(client: Client, run: JSONObject) {
    val scope = rememberCoroutineScope()
    val state = run.optString("state")
    var open by remember(state) { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember(state) { mutableStateOf("") }
    var previous by remember { mutableStateOf<Pair<String, String>?>(null) }
    fun command(kind: String, text: String = "", answers: JSONArray = JSONArray()) {
        if (busy) return
        val signature = JSONArray().put(kind).put(text).put(answers).toString()
        val id = previous?.takeIf { it.first == signature }?.second ?: UUID.randomUUID().toString()
        previous = signature to id
        busy = true
        error = ""
        scope.launch {
            try {
                client.apiCall("agent/runs/" + run.getString("id") + "/" + kind, "POST",
                    JSONObject().put("id", id).put("text", text).put("answers", answers))
                open = false
                client.refreshIdleChat()
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { error = "研究操作暂未确认，请重试。" }
            finally { busy = false }
        }
    }
    val status = when (state) {
        "queued" -> "排队中"
        "waiting_input" -> "等待补充"
        "recovering" -> "正在恢复"
        "cancelling" -> "正在停止"
        else -> "进行中，可继续对话"
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("后台研究 · " + status, Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite }, fontSize = 13.sp)
        if (state == "waiting_input") TextButton(onClick = { open = true }, enabled = !busy) { Text("补充") }
        TextButton(onClick = { command("cancel") }, enabled = !busy && state != "cancelling") { Text("停止研究") }
    }
    if (error.isNotEmpty() && !open) Text(error, color = MaterialTheme.colorScheme.error)
    if (open) ModalBottomSheet(onDismissRequest = { open = false }) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(18.dp)) {
            Text("补充研究范围", style = MaterialTheme.typography.titleMedium)
            ClarificationFields(run, busy, separate = true) { text, answers -> command("reply", text, answers) }
            if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
        }
    }
}
