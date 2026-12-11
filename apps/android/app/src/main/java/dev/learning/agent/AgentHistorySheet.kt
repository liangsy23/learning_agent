package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal val agentModes = linkedMapOf("chat" to "对话", "deep_solve" to "深入解题", "mastery_path" to "引导学习", "deep_question" to "练习", "deep_research" to "研究", "visualize" to "可视化")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AgentHistorySheet(client: Client) {
    val scope = rememberCoroutineScope()
    var importing by remember { mutableStateOf(false) }
    var engine by remember { mutableStateOf("deeptutor") }
    var sources by remember { mutableStateOf(emptyList<JSONObject>()) }
    var source by remember { mutableStateOf("") }
    var rows by remember { mutableStateOf(emptyList<JSONObject>()) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var archived by remember { mutableStateOf(false) }
    var offset by remember { mutableStateOf(0) }
    fun load(more: Boolean = false) { scope.launch {
        busy = true; error = ""
        try {
            if (importing) {
                sources = client.agentGet("native/sources", mapOf("engine" to engine)).objects()
                if (sources.none { it.getString("id") == source }) source = sources.firstOrNull()?.getString("id").orEmpty()
                val nextOffset = if (more) offset + 100 else 0
                val next = client.agentGet("native/sessions", mapOf("engine" to engine, "source_id" to source, "offset" to nextOffset.toString())).objects()
                rows = if (more) rows + next else next; offset = nextOffset
            } else rows = client.agentGet("conversations", mapOf("archived" to archived.toString())).objects()
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { error = e.localizedMessage ?: "无法读取对话" }
        finally { busy = false }
    } }
    fun action(task: suspend () -> Unit) { scope.launch { busy = true;error = "";try { task() }
        catch (e: CancellationException) { throw e } catch (e: Exception) { error = e.localizedMessage ?: "操作失败" } finally { busy = false } } }
    LaunchedEffect(importing, engine, source, archived) { load() }
    ModalBottomSheet(onDismissRequest = { client.chatHistoryOpen = false }) {
        Column(Modifier.fillMaxWidth().padding(20.dp).heightIn(max = 640.dp)) {
            Text(if (importing) "导入原程序对话" else "对话记录", style = MaterialTheme.typography.titleLarge)
            if (!importing) {
                TextButton(onClick = { action { client.chooseConversation(); client.chatHistoryOpen = false } }, enabled = !busy && !client.chatSubmitting) { Text("新建对话") }
                Row(horizontalArrangement=Arrangement.spacedBy(6.dp)) {
                    FilterChip(selected=!archived, onClick={archived=false}, enabled=!busy, label={Text("最近")})
                    FilterChip(selected=archived, onClick={archived=true}, enabled=!busy, label={Text("已归档")})
                    TextButton(onClick={importing=true}, enabled=!busy){Text("导入对话")}
                }
            } else {
                TextButton(onClick={importing=false},enabled=!busy){Text("返回对话记录")}
                Row { TextButton(onClick = { engine = "deeptutor";source = "" }, enabled = !busy) { Text("DeepTutor") }; TextButton(onClick = { engine = "qwenpaw";source = "" }, enabled = !busy) { Text("QwenPaw") } }
                if (sources.size > 1) Row { sources.forEach { s -> TextButton(onClick = { source = s.getString("id") }, enabled = !busy) { Text(s.optString("title")) } } }
            }
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            LazyColumn(Modifier.weight(1f, fill = false)) {
                items(rows, key = { it.getString("id") }) { row -> Row(Modifier.fillMaxWidth()) {
                    TextButton(onClick = { action {
                        val id = if (importing) (client.apiCall("agent/native/import", "POST", JSONObject().put("engine", engine).put("source_id", source).put("native_id", row.getString("id")).put("id", UUID.randomUUID().toString())) as JSONObject).getString("id") else row.getString("id")
                        client.chooseConversation(id); client.chatHistoryOpen = false
                    } }, enabled = !busy && (importing || !archived) && !client.chatSubmitting, modifier = Modifier.weight(1f)) { Text(row.optString("title", "未命名对话"),modifier=Modifier.fillMaxWidth()) }
                    if (!importing) TextButton(onClick = { action {
                        client.apiCall("agent/conversations/${row.getString("id")}", "PATCH", JSONObject().put("archived", !archived));load()
                    } }, enabled = !busy) { Text(if (archived) "恢复" else "归档") }
                } }
                if (rows.isEmpty() && !busy) item { Text("这里还没有可用的对话。", color = CalmMuted) }
                if (importing && engine == "deeptutor" && rows.size >= offset + 100) item { TextButton(onClick = { load(true) }, enabled = !busy) { Text("更多记录") } }
            }
            TextButton(onClick = { client.chatHistoryOpen = false }) { Text("关闭") }
        }
    }
}
