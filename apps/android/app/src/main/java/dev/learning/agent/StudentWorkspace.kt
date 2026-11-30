package dev.learning.agent

import android.media.MediaPlayer
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

private fun JSONArray.rows() = List(length()) { getJSONObject(it) }

private fun sourceInput(source: JSONObject) =
    JSONObject().apply {
        listOf("recording_id", "segment", "asset_id", "page").forEach {
            if (!source.isNull(it)) put(it, source.get(it))
        }
    }

@Composable
fun StudentWorkspace(client: Client, initial: JSONObject, back: () -> Unit) {
    val scope = rememberCoroutineScope()
    var source by remember { mutableStateOf(initial) }
    var page by remember { mutableStateOf<JSONObject?>(null) }
    var notes by remember { mutableStateOf(emptyList<JSONObject>()) }
    var activities by remember { mutableStateOf(emptyList<JSONObject>()) }
    var active by remember { mutableStateOf<JSONObject?>(null) }
    var title by remember { mutableStateOf("") }
    var content by remember { mutableStateOf("") }
    var id by remember { mutableStateOf(UUID.randomUUID().toString()) }
    var revision by remember { mutableIntStateOf(-1) }
    var reply by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    DisposableEffect(player) {
        val current = player
        onDispose { current?.release() }
    }
    val skills =
        mapOf("quiz" to "练习题", "socratic" to "苏格拉底式学习", "graph" to "知识图谱", "layers" to "三层学习法")
    suspend fun refresh() {
        notes = (client.workspace("notes") as JSONArray).rows()
        activities = (client.workspace("activities") as JSONArray).rows()
    }
    fun run(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        status = ""
        scope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = e.message ?: "连接失败"
            } finally {
                busy = false
            }
        }
    }
    fun blank() {
        revision = -1
        id = UUID.randomUUID().toString()
        title = ""
        content = ""
    }
    fun opened(n: JSONObject) {
        id = n.getString("id")
        revision = n.getInt("revision")
        title = n.getString("title")
        content = n.getString("content")
        source = n.getJSONObject("source")
    }
    fun result(n: JSONObject) {
        active = n
        reply = ""
        source = n.getJSONObject("source")
        activities = listOf(n) + activities.filter { it.getString("id") != n.getString("id") }
    }
    LaunchedEffect(Unit) { run { refresh() } }
    LaunchedEffect(source.optString("asset_id"), source.optInt("page", 1)) {
        page = null
        if (!source.isNull("asset_id"))
            try {
                page =
                    client.workspace(
                        "materials/" + source.getString("asset_id"),
                        page = source.optInt("page", 1),
                    ) as JSONObject
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = e.message ?: "读取失败"
            }
    }
    if (confirmDelete)
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("删除这篇笔记？") },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmDelete = false
                        run {
                            client.workspace("notes/" + id, "DELETE")
                            blank()
                            refresh()
                        }
                    }
                ) {
                    Text("删除")
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("取消") } },
        )
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        TextButton(onClick = back) { Text("返回") }
        Text("学习工作空间", style = MaterialTheme.typography.titleLarge)
        if (busy) LinearProgressIndicator()
        if (status.isNotBlank()) Text(status)
        Text("课程资料", style = MaterialTheme.typography.titleMedium)
        client.files
            .filter {
                it.name.substringAfterLast('.').lowercase() in
                    setOf("pdf", "ppt", "pptx", "txt", "md")
            }
            .forEach { asset ->
                TextButton(
                    enabled = !busy,
                    onClick = { source = JSONObject().put("asset_id", asset.id).put("page", 1) },
                ) {
                    Text(asset.name)
                }
            }
        if (!source.isNull("recording_id")) {
            Text(source.optString("quote"))
            TextButton(
                onClick = {
                    player =
                        client.playCitation(
                            Citation(
                                source.getString("recording_id"),
                                source.optLong("start_ms"),
                                source.optString("course"),
                                source.optString("quote"),
                                null,
                                "",
                            )
                        )
                }
            ) {
                Text("回听课堂出处")
            }
        }
        page?.let { p ->
            val current = p.getInt("page")
            val total = p.getInt("pages")
            Text(p.getString("name") + " · " + current + " / " + total)
            Row {
                TextButton(
                    enabled = current > 1,
                    onClick = { source = JSONObject(source.toString()).put("page", current - 1) },
                ) {
                    Text("上一页")
                }
                TextButton(
                    enabled = current < total,
                    onClick = { source = JSONObject(source.toString()).put("page", current + 1) },
                ) {
                    Text("下一页")
                }
            }
            var bitmap by remember(p) { mutableStateOf<android.graphics.Bitmap?>(null) }
            if (
                p.getString("name").substringAfterLast('.').lowercase() in
                    setOf("pdf", "ppt", "pptx")
            )
                TextButton(
                    enabled = !busy,
                    onClick = {
                        run { bitmap = client.originalPage(p.getString("asset_id"), current) }
                    },
                ) {
                    Text("查看原页")
                }
            bitmap?.let {
                androidx.compose.foundation.Image(
                    it.asImageBitmap(),
                    "第 ${current} 页原图",
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            var annotation by remember(p) { mutableStateOf(p.optString("annotation")) }
            OutlinedTextField(annotation, { annotation = it }, label = { Text("本页批注") })
            TextButton(
                enabled = !busy && annotation != p.optString("annotation"),
                onClick = {
                    run {
                        page =
                            client.workspace(
                                "annotation",
                                "PUT",
                                JSONObject()
                                    .put("asset_id", source.getString("asset_id"))
                                    .put("page", current)
                                    .put("version", p.getString("annotation_version"))
                                    .put("content", annotation),
                            ) as JSONObject
                        status = "批注已保存"
                    }
                },
            ) {
                Text("保存批注")
            }
            Text(p.getString("text").ifBlank { "该页没有可提取的文字" })
        }
        HorizontalDivider()
        Text("学习笔记", style = MaterialTheme.typography.titleMedium)
        Row {
            TextButton(enabled = !busy, onClick = { blank() }) { Text("新建笔记") }
            TextButton(enabled = !busy, onClick = { run { refresh() } }) { Text("刷新列表") }
        }
        notes.forEach { n ->
            TextButton(
                enabled = !busy,
                onClick = {
                    run { opened(client.workspace("notes/" + n.getString("id")) as JSONObject) }
                },
            ) {
                Text(n.getString("title"))
            }
        }
        OutlinedTextField(title, { title = it }, enabled = !busy, label = { Text("笔记标题") })
        OutlinedTextField(content, { content = it }, enabled = !busy, label = { Text("笔记正文") })
        Row {
            Button(
                enabled = !busy && title.isNotBlank(),
                onClick = {
                    run {
                        val data = JSONObject().put("title", title).put("content", content)
                        val n =
                            if (revision < 0)
                                client.workspace(
                                    "notes",
                                    "POST",
                                    data.put("id", id).put("source", sourceInput(source)),
                                )
                            else
                                client.workspace(
                                    "notes/" + id,
                                    "PUT",
                                    data.put("revision", revision),
                                )
                        opened(n as JSONObject)
                        refresh()
                        status = "笔记已保存"
                    }
                },
            ) {
                Text("保存笔记")
            }
            if (revision >= 0)
                TextButton(enabled = !busy, onClick = { confirmDelete = true }) { Text("删除笔记") }
        }
        HorizontalDivider()
        Text("学习活动", style = MaterialTheme.typography.titleMedium)
        skills.forEach { (kind, label) ->
            TextButton(
                enabled = !busy && (!source.isNull("recording_id") || page != null),
                onClick = {
                    run {
                        result(
                            client.workspace(
                                "activities",
                                "POST",
                                JSONObject()
                                    .put("id", UUID.randomUUID().toString())
                                    .put("kind", kind)
                                    .put("source", sourceInput(source)),
                            ) as JSONObject
                        )
                    }
                },
            ) {
                Text(label)
            }
        }
        activities.forEach { a ->
            TextButton(enabled = !busy, onClick = { result(a) }) {
                Text(
                    (skills[a.getString("kind")] ?: "学习活动") +
                        " · " +
                        a.getJSONObject("source").let {
                            it.optString("course", it.optString("name"))
                        }
                )
            }
        }
        active?.let { a ->
            val kind = a.getString("kind")
            val p = a.getJSONObject("product")
            val key = a.getString("id")
            Text(skills[kind].orEmpty(), style = MaterialTheme.typography.titleMedium)
            if (p.has("question")) Text(p.getString("question"))
            when (kind) {
                "quiz" -> {
                    val opts = p.getJSONArray("options")
                    for (i in 0 until opts.length()) TextButton(
                        enabled = !busy && a.isNull("answer"),
                        onClick = {
                            run {
                                result(
                                    client.workspace(
                                        "activities/" + key + "/answer",
                                        "POST",
                                        JSONObject().put("choice", i),
                                    ) as JSONObject
                                )
                            }
                        },
                    ) {
                        Text(opts.getString(i))
                    }
                    if (!a.isNull("answer"))
                        Text(
                            (if (a.getJSONObject("answer").getBoolean("correct")) "回答正确"
                            else "需要再看一遍") + " · " + p.getString("explanation")
                        )
                }
                "graph" ->
                    p.getJSONArray("edges").rows().forEach {
                        Text(
                            it.getString("start") +
                                " — " +
                                it.getString("relation") +
                                " → " +
                                it.getString("end")
                        )
                    }
                "layers" ->
                    mapOf("intuition" to "直观理解", "principle" to "概念原理", "transfer" to "迁移应用")
                        .forEach { (k, v) -> Text(v + " · " + p.getString(k)) }
                "socratic" -> {
                    val turns = a.optJSONArray("answer")?.rows().orEmpty()
                    turns.forEach {
                        Text(it.getString("text"))
                        Text(it.getString("feedback"))
                        Text(it.getString("question"))
                    }
                    if (turns.size < 10) {
                        OutlinedTextField(reply, { reply = it }, label = { Text("我的推理") })
                        Button(
                            enabled = !busy && reply.isNotBlank(),
                            onClick = {
                                run {
                                    result(
                                        client.workspace(
                                            "activities/" + key + "/reply",
                                            "POST",
                                            JSONObject().put("turn", turns.size).put("text", reply),
                                        ) as JSONObject
                                    )
                                }
                            },
                        ) {
                            Text("继续讨论")
                        }
                    }
                }
            }
        }
    }
}
