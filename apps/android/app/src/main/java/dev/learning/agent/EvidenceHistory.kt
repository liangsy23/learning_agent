package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

internal val helpOptions = listOf("unknown" to "未标明", "none" to "独立完成",
    "hint" to "看过提示", "solution" to "看过解答", "guess" to "猜测")
private val changes = listOf("hint:before" to "提交前看过提示", "hint:after" to "提交后才看提示",
    "solution:before" to "提交前看过解答", "solution:after" to "提交后才看解答",
    "guess" to "当时是猜的", "disputed" to "题目存疑", "clear" to "撤销补充说明")

internal fun evidenceState(value: String) = when(value) {
    "independent" -> "独立作答"
    "assisted" -> "受过帮助"
    "guess" -> "猜测"
    "withdrawn" -> "已撤回"
    "partial" -> "部分正确"
    "disputed" -> "存疑"
    else -> "帮助未标明"
}

internal fun JSONObject.workDate(): String =
    DateFormat.getDateInstance(DateFormat.SHORT).format(Date(getLong("answered_at_ms")))

internal fun JSONObject.hasLocation() = !optBoolean("unavailable") && !optBoolean("changed") &&
    listOf("asset_id", "note_id", "recording_id").any { optionalText(it) != null }

internal fun recordPath(id: String) = "assistant/evidence/$id"

@Composable
internal fun OriginalWork(client: Client, item: JSONObject, open: (JSONObject) -> Unit,
                          changed: (() -> Unit)? = null) {
    val scope = rememberCoroutineScope()
    var edit by remember(item) { mutableStateOf("") }
    var error by remember(item) { mutableStateOf("") }
    var busy by remember(item) { mutableStateOf(false) }
    var hidden by remember(item) { mutableStateOf(false) }
    val path = recordPath(item.getString("id"))
    fun act(change: JSONObject? = null) {
        if (busy) return
        busy = true
        error = ""
        scope.launch {
            try {
                if (change == null) {
                    val current = client.apiCall(path) as JSONObject
                    val source = current.getJSONObject("source")
                    if (source.hasLocation()) open(source) else error = "原页已失效。"
                } else {
                    client.apiCall(path, "PATCH", change.put("revision", item.getInt("revision")))
                    hidden = true
                    changed?.invoke()
                }
            } catch (e: CancellationException) { throw e }
            catch (e: ApiRequestRejected) {
                if (e.status in listOf(401,403,404,409)) hidden = true
                error = e.message ?: "原答已变化，请刷新。"
            } catch (_: Exception) { error = "没有收到回执，可以重试。" }
            finally { busy = false }
        }
    }
    if (error.isNotBlank()) Text(error, color=MaterialTheme.colorScheme.error)
    if (hidden) return
    val withdrawn = item.optString("state") == "withdrawn"
    val source = item.getJSONObject("source")
    val pinned = item.optBoolean("pinned")
    Column(Modifier.fillMaxWidth().testTag("old-answer"), verticalArrangement=Arrangement.spacedBy(6.dp)) {
        Text(listOfNotNull(item.optionalText("term"), item.optionalText("course"), item.workDate(),
            evidenceState(item.optString("state"))).joinToString(" · "), color=CalmMuted)
        Text(item.getString("question"))
        val result = if (item.isNull("correct")) "部分正确" else if (item.getBoolean("correct")) "正确" else "答错"
        Text("我的原答 · " + item.optString("answer") + " · " + result, fontWeight=FontWeight.Medium)
        item.optionalText("reason")?.let { Text("当时的思路 · $it") }
        item.optionalText("feedback")?.let { Text("当时的反馈 · $it",color=CalmMuted) }
        item.optJSONObject("correction")?.let { correction ->
            val kind = correction.optString("kind")
            val timing = correction.optString("timing")
            val label = changes.find { it.first == "$kind:$timing" || it.first == kind }?.second
            if (kind != "clear" && label != null) Text("已补充说明 · $label")
        }
        if (!withdrawn && source.hasLocation()) {
            TextButton(enabled=!busy, onClick={act()}) {
                Text("回看原页" + (source.optionalText("page")?.let { " · 第 $it 页" } ?: ""))
            }
        }
        if (changed != null) {
            if (!withdrawn) {
                if (source.has("asset_id")) TextButton(enabled=!busy, onClick={act(JSONObject().put("pinned", !pinned))}) {
                    Text(if (pinned) "取消收藏" else "收藏关键图")
                }
                ReviewPicker("更正作答说明", edit, changes, !busy) { edit = it }
                if (edit.isNotBlank()) Button(enabled=!busy, onClick={
                    act(JSONObject().put("kind",edit.substringBefore(':')).put("timing",edit.substringAfter(':',"unknown")))
                }) { Text("保存说明") }
            }
            TextButton(enabled=!busy, onClick={
                act(JSONObject().put("kind",if (withdrawn) "clear" else "withdraw"))
            }) { Text(if (withdrawn) "恢复使用" else "撤回这条证据") }
        }
    }
}

@Composable
internal fun EvidenceHistory(client: Client, open: (JSONObject) -> Unit, changed: () -> Unit) {
    val scope = rememberCoroutineScope()
    var history by remember { mutableStateOf<JSONObject?>(null) }
    var offset by remember { mutableIntStateOf(0) }
    var pinned by remember { mutableStateOf(false) }
    var expanded by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val limit = 8
    fun load(start: Int = offset, saved: Boolean = pinned, toggle: Boolean? = null) {
        if (busy) return
        busy = true
        error = ""
        selected = ""
        scope.launch {
            try {
                if (toggle != null) {
                    client.apiCall("assistant/evidence/settings","PUT",JSONObject().put("enabled", toggle))
                    changed()
                }
                history = client.apiCall("assistant/evidence", extraQuery=mapOf("offset" to start.toString(),
                    "limit" to limit.toString(), "pinned" to saved.toString())) as JSONObject
                offset = start
                pinned = saved
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { history=null; error="暂时无法读取个人历史。" }
            finally { busy=false }
        }
    }
    LaunchedEffect(client.account) { load() }
    Text("学习证据", fontWeight=FontWeight.Medium)
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (error.isNotBlank()) {
        Text(error,color=MaterialTheme.colorScheme.error)
        TextButton(onClick={load()}) { Text("重新读取记录") }
    }
    val data=history ?: return
    if (!data.optBoolean("available")) { Text("此服务未开放跨课历史。",color=CalmMuted); return }
    val enabled=data.optBoolean("enabled")
    TextButton(enabled=!busy,onClick={load(0,false,!enabled)}) {
        Text(if(enabled) "关闭个人历史" else "开启个人历史")
    }
    if (!enabled) { Text("个人历史已关闭，原答仍会保留。"); return }
    if (data.optBoolean("restricted")) { Text("考核期间先独立完成，结束后再看原答。"); return }
    OutlinedButton(onClick={expanded=!expanded},modifier=Modifier.testTag("work-history")) {
        Text(if(expanded) "收起学习证据" else "查看原答与关键图")
    }
    if (!expanded) return
    Text("收藏和说明不会改动原答。只有可核对的独立作答支持跳过。",color=CalmMuted)
    TextButton(enabled=!busy,onClick={load(0,!pinned)}) { Text(if(pinned) "查看全部记录" else "只看收藏") }
    val items=data.getJSONArray("items").objects()
    if(items.isEmpty()) Text(if(pinned) "还没有收藏。" else "还没有可核对的作答。")
    items.forEach { item ->
        val id=item.getString("id")
        CalmDivider()
        TextButton(enabled=!busy,onClick={selected=if(selected==id) "" else id}) {
            Text((if(item.optBoolean("pinned")) "★ " else "") + item.workDate()+" · "+
                item.getString("label")+" · "+evidenceState(item.optString("state")))
        }
        if(selected==id) key(id,item.optInt("revision")) {
            OriginalWork(client,item,open) { changed();load() }
        }
    }
    Row {
        if(offset>0) TextButton(enabled=!busy,onClick={load((offset-limit).coerceAtLeast(0))}) {Text("上一页")}
        TextButton(enabled=!busy,onClick={load()}) {Text("刷新记录")}
        if(offset+limit<data.optInt("total")) TextButton(enabled=!busy,onClick={load(offset+limit)}) {Text("下一页")}
    }
}
