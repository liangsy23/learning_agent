package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

/** Secondary destination shared by the menu and classroom advice notifications. */
@Composable
internal fun CalmAdvice(client: Client, back: () -> Unit, status: @Composable () -> Unit,
    read: (JSONObject) -> Unit, ask: (String) -> Unit) {
    LaunchedEffect(Unit) { client.loadAdvice() }
    CalmSecondaryPage("课堂建议", back, status, actions = { CalmIcon("refresh", "刷新课堂建议", client::loadAdvice) }) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp)) {
            if (client.busy) item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            if (client.notice.isNotBlank()) item { Text(client.notice, color = MaterialTheme.colorScheme.error) }
            if (client.adviceLoaded && client.advice.isEmpty()) item { Text("暂时没有新的课堂建议。", color = CalmMuted, modifier = Modifier.padding(vertical = 24.dp)) }
            items(client.advice, key = { it.getString("id") }) { row ->
                val course = row.optString("course")
                Column(Modifier.fillMaxWidth().padding(vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("$course · " + if (row.optString("kind") == "preview") "课前回顾" else "课后巩固", fontSize = 13.sp, color = CalmMuted)
                    LearningText(row.optString("body"))
                    Row {
                        TextButton(onClick = {
                            val src = row.optJSONObject("citation") ?: JSONObject()
                            val source = JSONObject(src.toString()).put("course", course)
                            if (!src.isNull("material_id")) source.put("asset_id", src.getString("material_id"))
                                .put("page", Regex("(\\d+)$").find(src.optString("chapter"))?.value?.toIntOrNull() ?: 1)
                            read(source)
                        }) { Text("开始学习") }
                        TextButton(onClick = { ask("请帮我进一步讲解：" + row.optString("body").take(500)) }) { Text("聊聊这个") }
                    }
                    if (row.optString("state") == "published") Row {
                        TextButton(enabled = !client.busy, onClick = { client.adviceAction(row, "seen") }) { Text("已查看") }
                        TextButton(enabled = !client.busy, onClick = { client.adviceAction(row, "ignore") }) { Text("忽略") }
                    } else Text(if (row.optString("state") == "ignored") "已忽略" else "已查看", fontSize = 13.sp, color = CalmMuted)
                }
                CalmDivider()
            }
        }
    }
}
