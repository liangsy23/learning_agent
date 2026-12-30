package dev.learning.agent

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInParent
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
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

private val questionKinds = listOf("单选","多选","判断","填空","计算","简答","论述","证明")

@Composable
private fun QuestionPlan(counts:List<Int>,apply:(List<Int>)->Unit,close:()->Unit) {
    var draft by rememberSaveable { mutableStateOf(counts) }
    val total=draft.sum()
    AlertDialog(onDismissRequest=close,
        title={Text("题型与题量 · $total / 12")},
        text={
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())){
                Text("总题量不超过 12 题。全部为 0 时按考查内容和时长组卷。",color=CalmMuted,fontSize=13.sp)
                questionKinds.forEachIndexed { index,label ->
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                        Text(label,Modifier.weight(1f))
                        IconButton(enabled=draft[index]>0,onClick={draft=draft.toMutableList().apply{set(index,get(index)-1)}}){
                            Text("−",fontSize=20.sp)
                        }
                        Text(draft[index].toString(),modifier=Modifier.widthIn(min=22.dp))
                        IconButton(enabled=total<12,onClick={draft=draft.toMutableList().apply{set(index,get(index)+1)}}){
                            Text("+",fontSize=20.sp)
                        }
                    }
                }
            }
        },
        confirmButton={TextButton(onClick={apply(draft)}){Text("应用")}},
        dismissButton={TextButton(onClick=close){Text("取消")}})
}

@Composable
internal fun TimedExams(client: Client, back: () -> Unit, status: @Composable () -> Unit, openStudy:(JSONObject)->Unit, initialTopic:String?, initialId:String?=null, fromFollowup:Boolean=false, rememberPaper:(String)->Unit={}, ask:(String)->Unit) {
    val scope = rememberCoroutineScope()
    var selected by rememberSaveable(initialId) { mutableStateOf(initialId.orEmpty()) }
    var topic by rememberSaveable { mutableStateOf(initialTopic.orEmpty().trim()) }
    var minutes by rememberSaveable { mutableStateOf(examPlan(initialTopic.orEmpty()).first) }
    var counts by rememberSaveable { mutableStateOf(questionKinds.map { 0 }) }
    var editingCounts by rememberSaveable { mutableStateOf(false) }
    val plan=questionKinds.mapIndexedNotNull { index,label->counts[index].takeIf{it>0}?.let{"$label $it 题"} }.joinToString("、")
    val requested=topic.trim()+if(plan.isNotBlank())"\n题型与题量以此为准，$plan。" else ""
    if(editingCounts)QuestionPlan(counts,{counts=it;editingCounts=false},{editingCounts=false})
    var creating by rememberSaveable { mutableStateOf(initialTopic != null && initialId.isNullOrBlank()) }
    var createId by rememberSaveable(requested, minutes) { mutableStateOf(UUID.randomUUID().toString()) }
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
    fun leavePaper() {
        // A follow-up opens a specific exam directly, without visiting history.
        if (fromFollowup && selected == initialId) back()
        else { selected = ""; error = "" }
    }
    val detail = paper
    if (detail != null) {
        key(selected) {
            ExamPaper(client, detail, back = ::leavePaper, status, { source ->
                // The reader replaces this composition. Keep the selected paper
                // at the navigation level, without adding fields to its source.
                rememberPaper(detail.getString("id"))
                openStudy(source)
            }, ask)
        }
        return
    }
    BackHandler { if (selected.isNotEmpty()) leavePaper() else leaveList() }
    CalmSecondaryPage(if (creating) "模拟考试" else "自测记录", { if (selected.isNotEmpty()) leavePaper() else leaveList() }, status,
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
                        "考试带入下方内容和当前课件页或原声。附件与引用仍在对话中，必要条件请写入考查内容。"
                    else "确认考查内容与时长后开始。对话中的原草稿会保留。", color = CalmMuted)
                }
                OutlinedTextField(topic, { topic = it }, label = { Text("考查内容") },
                    maxLines = 6, isError = requested.length > 1600,
                    supportingText = { if (requested.length > 1600) Text("考查内容和题量要求合计不能超过 1600 字。") },
                    placeholder = { Text("例如一阶 RC 电路的时间常数") }, modifier = Modifier.fillMaxWidth(), enabled = !busy)
                if(initialTopic!=null&&client.chatContext?.optionalText("asset_id")!=null)
                    Text("按当前课件页组卷。可在考查内容写“第 2、6 页”，最多选六页。",color=CalmMuted)
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp),verticalAlignment=Alignment.CenterVertically){
                    OutlinedTextField(minutes, { minutes = it.filter(Char::isDigit).take(3) },
                        label = { Text("时长（分钟）") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.weight(1f), enabled = !busy)
                    OutlinedButton(enabled=!busy,onClick={editingCounts=true},contentPadding=PaddingValues(12.dp)){Text("题型与题量")}
                }
                val summary=if(plan.isBlank())examPlan(topic).second else "${counts.sum()} 题 · $plan"
                Text("题量计划 · "+summary+" · "+minutes+" 分钟", color=CalmMuted)
                Button(enabled = !busy && topic.isNotBlank() && requested.length <= 1600 && minutes.toIntOrNull() in 1..180, onClick = {
                    busy = true; error = ""
                    scope.launch {
                        try {
                            val payload=JSONObject().put("id", createId).put("topic", requested).put("minutes", minutes.toInt())
                            if(initialTopic!=null)client.chatContext?.let{ctx->
                                val ref=JSONObject()
                                for(k in listOf("asset_id","course_id","recording_id","segment","page"))
                                    if(!ctx.isNull(k))ref.put(k,ctx.get(k))
                                if(ref.length()>0)payload.put("source",ref)
                            }
                            val data = client.workspace("exams", "POST", payload) as JSONObject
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
    val scroll=rememberScrollState()
    val positions=remember(id){mutableMapOf<Int,Int>()}
    var wave by remember(id){mutableStateOf<JSONObject?>(null)}
    wave?.let{WaveDialog(it,client){wave=null}}
    val unsavedInk = remember(id) { mutableStateMapOf<Int,Boolean>() }
    fun updateQuestion(index:Int,question:JSONObject){
        val next=JSONObject(paper.toString())
        next.getJSONArray("question_data").put(index,question)
        paper=next
    }
    fun missing(i:Int)=answers[i].isBlank() && (paper.optJSONArray("question_data")?.optJSONObject(i)?.optJSONArray("strokes")?.length()?:0)==0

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
        if (editable && unsavedInk.isNotEmpty()) { error = "手写步骤还未同步，请稍后再返回。"; return }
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
    var attemptedExpiry by remember(id) { mutableStateOf(false) }
    LaunchedEffect(id, editable, busy) {
        if (!editable && !attemptedExpiry && paper.getString("state") in listOf("active", "expired") && !busy) {
            attemptedExpiry = true
            confirm = false
            submit()
        }
    }
    BackHandler { leave() }
    CalmSecondaryPage("模拟考试", ::leave, status) {
        Column(Modifier.fillMaxWidth().verticalScroll(scroll).padding(20.dp),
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
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())){
                answers.indices.forEach{i->
                    TextButton(onClick={scope.launch{positions[i]?.let{scroll.animateScrollTo(it)}}}){
                        Text((i+1).toString()+(if(missing(i))" 未答" else " 已答"))
                    }
                }
            }
            val savedAnswers = paper.examAnswers()
            fun reviewAnswer(index:Int):String = savedAnswers[index].ifBlank {
                if(missing(index)) "未作答" else "见原卷手写步骤，待复核"
            }
            paper.getJSONArray("questions").objects().forEachIndexed { i, item ->
                CalmDivider()
                Text("第 ${i+1} 题 · ${item.getInt("points")} 分", fontWeight = FontWeight.Medium)
                Spacer(Modifier.height(1.dp).onGloballyPositioned{positions[i]=(it.positionInParent().y.toInt()-80).coerceAtLeast(0)})
                LearningText(item.getString("prompt"))
                val data=paper.optJSONArray("question_data")?.optJSONObject(i)
                val options=data?.optJSONArray("options")?:JSONArray()
                for(j in 0 until options.length()){
                    val letter=('A'+j).toString()
                    val selected=answers[i].split("、").filter{it.isNotBlank()}
                    TextButton(enabled=editable&&!busy,onClick={
                        val next=if(data?.optBoolean("multiple")==true){
                            (if(letter in selected)selected-letter else selected+letter).sorted().joinToString("、")
                        }else letter
                        answers=ArrayList(answers).apply{set(i,next)}
                    }){Text((if(letter in selected)"✓ " else "")+letter+" · "+options.getString(j))}
                }
                if(data!=null)key(data.getString("id")){
                    ExamWriting(client,id,data,editable,{ pending ->
                        if (pending) unsavedInk[i] = true else unsavedInk.remove(i)
                    }){updateQuestion(i,it)}
                    val help=data.optJSONObject("help")?:JSONObject()
                    for(kind in listOf("hint","solution")){
                        if(help.has(kind))LearningText(help.getString(kind))
                        else if(editable)TextButton(enabled=!busy,onClick={act{
                            val path="exams/"+id+"/questions/"+data.getString("id")+"/help"
                            updateQuestion(i,client.workspace(path,"POST",JSONObject().put("kind",kind)) as JSONObject)
                        }}){Text(if(kind=="hint")"提示本题" else "查看解答并标记受助")}
                    }
                }
                if (editable) OutlinedTextField(answers[i], { value ->
                    answers = ArrayList(answers).apply { set(i, value.take(12000)) }
                }, enabled = !busy, label = { Text("第 ${i+1} 题答案") }, modifier = Modifier.fillMaxWidth())
                else {
                    Text("你的作答", fontSize = 13.sp, color = CalmMuted)
                    LearningText(savedAnswers[i].ifBlank { if (missing(i)) "未作答" else "见本题手写步骤" })
                }
                result?.getJSONArray("items")?.getJSONObject(i)?.let { grade ->
                    Text("批改 · ${grade.getInt("points")} / ${grade.getInt("max_points")} 分", fontWeight = FontWeight.Medium)
                    LearningText(grade.getString("feedback"))
                    Text((if(grade.optBoolean("assisted"))"受助完成" else "独立作答")+(if(grade.optBoolean("pending"))" · 待复核，分数暂定" else ""),color=CalmMuted)
                    if(grade.optString("explanation").isNotBlank())LearningText(grade.optString("explanation"))
                    grade.optJSONArray("criteria")?.objects()?.forEach{c->
                        Text((if(c.optBoolean("earned"))"✓ " else "○ ")+c.optString("description")+" · "+c.optInt("points")+" 分")
                    }
                    val origin=data?.optJSONObject("source")?:paper.optJSONObject("source")
                    if(origin!=null)TextButton(onClick={openStudy(origin)}){Text("回看本题原页")}
                    TextButton(onClick={ask(("只讲第 "+(i+1)+" 题\n"+item.getString("prompt")+"\n"+
                        (0 until options.length()).joinToString("\n"){('A'+it)+" · "+options.getString(it)}+
                        "\n我的作答："+reviewAnswer(i)+"\n批改："+grade.getString("feedback")+"\n"+grade.optString("explanation")).take(8000))}){Text("只问这一题")}
                    if(WaveTrial.terms(item.getString("prompt")).isNotEmpty())TextButton(onClick={
                        wave=JSONObject().put("title","第 "+(i+1)+" 题").put("id",data?.optString("id"))
                            .put("source",origin).put("text",item.getString("prompt")).put("back","返回第 "+(i+1)+" 题")
                    }){Text("用本题的波形验证")}
                }
            }
            if (result == null) {
                if (editable) Text(if (dirty) "答案待同步" else "答案已同步", color = CalmMuted, fontSize = 13.sp)
                if(editable && unsavedInk.isNotEmpty()) Text("手写步骤待同步",color=CalmMuted)
                Button(enabled = !busy && (!editable || (!conflict && unsavedInk.isEmpty())), onClick = {
                    if (editable && answers.indices.any(::missing)) confirm = true else submit()
                }) { Text(if (busy) "处理中…" else if (editable) "交卷" else "查看批改") }
            } else {
                Text("下一步", fontWeight = FontWeight.Medium)
                LearningText(result.getString("next_step"))
                val review=paper.getJSONArray("questions").objects().mapIndexedNotNull { index, question ->
                    val mark=result.getJSONArray("items").getJSONObject(index)
                    if(mark.getInt("points")==mark.getInt("max_points"))null else
                        "第 "+(index+1)+" 题\n"+question.getString("prompt")+"\n\n我的作答："+reviewAnswer(index)+"\n\n批改："+mark.getString("feedback")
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
    if (confirm) EdgePanel(onDismissRequest = { confirm = false },
        title = { Text(if (conflict) "放弃本机未同步的改动？" else "还有未作答的题目") },
        text = { Text(if (conflict) "服务器将保留另一台设备的答案。" else "第 ${answers.indices.filter { missing(it) }.joinToString("、") { (it + 1).toString() }} 题未作答。可以返回补答，或按现有答案交卷。") },
        confirmButton = { TextButton(onClick = { confirm = false; if (conflict) back() else submit() }) {
            Text(if (conflict) "放弃并返回" else "仍然交卷")
        } }, dismissButton = { TextButton(onClick = { confirm = false }) { Text(if (conflict) "取消" else "返回补答") } })
}
