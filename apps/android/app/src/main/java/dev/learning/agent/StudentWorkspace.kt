package dev.learning.agent

import android.media.MediaPlayer
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

private fun JSONArray.rows() = List(length()) { getJSONObject(it) }

private fun sourceInput(source: JSONObject) =
    JSONObject().apply {
        listOf("course_id", "recording_id", "segment", "asset_id", "page").forEach {
            if (!source.isNull(it)) put(it, source.get(it))
        }
    }

internal class WorkspaceDrafts {
    data class Note(
        val id: String = UUID.randomUUID().toString(),
        val revision: Int = -1,
        val title: String = "",
        val content: String = "",
    )

    data class NoteDraft(val original: Note, val title: String, val content: String, val source: JSONObject)

    data class Page(val asset: String, val number: Int)

    data class AnnotationDraft(val text: String, val version: String)

    val notes = mutableStateMapOf<String, NoteDraft>()
    val annotations = mutableStateMapOf<Page, AnnotationDraft>()

    fun clear() {
        notes.clear()
        annotations.clear()
    }
}

@Composable
internal fun StudentWorkspace(
    client: Client,
    initial: JSONObject,
    back: () -> Unit,
    drafts: WorkspaceDrafts,
) {
    val scope = rememberCoroutineScope()
    var filterTab by remember { mutableStateOf(if (initial.has("note_id")) 2 else 1) } // 0=全景, 1=看课件, 2=记笔记, 3=做练习
    var source by remember { mutableStateOf(initial) }
    var page by remember { mutableStateOf<JSONObject?>(null) }
    var notes by remember { mutableStateOf(emptyList<JSONObject>()) }
    var noteSearch by remember { mutableStateOf("") }
    var activities by remember { mutableStateOf(emptyList<JSONObject>()) }
    var active by remember { mutableStateOf<JSONObject?>(null) }
    var note by remember { mutableStateOf(WorkspaceDrafts.Note()) }
    val noteDraft = drafts.notes[note.id]
    val title = noteDraft?.title ?: note.title
    val content = noteDraft?.content ?: note.content
    var reply by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var confirmLeave by remember { mutableStateOf(false) }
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
        note = WorkspaceDrafts.Note()
    }
    fun opened(n: JSONObject) {
        note =
            WorkspaceDrafts.Note(
                id = n.getString("id"),
                revision = n.getInt("revision"),
                title = n.getString("title"),
                content = n.getString("content"),
            )
        source = n.getJSONObject("source")
    }
    fun openNote(key: String) {
        val draft = drafts.notes[key]
        if (draft == null) {
            run { opened(client.workspace("notes/" + key) as JSONObject) }
        } else {
            note = draft.original
            source = draft.source
        }
    }
    fun editNote(newTitle: String? = null, newContent: String? = null) {
        val draft = drafts.notes[note.id]
        val nextTitle = newTitle ?: draft?.title ?: note.title
        val nextContent = newContent ?: draft?.content ?: note.content
        if (nextTitle == note.title && nextContent == note.content) drafts.notes.remove(note.id)
        else drafts.notes[note.id] = WorkspaceDrafts.NoteDraft(note, nextTitle, nextContent, source)
    }
    fun leave() {
        if (drafts.notes.isEmpty() && drafts.annotations.isEmpty()) back()
        else confirmLeave = true
    }
    fun result(n: JSONObject) {
        active = n
        reply = ""
        source = n.getJSONObject("source")
        activities = listOf(n) + activities.filter { it.getString("id") != n.getString("id") }
    }
    BackHandler(enabled = !confirmLeave && !confirmDelete) { leave() }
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
    if (confirmLeave)
        AlertDialog(
            onDismissRequest = { confirmLeave = false },
            title = { Text("有未保存的笔记或批注") },
            text = { Text("离开将放弃这次在工作空间中未保存的更改。") },
            confirmButton = {
                TextButton(onClick = { confirmLeave = false }) { Text("继续编辑") }
            },
            dismissButton = {
                TextButton(
                    enabled = !busy,
                    onClick = {
                        drafts.clear()
                        confirmLeave = false
                        back()
                    },
                ) {
                    Text("放弃并离开")
                }
            },
        )
    if (confirmDelete)
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("删除这篇笔记？") },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmDelete = false
                        run {
                            val id = note.id
                            client.workspace("notes/" + id, "DELETE")
                            drafts.notes.remove(id)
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
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = ::leave) { Text("← 返回") }
            Text("学习工作空间", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
        }

        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            listOf(1 to "看课件", 2 to "记笔记", 3 to "做练习").forEach { (idx, label) ->
                FilterChip(
                    selected = filterTab == idx,
                    onClick = { filterTab = idx },
                    label = { Text(label) },
                )
            }
        }

        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (status.isNotBlank()) Text(status, color = MaterialTheme.colorScheme.primary)

        if (filterTab == 0 || filterTab == 1) {
            OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("课程资料与原声", style = MaterialTheme.typography.titleMedium)
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        client.files
                            .filter {
                                it.name.substringAfterLast('.').lowercase() in
                                    setOf("pdf", "ppt", "pptx", "txt", "md")
                            }
                            .forEach { asset ->
                                AssistChip(
                                    enabled = !busy,
                                    onClick = { source = JSONObject().put("asset_id", asset.id).put("page", 1) },
                                    label = { Text(asset.name) },
                                )
                            }
                    }
                    if (!source.isNull("recording_id")) {
                        Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(12.dp)) {
                            Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                if (source.optString("quote").isNotBlank()) {
                                    Text("“${source.optString("quote")}”", style = MaterialTheme.typography.bodySmall)
                                }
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
                                    Text("▶ 回听课堂出处")
                                }
                            }
                        }
                    }
                    page?.let { p ->
                        val current = p.getInt("page")
                        val total = p.getInt("pages")
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(p.getString("name") + " · " + current + " / " + total, modifier = Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
                            TextButton(
                                enabled = !busy && current > 1,
                                onClick = { source = JSONObject(source.toString()).put("page", current - 1) },
                            ) {
                                Text("上一页")
                            }
                            TextButton(
                                enabled = !busy && current < total,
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
                            OutlinedButton(
                                enabled = !busy,
                                shape = RoundedCornerShape(999.dp),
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
                        val key = WorkspaceDrafts.Page(p.getString("asset_id"), current)
                        val annotation = drafts.annotations[key]
                        val savedAnnotation = p.optString("annotation")
                        OutlinedTextField(
                            value = annotation?.text ?: savedAnnotation,
                            onValueChange = { text ->
                                if (text == savedAnnotation) drafts.annotations.remove(key)
                                else drafts.annotations[key] =
                                    WorkspaceDrafts.AnnotationDraft(
                                        text,
                                        annotation?.version ?: p.getString("annotation_version"),
                                    )
                            },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = !busy,
                            label = { Text("本页批注") },
                        )
                        if (annotation != null) Text("批注未保存", style = MaterialTheme.typography.bodySmall)
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Button(
                                enabled = !busy && annotation != null,
                                shape = RoundedCornerShape(999.dp),
                                onClick = {
                                    val draft = annotation ?: return@Button
                                    run {
                                        page =
                                            client.workspace(
                                                "annotation",
                                                "PUT",
                                                JSONObject()
                                                    .put("asset_id", key.asset)
                                                    .put("page", key.number)
                                                    .put("version", draft.version)
                                                    .put("content", draft.text),
                                            ) as JSONObject
                                        drafts.annotations.remove(key)
                                        status = "批注已保存"
                                    }
                                },
                            ) {
                                Text("保存批注")
                            }
                            if (annotation != null)
                                TextButton(
                                    enabled = !busy,
                                    onClick = {
                                        run {
                                            page =
                                                client.workspace("materials/" + key.asset, page = key.number) as JSONObject
                                            drafts.annotations.remove(key)
                                        }
                                    },
                                ) {
                                    Text("放弃本页更改")
                                }
                        }
                        Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp)) {
                            Text(
                                p.getString("text").ifBlank { "该页没有可提取的文字" },
                                modifier = Modifier.padding(10.dp),
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }
            }
        }

        if (filterTab == 0 || filterTab == 2) {
            OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("学习笔记", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                        TextButton(enabled = !busy, onClick = { blank() }) { Text("新建笔记") }
                        TextButton(enabled = !busy, onClick = { run { refresh() } }) { Text("刷新列表") }
                    }
                    OutlinedTextField(noteSearch, { noteSearch = it }, label = { Text("搜索笔记标题或课程") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        notes.filter { n -> noteSearch.isBlank() || n.optString("title").contains(noteSearch, true) || n.optJSONObject("source")?.optString("course")?.contains(noteSearch, true) == true }.forEach { n ->
                            val key = n.getString("id")
                            FilterChip(
                                selected = note.id == key,
                                enabled = !busy,
                                onClick = { openNote(key) },
                                label = { Text(n.getString("title") + if (key in drafts.notes) " · 草稿" else "") },
                            )
                        }
                        val listedNoteIds = notes.mapTo(hashSetOf()) { it.getString("id") }
                        drafts.notes.values.filter { it.original.id !in listedNoteIds }.forEach { draft ->
                            FilterChip(
                                selected = note.id == draft.original.id,
                                enabled = !busy,
                                onClick = { openNote(draft.original.id) },
                                label = { Text(draft.title.ifBlank { "未命名笔记" } + " · 草稿") },
                            )
                        }
                    }
                    OutlinedTextField(title, { editNote(newTitle = it) }, modifier = Modifier.fillMaxWidth(), enabled = !busy, label = { Text("笔记标题") })
                    OutlinedTextField(content, { editNote(newContent = it) }, modifier = Modifier.fillMaxWidth(), minLines = 4, maxLines = 8, enabled = !busy, label = { Text("笔记正文") })
                    NotePreview(content, client)
                    if (noteDraft != null) Text("笔记未保存", style = MaterialTheme.typography.bodySmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Button(
                            enabled = !busy && title.isNotBlank(),
                            shape = RoundedCornerShape(999.dp),
                            onClick = {
                                run {
                                    val data = JSONObject().put("title", title).put("content", content)
                                    val n =
                                        if (note.revision < 0)
                                            client.workspace(
                                                "notes",
                                                "POST",
                                                data.put("id", note.id).put("source", sourceInput(source)),
                                            )
                                        else
                                            client.workspace(
                                                "notes/" + note.id,
                                                "PUT",
                                                data.put("revision", note.revision),
                                            )
                                    drafts.notes.remove(note.id)
                                    opened(n as JSONObject)
                                    status =
                                        try {
                                            refresh()
                                            "笔记已保存"
                                        } catch (e: CancellationException) {
                                            throw e
                                        } catch (_: Exception) {
                                            "笔记已保存，列表刷新失败"
                                        }
                                }
                            },
                        ) {
                            Text("保存笔记")
                        }
                        if (note.revision >= 0)
                            TextButton(enabled = !busy, onClick = { confirmDelete = true }) { Text("删除笔记") }
                        if (noteDraft != null)
                            TextButton(
                                enabled = !busy,
                                onClick = {
                                    run {
                                        if (note.revision >= 0)
                                            opened(client.workspace("notes/" + note.id) as JSONObject)
                                        drafts.notes.remove(noteDraft.original.id)
                                    }
                                },
                            ) {
                                Text("放弃本篇更改")
                            }
                    }
                }
            }
        }

        if (filterTab == 0 || filterTab == 3) {
            OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("学习活动", style = MaterialTheme.typography.titleMedium)
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        skills.forEach { (kind, label) ->
                            OutlinedButton(
                                enabled = !busy && (!source.isNull("recording_id") || page != null),
                                shape = RoundedCornerShape(999.dp),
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
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        activities.take(10).forEach { a ->
                            AssistChip(
                                enabled = !busy,
                                onClick = { result(a) },
                                label = {
                                    Text(
                                        (skills[a.getString("kind")] ?: "学习活动") +
                                            " · " +
                                            a.getJSONObject("source").let {
                                                it.optString("course", it.optString("name"))
                                            }
                                    )
                                },
                            )
                        }
                    }
                    active?.let { a ->
                        val kind = a.getString("kind")
                        val p = a.getJSONObject("product")
                        val key = a.getString("id")
                        HorizontalDivider()
                        Text(skills[kind].orEmpty(), style = MaterialTheme.typography.titleMedium)
                        if (p.has("question")) Text(p.getString("question"), fontWeight = FontWeight.Medium)
                        when (kind) {
                            "quiz" -> {
                                val opts = p.getJSONArray("options")
                                val ans = if (a.isNull("answer")) null else a.getJSONObject("answer")
                                val letters = listOf("A", "B", "C", "D")
                                for (i in 0 until opts.length()) {
                                    val chosen = ans?.optInt("choice", -1) == i
                                    val isRight = p.optInt("correct", -1) == i
                                    OutlinedCard(
                                        enabled = !busy && ans == null,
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
                                        modifier = Modifier.fillMaxWidth(),
                                        shape = RoundedCornerShape(12.dp),
                                        colors = CardDefaults.outlinedCardColors(
                                            containerColor = when {
                                                ans != null && isRight -> MaterialTheme.colorScheme.primaryContainer
                                                ans != null && chosen -> MaterialTheme.colorScheme.errorContainer
                                                else -> MaterialTheme.colorScheme.surface
                                            }
                                        ),
                                        border = BorderStroke(
                                            1.dp,
                                            when {
                                                ans != null && isRight -> MaterialTheme.colorScheme.primary
                                                ans != null && chosen -> MaterialTheme.colorScheme.error
                                                else -> MaterialTheme.colorScheme.outlineVariant
                                            }
                                        ),
                                    ) {
                                        Text(
                                            "${letters.getOrElse(i) { "${i + 1}" }}. ${opts.getString(i)}",
                                            modifier = Modifier.padding(12.dp),
                                        )
                                    }
                                }
                                if (ans != null)
                                    Text(
                                        (if (ans.getBoolean("correct")) "✓ 回答正确" else "需要再看一遍") + " · " + p.getString("explanation"),
                                        style = MaterialTheme.typography.bodySmall,
                                    )
                            }
                            "graph" ->
                                p.getJSONArray("edges").rows().forEach {
                                    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth()) {
                                        Text(
                                            it.getString("start") + " — " + it.getString("relation") + " → " + it.getString("end"),
                                            modifier = Modifier.padding(10.dp),
                                        )
                                    }
                                }
                            "layers" ->
                                mapOf("intuition" to "01 · 直观理解", "principle" to "02 · 概念原理", "transfer" to "03 · 迁移应用")
                                    .forEach { (k, v) ->
                                        Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth()) {
                                            Column(Modifier.padding(10.dp)) {
                                                Text(v, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                                                Text(p.getString(k), style = MaterialTheme.typography.bodySmall)
                                            }
                                        }
                                    }
                            "socratic" -> {
                                val turns = a.optJSONArray("answer")?.rows().orEmpty()
                                turns.forEach {
                                    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth()) {
                                        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                            Text("我的推理：${it.getString("text")}", style = MaterialTheme.typography.bodySmall)
                                            Text(it.getString("feedback"), style = MaterialTheme.typography.bodySmall)
                                            Text(it.getString("question"), fontWeight = FontWeight.Medium)
                                        }
                                    }
                                }
                                if (turns.size < 10) {
                                    OutlinedTextField(reply, { reply = it }, modifier = Modifier.fillMaxWidth(), minLines = 2, label = { Text("我的推理") })
                                    Button(
                                        enabled = !busy && reply.isNotBlank(),
                                        shape = RoundedCornerShape(999.dp),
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
        }
    }
}
