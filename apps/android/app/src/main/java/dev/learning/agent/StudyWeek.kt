package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

/** No separate notebook to maintain. The list is rebuilt from live, owned activities. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun StudyWeek(
    client: Client, open: (JSONObject) -> Unit, anchor: String? = null, ask: StudyQuestion = client::askStudy,
    back: (() -> Unit)? = null,
) {
    var show by remember(anchor) { mutableStateOf(back != null) }
    var week by remember { mutableStateOf<JSONObject?>(null) }
    var flagged by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var attempt by remember { mutableStateOf<JSONObject?>(null) }
    var revision by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    val query = anchor?.let { "anchor" to it }
    val list = remember(week) { week?.optJSONArray("records")?.objects().orEmpty() }
    val marks = list.filter { it.optString("flag") != "clear" }
    LaunchedEffect(show, anchor, revision, attempt == null) {
        if (!show || attempt != null) return@LaunchedEffect
        week = null
        error = ""
        try {
            week = client.apiCall("agent/study-week", query = query) as JSONObject
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { error = (e as? ApiRequestRejected)?.message ?: "练习记录读取失败，请重试。" }
    }
    fun exit() {
        show = false; attempt = null; flagged = false; week = null; loading = ""; revision++
        back?.invoke()
    }
    fun inspect(row: JSONObject) {
        if (loading.isNotEmpty()) return
        val key = row.getString("id")
        val ticket = revision
        loading = key
        error = ""
        scope.launch {
            try {
                val result = client.apiCall("agent/study-week/$key", query = query) as JSONObject
                if (ticket == revision) attempt = result
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                if (ticket == revision) error = (e as? ApiRequestRejected)?.message ?: "没能打开这份练习，请重试。"
            } finally { if (ticket == revision) loading = "" }
        }
    }
    if (!show) {
        FilledTonalButton(onClick = { show = true }, enabled = !client.chatBusy && !client.chatWaiting) {
            Text("查看近 7 天的练习 →")
        }
        return
    }
    ModalBottomSheet(onDismissRequest = ::exit, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Color.White) {
        Column(Modifier.fillMaxWidth().imePadding().padding(horizontal = 16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(if (attempt == null) "近 7 天的练习" else "查看练习", fontSize = 19.sp,
                    fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                CalmIcon("close", "关闭练习记录") { exit() }
            }
            val current = attempt
            if (current != null) {
                Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 22.dp)) {
                    TextButton(onClick = { week = null; attempt = null }) { Text("‹ 返回记录") }
                    StudySheet(client, current, open = { exit(); open(it) }, ask = { t, h -> exit(); ask(t, h) })
                }
            } else {
                if (back != null) TextButton(onClick = ::exit) { Text("‹ 接着学") }
                if (error.isNotBlank()) Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(error, fontSize = 14.sp, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                    TextButton(onClick = { revision++ }) { Text("刷新") }
                }
                if (week == null && error.isBlank()) Text("在核对记录…", color = CalmMuted)
                LazyColumn(Modifier.fillMaxWidth().weight(1f, fill = false), contentPadding = PaddingValues(bottom = 22.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    item {
                        val text = week?.optString("summary").orEmpty()
                        Text(text.substringAfter("\n\n", text).replace("\n\n", " "),
                            lineHeight = 24.sp, fontSize = 15.sp, color = Color(0xFF435875))
                        if (list.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            FilterChip(selected = !flagged, onClick = { flagged = false },
                                label = { Text("全部 " + list.size) })
                            FilterChip(selected = flagged, onClick = { flagged = true },
                                label = { Text("有说明 " + marks.size) })
                        }
                        if (flagged && marks.isEmpty()) Text("还没有加过说明，也可以照常练习。", color = CalmMuted)
                    }
                    items(if (flagged) marks else list, key = { it.getString("id") }) { row ->
                        Surface(onClick = { inspect(row) }, enabled = loading.isBlank(),
                            color = Color.White, shape = RoundedCornerShape(15.dp),
                            border = BorderStroke(1.dp, Color(0xFFDDE5F2))) {
                            Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    val name = listOfNotNull(row.optionalText("course") ?: "自主练习", row.optionalText("term"))
                                    Text(name.joinToString(" · "), fontSize = 13.sp, color = CalmMuted,
                                        modifier = Modifier.weight(1f))
                                    Text(row.getString("date"), fontSize = 13.sp, color = CalmMuted)
                                }
                                Text(row.getString("title"), fontSize = 15.sp, lineHeight = 23.sp, fontWeight = FontWeight.Medium)
                                row.optionalText("location")?.let { Text(it, fontSize = 13.sp, color = CalmMuted) }
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    val suffix = if (row.optBoolean("changed")) " · 后来已选对" else ""
                                    Text(row.getString("status") + suffix, fontSize = 13.sp, color = CalmBlue,
                                        modifier = Modifier.weight(1f))
                                    Text(when {
                                        loading == row.getString("id") -> "核对中…"
                                        row.getString("kind") == "quiz" -> "回看原答 ›"
                                        else -> "继续 ›"
                                    }, fontSize = 13.sp, color = CalmMuted)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
