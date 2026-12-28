package dev.learning.agent

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import kotlin.math.ceil

private fun JSONObject.examAnswers(): List<String> {
    val data = getJSONArray("answers")
    return List(data.length()) { data.getString(it) }
}

private fun examStatus(value: String) = when (value) {
    "graded" -> "已批改"
    "expired" -> "已到时"
    "submitted" -> "待批改"
    else -> "进行中"
}

@Composable
internal fun TimedExams(client: Client, back: () -> Unit, status: @Composable () -> Unit, openStudy:(JSONObject)->Unit, initialTopic:String?, ask:(String)->Unit) {
    val scope = rememberCoroutineScope()
    var selected by rememberSaveable { mutableStateOf("") }
    var topic by rememberSaveable { mutableStateOf(initialTopic.orEmpty().trim()) }
    var minutes by rememberSaveable { mutableStateOf("30") }
    var creating by rememberSaveable { mutableStateOf(initialTopic != null) }
    var createId by rememberSaveable(topic, minutes) { mutableStateOf(UUID.randomUUID().toString()) }
    var recent by remember { mutableStateOf(emptyList<JSONObject>()) }
    var loaded by remember { mutableStateOf(false) }
    var paper by remember(selected) { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }

    LaunchedEffect(selected, reload) {
        error = ""
        try {
            if (selected.isEmpty()) {
                recent = (client.workspace("exams") as JSONArray).objects()
                loaded = true
            }
            else {
                paper = try { client.workspace("exams/$selected") as JSONObject }
                catch(e:java.io.IOException) {
                    if(e is ApiRequestRejected||e is SessionRejected)throw e
                    delay(300)
                    client.workspace("exams/$selected") as JSONObject
                }
            }
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { error = "试卷暂时无法读取，请重试。" }
    }
    fun leaveList() {
        if (creating && initialTopic == null) { creating = false; error = "" } else back()
    }
    val detail = paper
    if (detail != null) {
        key(selected) {
            ExamPaper(client, detail, back = { selected = ""; error = "" }, status, openStudy, ask)
        }
        return
    }
    BackHandler { if (selected.isNotEmpty()) selected = "" else leaveList() }
    CalmSecondaryPage(if (creating) "模拟考试" else "自测记录", { if (selected.isNotEmpty()) selected = "" else leaveList() }, status,
        actions = { if (!creating && selected.isEmpty()) TextButton(onClick = {
            creating = true; createId = UUID.randomUUID().toString(); error = ""
        }) { Text("新建") } },
    ) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            if (selected.isNotEmpty()) {
                if (error.isEmpty()) Text("正在读取试卷…", color = CalmMuted)
            }
            else if (creating) {
                if (initialTopic != null) {
                    Text(if (client.chatAttachmentIds.isNotEmpty() || client.chatContext != null ||
                            client.quote != null || client.knowledgeIds.isNotEmpty())
                        "考试只使用下方的考查内容。原草稿、附件、引用和资料仍在对话中，请把必要条件写入考查内容。"
                    else "确认考查内容与时长后开始。对话中的原草稿会保留。", color = CalmMuted)
                }
                OutlinedTextField(topic, { topic = it }, label = { Text("考查内容") },
                    maxLines = 6, isError = topic.length > 1600,
                    supportingText = { if (topic.length > 1600) Text("请将考查内容缩短至 1600 字以内。") },
                    placeholder = { Text("例如一阶 RC 电路的时间常数") }, modifier = Modifier.fillMaxWidth(), enabled = !busy)
                OutlinedTextField(minutes, { minutes = it.filter(Char::isDigit).take(3) },
                    label = { Text("时长（分钟）") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.width(160.dp), enabled = !busy)
                Button(enabled = !busy && topic.isNotBlank() && topic.length <= 1600 && minutes.toIntOrNull() in 1..180, onClick = {
                    busy = true; error = ""
                    scope.launch {
                        try {
                            val data = client.workspace("exams", "POST", JSONObject().put("id", createId)
                                .put("topic", topic.trim()).put("minutes", minutes.toInt())) as JSONObject
                            selected = data.getString("id"); creating = false
                        } catch (e: CancellationException) { throw e }
                        catch (e: Exception) { error = "出题未完成，请重试。" }
                        finally { busy = false }
                    }
                }) { Text(if (busy) "正在出题…" else "开始考试") }
            } else {
                if (recent.isEmpty() && error.isBlank()) Text(if (loaded) "还没有自测" else "正在读取…", color = CalmMuted)
                recent.forEach { item ->
                    val time = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(item.getLong("started_at") * 1000))
                    CalmRow(item.getString("topic"), time + " · " + examStatus(item.getString("state"))) {
                        selected = item.getString("id")
                    }
                }
            }
            if (error.isNotEmpty()) {
                Text(error, color = MaterialTheme.colorScheme.error)
                if (!creating) TextButton(onClick = { reload++ }) { Text("重新读取") }
            }
        }
    }
}

@Composable
private fun ExamPaper(client: Client, initial: JSONObject, back: () -> Unit, status: @Composable () -> Unit, openStudy:(JSONObject)->Unit, ask:(String)->Unit) {
    val id = initial.getString("id")
    val scope = rememberCoroutineScope()
    val saving = remember(id) { Mutex() }
    var paper by remember { mutableStateOf(initial) }
    var answers by rememberSaveable { mutableStateOf(ArrayList(initial.examAnswers())) }
    var baseRevision by rememberSaveable { mutableIntStateOf(initial.getInt("revision")) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var conflict by remember { mutableStateOf(baseRevision != initial.getInt("revision") && answers != initial.examAnswers()) }
    var confirm by remember { mutableStateOf(false) }
    var teacher by rememberSaveable { mutableStateOf("") }
    var annotating by rememberSaveable { mutableStateOf(false) }
    val end = paper.getLong("ends_at")
    val serverAtReceipt = remember(initial) { initial.optDouble("server_now", System.currentTimeMillis() / 1000.0) }
    val receivedAt = remember(initial) { SystemClock.elapsedRealtime() }
    fun serverTime() = serverAtReceipt + (SystemClock.elapsedRealtime() - receivedAt) / 1000.0
    var now by remember(initial) { mutableDoubleStateOf(serverTime()) }
    val editable = paper.getString("state") == "active" && now < end
    val dirty = answers != paper.examAnswers()
    val result = paper.optJSONObject("result")

    suspend fun flush() = saving.withLock {
        if (answers == paper.examAnswers()) return@withLock
        val snapshot = answers.toList()
        val body = JSONObject().put("answers", JSONArray(snapshot)).put("revision", baseRevision)
        try {
            paper = client.workspace("exams/$id/draft", "PUT", body) as JSONObject
            baseRevision = paper.getInt("revision")
            error = ""
        } catch (e: ApiRequestRejected) {
            if (e.status == 409) {
                val current = client.workspace("exams/$id") as JSONObject
                if (current.getString("state") != "active") {
                    paper = current; answers = ArrayList(current.examAnswers())
                } else conflict = true
            }
            throw e
        }
    }
    fun act(block: suspend () -> Unit) {
        if (busy) return
        busy = true; error = ""
        scope.launch {
            try { block() } catch (e: CancellationException) { throw e }
            catch (e: Exception) { error = "操作未完成，请重试。" }
            finally { busy = false }
        }
    }
    fun leave() {
        if (busy) return
        if (editable && dirty && !conflict) act { flush(); back() }
        else if (editable && dirty) confirm = true
        else back()
    }
    fun submit() = act {
        if (editable) flush()
        paper = saving.withLock { client.workspace("exams/$id/submit", "POST", JSONObject()) as JSONObject }
        answers = ArrayList(paper.examAnswers())
    }
    LaunchedEffect(id) {
        while (now < end) { delay(250); now = serverTime() }
    }
    LaunchedEffect(id, editable, conflict) {
        while (editable && !conflict) {
            delay(350)
            if (!saving.isLocked && answers != paper.examAnswers() && error.isEmpty()) scope.launch {
                try { flush() } catch (e: CancellationException) { throw e }
                catch (e: Exception) { error = "答案尚未同步，请重试。" }
            }
        }
    }
    LaunchedEffect(id, editable) {
        if (!editable && paper.getString("state") in listOf("active", "expired") && !busy) submit()
    }
    BackHandler { leave() }
    CalmSecondaryPage("限时自测", ::leave, status) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(paper.getString("topic"), fontSize = 20.sp, fontWeight = FontWeight.SemiBold,
                maxLines = 2, overflow = TextOverflow.Ellipsis)
            val seconds = ceil(end - now).toLong().coerceIn(0L, 60L * paper.getInt("minutes"))
            Text(when {
                result != null -> "得分 ${result.getInt("total")} / ${result.getInt("max_points")}"
                editable -> String.format(Locale.ROOT, "剩余 %02d:%02d", seconds / 60, seconds % 60)
                paper.getString("state") == "submitted" -> "已交卷，等待批改"
                else -> "已到时，按限时内保存的答案批改"
            }, color = CalmBlue)
            val savedAnswers = paper.examAnswers()
            paper.getJSONArray("questions").objects().forEachIndexed { i, item ->
                CalmDivider()
                Text("第 ${i+1} 题 · ${item.getInt("points")} 分", fontWeight = FontWeight.Medium)
                LearningText(item.getString("prompt"))
                if (editable) OutlinedTextField(answers[i], { value ->
                    answers = ArrayList(answers).apply { set(i, value.take(12000)) }
                }, enabled = !busy, label = { Text("第 ${i+1} 题答案") }, modifier = Modifier.fillMaxWidth())
                else {
                    Text("你的作答", fontSize = 13.sp, color = CalmMuted)
                    LearningText(savedAnswers[i].ifBlank { "未作答" })
                }
                result?.getJSONArray("items")?.getJSONObject(i)?.let { grade ->
                    Text("批改 · ${grade.getInt("points")} / ${grade.getInt("max_points")} 分", fontWeight = FontWeight.Medium)
                    LearningText(grade.getString("feedback"))
                }
            }
            if (result == null) {
                if (editable) Text(if (dirty) "答案待同步" else "答案已同步", color = CalmMuted, fontSize = 13.sp)
                Button(enabled = !busy && (!conflict || !editable), onClick = {
                    if (editable && answers.any(String::isBlank)) confirm = true else submit()
                }) { Text(if (busy) "处理中…" else if (editable) "交卷" else "查看批改") }
            } else {
                Text("下一步", fontWeight = FontWeight.Medium)
                LearningText(result.getString("next_step"))
                val review=paper.getJSONArray("questions").objects().mapIndexedNotNull { index, question ->
                    val mark=result.getJSONArray("items").getJSONObject(index)
                    if(mark.getInt("points")==mark.getInt("max_points"))null else
                        "第 "+(index+1)+" 题\n"+question.getString("prompt")+"\n\n我的作答："+savedAnswers[index]+"\n\n批改："+mark.getString("feedback")
                }.joinToString("\n\n")
                if(review.isNotBlank())TextButton(onClick={
                    val draft=JSONObject().put("note_id","new").put("draft_title",(paper.getString("topic")+" · 自测复盘").take(200))
                        .put("draft_content",(review+"\n\n"+result.getString("next_step")).take(64000))
                    paper.optJSONObject("source")?.let{source->if(!source.isNull("course_id"))draft.put("course_id",source.getString("course_id"))}
                    openStudy(draft)
                }){Text("保存错题到笔记")}
                TextButton(onClick={ask(("请帮我复盘这次「"+paper.getString("topic")+"」自测。\n"+review.ifBlank{result.getString("next_step")}).take(8000))}){
                    Text("带着试卷问阿蓝")
                }
                paper.optJSONObject("calibration")?.let {
                    CalmDivider()
                    Text("核对老师批改", fontWeight = FontWeight.Medium)
                    LearningText(it.getString("explanation"))
                    LearningText(it.getString("next_step"))
                }
                if (!annotating) TextButton(onClick = { annotating = true }) { Text("补充老师的批改") }
                else {
                    OutlinedTextField(teacher, { teacher = it.take(8000) }, label = { Text("老师的实际反馈") }, modifier = Modifier.fillMaxWidth())
                    TextButton(enabled = !busy && teacher.isNotBlank(), onClick = { act {
                        paper = client.workspace("exams/$id/calibrate", "POST", JSONObject().put("official_result", teacher.trim())) as JSONObject
                        annotating = false; teacher = ""
                    } }) { Text(if (busy) "核对中…" else "核对差异") }
                }
            }
            if (error.isNotEmpty() || conflict && editable) {
                Text(error.ifBlank { "另一台设备已修改答案，请先核对草稿。" }, color = MaterialTheme.colorScheme.error)
                if (conflict && editable) TextButton(enabled = !busy, onClick = { act {
                    paper = client.workspace("exams/$id") as JSONObject
                    answers = ArrayList(paper.examAnswers()); baseRevision = paper.getInt("revision"); conflict = false
                } }) { Text("改用另一台设备的答案") }
                else if (editable && dirty) TextButton(enabled = !busy, onClick = { act { flush() } }) { Text("重试同步") }
            }
        }
    }
    if (confirm) AlertDialog(onDismissRequest = { confirm = false },
        title = { Text(if (conflict) "放弃本机未同步的改动？" else "还有未作答的题目") },
        text = { Text(if (conflict) "服务器将保留另一台设备的答案。" else "第 ${answers.indices.filter { answers[it].isBlank() }.joinToString("、") { (it + 1).toString() }} 题未作答。可以返回补答，或按现有答案交卷。") },
        confirmButton = { TextButton(onClick = { confirm = false; if (conflict) back() else submit() }) {
            Text(if (conflict) "放弃并返回" else "仍然交卷")
        } }, dismissButton = { TextButton(onClick = { confirm = false }) { Text(if (conflict) "取消" else "返回补答") } })
}
