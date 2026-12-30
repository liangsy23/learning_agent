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
    "ready" -> "待开始"
    "expired" -> "已到时"
    "submitted" -> "待批改"
    else -> "进行中"
}

@Composable
internal fun TimedExams(client: Client, back: () -> Unit, status: @Composable () -> Unit, openStudy:(JSONObject)->Unit,
    startNow:Boolean, initialId:String?=null, fromFollowup:Boolean=false, returnY:Int=0, rememberPaper:(String,Int)->Unit={_,_->},
    plan:()->Unit, ask:(String)->Unit) {
    var selected by rememberSaveable(initialId) { mutableStateOf(initialId.orEmpty()) }
    var start by rememberSaveable(selected) { mutableStateOf(startNow && selected==initialId) }
    var recent by remember { mutableStateOf(emptyList<JSONObject>()) }
    var paper by remember(selected) { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(true) }
    var reload by remember { mutableIntStateOf(0) }

    LaunchedEffect(selected,reload,start) {
        loading=true
        error=""
        try {
            if(selected.isEmpty())recent=(client.workspace("exams") as JSONArray).objects()
            else {
                val path="exams/$selected"
                val response=if(start)client.workspace("$path/start","POST",JSONObject()) else client.workspace(path)
                paper=response as JSONObject
            }
        } catch (e:CancellationException) { throw e }
        catch (e:Exception) { error=if(start)"尚未确认开始状态，请重新读取。" else "试卷暂时无法读取，请重试。" }
        finally { loading=false }
    }
    fun leave() {
        if(selected.isEmpty() || fromFollowup && selected==initialId)back()
        else { selected="";error="" }
    }
    val detail=paper
    if(detail!=null && detail.optString("state")!="ready"){
        key(selected) {
            ExamPaper(client,detail,::leave,status,if(selected==initialId)returnY else 0,{ source,y ->
                rememberPaper(detail.getString("id"),y)
                openStudy(source)
            },ask)
        }
        return
    }
    BackHandler { leave() }
    CalmSecondaryPage(if(selected.isEmpty())"自测记录" else "模拟考试",::leave,status,
        actions={ if(selected.isEmpty())TextButton(onClick=plan){Text("模拟考试")} }){
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal=20.dp,vertical=16.dp),
            verticalArrangement=Arrangement.spacedBy(10.dp)){
            when {
                loading -> Text("正在读取…",color=CalmMuted)
                error.isNotEmpty() -> {
                    Text(error,color=MaterialTheme.colorScheme.error)
                    TextButton(onClick={start=false;reload++}){ Text("重新读取") }
                }
                detail!=null -> {
                    Text(detail.optString("topic"),fontSize=18.sp,fontWeight=FontWeight.SemiBold)
                    Text("共 "+detail.optInt("question_count")+" 题 · "+detail.optInt("minutes")+" 分钟，开始后计时。",color=CalmMuted)
                    Button(onClick={ start=true }){ Text("开始考试") }
                }
                recent.isEmpty() -> Text("还没有试卷。可以直接告诉阿蓝想考什么。",color=CalmMuted)
                else -> recent.forEach { item ->
                    val time=DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT)
                        .format(Date(item.optLong("created_at",item.optLong("started_at"))*1000))
                    CalmRow(item.getString("topic"), time+" · "+examStatus(item.getString("state"))) {
                        selected=item.getString("id")
                    }
                }
            }
        }
    }
}

@Composable
private fun ExamPaper(client: Client, initial: JSONObject, back: () -> Unit, status: @Composable () -> Unit, returnY:Int, openStudy:(JSONObject,Int)->Unit, ask:(String)->Unit) {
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
    val scroll=rememberScrollState(returnY)
    val positions=remember(id){mutableStateMapOf<Int,Int>()}
    val activeQuestion by remember(id,scroll){derivedStateOf {
        positions.filterValues{it<=scroll.value+2}.keys.maxOrNull()?:0
    }}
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
        while (now < end && paper.optString("state")=="active") { delay(500); now = serverTime() }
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
    val provisional=result?.optJSONArray("items")?.objects()?.any { it.optBoolean("pending") } == true
    CalmSecondaryPage("模拟考试", ::leave, status, actions={
        val seconds = ceil(end - now).toLong().coerceIn(0L, 60L * paper.getInt("minutes"))
        Text(when {
            result != null -> (if(provisional)"暂定 " else "得分 ") + "${result.getInt("total")} / ${result.getInt("max_points")}"
            editable -> String.format(Locale.ROOT, "剩余 %02d:%02d", seconds / 60, seconds % 60)
            paper.getString("state") == "submitted" -> "已交卷"
            else -> "已到时"
        },color=CalmBlue,fontSize=15.sp)
    }) {
      Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal=8.dp)){
            answers.indices.forEach{i->
                TextButton(onClick={scope.launch{positions[i]?.let{scroll.animateScrollTo(it)}}},
                    colors=ButtonDefaults.textButtonColors(
                        containerColor=CalmBlue.copy(alpha=if(activeQuestion==i).09f else 0f),
                        contentColor=if(activeQuestion==i)CalmBlue else CalmMuted)){
                    Text((i+1).toString()+(if(missing(i))" 未答" else " 已答"))
                }
            }
        }
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(scroll).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(paper.getString("topic"), fontSize = 20.sp, fontWeight = FontWeight.SemiBold,
                maxLines = 3, overflow = TextOverflow.Ellipsis)
            if(provisional)Text("有题目待复核，总分暂定。",color=CalmMuted,fontSize=14.sp)
            if(result==null && !editable) Text(if(paper.getString("state")=="submitted")"已交卷，等待批改" else "已到时，按限时内保存的答案批改",color=CalmMuted)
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
                    if(origin!=null)TextButton(onClick={openStudy(origin,scroll.value)}){Text("回看本题原页")}
                    TextButton(onClick={ask(("只讲第 "+(i+1)+" 题\n"+item.getString("prompt")+"\n"+
                        (0 until options.length()).joinToString("\n"){('A'+it)+" · "+options.getString(it)}+
                        "\n我的作答："+reviewAnswer(i)+"\n批改："+grade.getString("feedback")+"\n"+grade.optString("explanation")).take(8000))}){Text("只问这一题")}
                    if(grade.optInt("points")<grade.optInt("max_points")) TextButton(onClick={
                        ask(("请围绕这道题的错误再给一道变式练习。先让我独立作答，暂不公布答案。\n原题："+item.getString("prompt")+
                            "\n我的作答："+reviewAnswer(i)+"\n上次反馈："+grade.getString("feedback")).take(8000))
                    }){Text("按错因再练")}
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
                    openStudy(draft,scroll.value)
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
    }
    if (confirm) EdgePanel(onDismissRequest = { confirm = false },
        title = { Text(if (conflict) "放弃本机未同步的改动？" else "还有未作答的题目") },
        text = { Text(if (conflict) "服务器将保留另一台设备的答案。" else "第 ${answers.indices.filter { missing(it) }.joinToString("、") { (it + 1).toString() }} 题未作答。可以返回补答，或按现有答案交卷。") },
        confirmButton = { TextButton(onClick = { confirm = false; if (conflict) back() else submit() }) {
            Text(if (conflict) "放弃并返回" else "仍然交卷")
        } }, dismissButton = { TextButton(onClick = { confirm = false }) { Text(if (conflict) "取消" else "返回补答") } })
}
