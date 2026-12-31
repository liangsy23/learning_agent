package dev.learning.agent

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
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
    "practice" -> "继续练习"
    "expired" -> "已到时"
    "submitted" -> "待批改"
    else -> "进行中"
}

@Composable
internal fun TimedExams(client: Client, back: () -> Unit, status: @Composable () -> Unit, openStudy:(JSONObject)->Unit,
    startNow:Boolean, initialId:String?=null, fromFollowup:Boolean=false, returnY:Int=0, returnIndex:Int=0,
    rememberPaper:(String,Int,Int)->Unit, dismissQuestion:()->Unit, plan:()->Unit, ask:(JSONObject)->Unit) {
    var selected by rememberSaveable(initialId) { mutableStateOf(initialId.orEmpty()) }
    var start by rememberSaveable { mutableStateOf(startNow && selected==initialId) }
    var entryIndex by rememberSaveable { mutableIntStateOf(returnIndex) }
    var entryY by rememberSaveable { mutableIntStateOf(returnY) }
    fun show(id:String, index:Int=0){
        dismissQuestion()
        entryY=0; entryIndex=index; start=false; selected=id
    }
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
        val parent=paper?.optJSONObject("parent")
        if(parent!=null)show(parent.getString("id"),parent.optInt("index"))
        else if(selected.isEmpty() || fromFollowup && selected==initialId)back()
        else { show(""); error="" }
    }
    val detail=paper
    if(detail!=null && detail.optString("state")!="ready"){
        key(selected) {
            ExamPaper(client,detail,::leave,dismissQuestion,status,entryY,entryIndex,{ source,y,i ->
                rememberPaper(detail.getString("id"),y,i)
                openStudy(source)
            },{ exercise ->
                show(exercise.getString("id"))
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
                    Text(detail.optionalText("title")?:detail.optString("topic"),fontSize=18.sp,fontWeight=FontWeight.SemiBold)
                    Text("共 "+detail.optInt("question_count")+" 题 · "+detail.optInt("minutes")+" 分钟，开始后计时。",color=CalmMuted)
                    Button(onClick={ start=true }){ Text("开始考试") }
                }
                recent.isEmpty() -> Text("还没有试卷。可以直接告诉阿蓝想考什么。",color=CalmMuted)
                else -> recent.forEach { item ->
                    val time=DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT)
                        .format(Date(item.optLong("created_at",item.optLong("started_at"))*1000))
                    CalmRow(item.optionalText("title")?:item.getString("topic"), time+" · "+examStatus(item.getString("state")),"check") {
                        show(item.getString("id"))
                    }
                }
            }
        }
    }
}

@Composable
private fun ExamPaper(client: Client, initial: JSONObject, back: () -> Unit, dismissQuestion:()->Unit, status: @Composable () -> Unit, returnY:Int,
    returnIndex:Int, openStudy:(JSONObject,Int,Int)->Unit, switchPaper:(JSONObject)->Unit, ask:(JSONObject)->Unit) {
    val id = initial.getString("id")
    val scope = rememberCoroutineScope()
    val saving = remember(id) { Mutex() }
    var paper by remember { mutableStateOf(initial) }
    var answers by rememberSaveable { mutableStateOf<List<String>>(ArrayList(initial.examAnswers())) }
    var baseRevision by rememberSaveable { mutableIntStateOf(initial.getInt("revision")) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var conflict by remember { mutableStateOf(baseRevision != initial.getInt("revision") && answers != initial.examAnswers()) }
    var confirm by remember { mutableStateOf(false) }
    var making by remember { mutableStateOf(false) }
    val practice = paper.optString("mode")=="practice"
    val independent = paper.optString("mode")=="independent"
    val end = paper.getLong("ends_at")
    val serverAtReceipt = remember(initial) { initial.optDouble("server_now", System.currentTimeMillis() / 1000.0) }
    val receivedAt = remember(initial) { SystemClock.elapsedRealtime() }
    fun serverTime() = serverAtReceipt + (SystemClock.elapsedRealtime() - receivedAt) / 1000.0
    var now by remember(initial) { mutableDoubleStateOf(serverTime()) }
    val editable = paper.getString("state") == "practice" || (paper.getString("state") == "active" && now < end)
    val dirty = answers != paper.examAnswers()
    val result = paper.optJSONObject("result")
    val scroll=rememberScrollState(returnY)
    var activeQuestion by rememberSaveable(id) { mutableIntStateOf(returnIndex.coerceIn(answers.indices)) }
    val i = activeQuestion
    var attempt by rememberSaveable(id,i){mutableStateOf(UUID.randomUUID().toString())}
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
                if (current.getString("state") !in listOf("active","practice")) {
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
        val first=paper.optJSONObject("result")?.getJSONArray("items")?.objects()?.indexOfFirst{
            it.optBoolean("pending") || it.optInt("points")<it.optInt("max_points")
        } ?: 0
        activeQuestion=first.coerceAtLeast(0)
        scroll.scrollTo(0)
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
    val marks=result?.getJSONArray("items")?.objects().orEmpty()
    val provisional=marks.any { it.optBoolean("pending") }
    val grade=marks.getOrNull(i)
    val timedOut=paper.optBoolean("timed_out") && !practice
    val item=paper.getJSONArray("questions").getJSONObject(i)
    val data=paper.getJSONArray("question_data").getJSONObject(i)
    val options=data.optJSONArray("options")?:JSONArray()
    val qid=data.getString("id")
    val savedAnswers=paper.examAnswers()
    val title=paper.optionalText("title")?:paper.getString("topic")
    fun study(s:JSONObject)=openStudy(s,scroll.value,i)
    fun askAbout(onlyThis:Boolean){
        val link=JSONObject().put("paper",id)
        if(onlyThis)link.put("question",qid)
        val name=if(onlyThis)(if(practice)"复练" else "试卷")+" · 第 "+(i+1)+" 题" else "整卷复盘"
        ask(JSONObject().put("exam_ref",link).put("exam_label",name))
    }
    fun again()=act {
        making=true
        try{
            val exercise=client.workspace("exams/$id/questions/$qid/practice","POST",JSONObject().put("id",attempt))
            switchPaper(exercise as JSONObject)
        }finally{making=false}
    }
    fun move(to:Int){
        if(busy || to !in answers.indices)return
        if(editable&&unsavedInk.isNotEmpty()) {
            error="手写步骤还在同步，请稍后切题。";return
        }
        if(!conflict&&!dirty)error=""
        if(to!=activeQuestion)dismissQuestion()
        activeQuestion=to
        confirm=false
        scope.launch{scroll.scrollTo(0)}
    }
    val missing=answers.indices.filter(::missing)
    val notice=when{
        result!=null -> ""
        !editable -> if(paper.optString("state")=="submitted")"已交卷，等待批改" else "已到时，按限时内保存的答案批改"
        unsavedInk.isNotEmpty() -> "手写同步中…"
        dirty -> "草稿待保存"
        answers.size>missing.size -> "已答 "+(answers.size-missing.size)+" / "+answers.size+" · 草稿已保存"
        practice -> "这次练习不计入原卷"
        independent -> "独立作答 · 离开后继续计时"
        else -> "离开后继续计时"
    }
    BackHandler { if(confirm)confirm=false else leave() }
    CalmSecondaryPage(if(practice)"错题复练" else "模拟考试", ::leave, status, actions={
        val seconds = ceil(end - now).toLong().coerceIn(0L, 60L * paper.getInt("minutes"))
        if(result!=null && grade!=null) {
            val label=when {
                answers.size==1 -> examItemStatus(grade,i in missing,timedOut)
                missing.isNotEmpty() -> missing.size.toString()+if(timedOut)" 题超时未答" else " 题未答"
                else -> ""
            }
            if(label.isNotEmpty())Text(label,Modifier.padding(end=10.dp),fontSize=14.sp,fontWeight=FontWeight.Medium,
                color=if(label=="正确") Color(0xff15715a) else Color(0xff97501f))
        }
        Text(when {
            result != null -> (if(provisional)"暂定 " else "得分 ") + "${result.getInt("total")} / ${result.getInt("max_points")}"
            practice -> "不限时"
            editable -> String.format(Locale.ROOT, "剩余 %02d:%02d", seconds / 60, seconds % 60)
            paper.getString("state") == "submitted" -> "已交卷"
            else -> "已到时"
        },color=CalmBlue,fontSize=15.sp)
    }) {
      Box(Modifier.fillMaxSize().imePadding(),contentAlignment=Alignment.TopCenter) {
        Column(Modifier.widthIn(max=740.dp).fillMaxSize()) {
          ExamIndex(answers.size,i,result,{number->number in missing},::move)
          Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(scroll).padding(20.dp),
              verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Text(title,fontSize=18.sp,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
            if(notice.isNotEmpty())Text(notice,color=CalmMuted,fontSize=13.sp)
            if(answers.size>1||result==null) {
                val kind=if(options.length()==0)"" else if(data.optBoolean("multiple"))"多选 · " else "单选 · "
                val statusLabel=if(grade!=null)examItemStatus(grade,i in missing,timedOut)+" · " else ""
                Text("第 "+(i+1)+" 题 · "+kind+statusLabel+(if(grade!=null)grade.optInt("points").toString()+" / " else "")+
                    item.getInt("points")+" 分",color=CalmMuted,fontSize=14.sp)
            }
            key(qid) {
                ExamText(item.getString("prompt"))
                ExamAnswers(options,data.optBoolean("multiple"),answers[i],editable,busy,i+1){ answer->
                    answers=ArrayList(answers).apply{set(i,answer)}
                }
                ExamWriting(client,id,data,editable,{pending->
                    if(pending)unsavedInk[i]=true else unsavedInk.remove(i)
                }){updateQuestion(i,it)}
                if(!independent && editable)ExamGuidance(data.optJSONObject("help"),busy){kind->
                    act{
                        val path="exams/$id/questions/$qid/help"
                        updateQuestion(i,client.workspace(path,"POST",JSONObject().put("kind",kind)) as JSONObject)
                    }
                }
                val response=savedAnswers[i].ifBlank{if(i in missing)"未作答" else "见本题手写步骤"}
                if(grade!=null) {
                    val origin=data.optJSONObject("source")?:paper.optJSONObject("source")
                    ExamFeedback(response,grade,origin,busy,making,::study,{askAbout(true)},::again)
                    if(WaveTrial.terms(item.getString("prompt")).isNotEmpty())OutlinedButton(onClick={
                        wave=JSONObject().put("title","第 "+(i+1)+" 题").put("id",qid)
                            .put("source",origin).put("text",item.getString("prompt")).put("back","返回第 "+(i+1)+" 题")
                    }){Text("用本题的波形验证")}
                }else if(!editable)ExamText(response)
            }
            if(result!=null&&!practice){
                CalmDivider()
                ExamSummary(paper,result,busy,::study,{askAbout(false)}){teacher->
                    act {
                        paper=client.workspace("exams/$id/calibrate","POST",JSONObject().put("official_result",teacher)) as JSONObject
                    }
                }
            }
          }
          if (error.isNotEmpty() || conflict && editable) {
            Column(Modifier.fillMaxWidth().padding(horizontal=16.dp)){
                Text(error.ifBlank { "另一台设备已修改答案，请先核对草稿。" },color=MaterialTheme.colorScheme.error)
                if (conflict && editable) TextButton(enabled = !busy, onClick = { act {
                    paper = client.workspace("exams/$id") as JSONObject
                    answers = ArrayList(paper.examAnswers()); baseRevision = paper.getInt("revision"); conflict = false
                } }) { Text("改用另一台设备的答案") }
                else if (editable && dirty) TextButton(enabled = !busy, onClick = { act { flush() } }) { Text("重试同步") }
            }
          }
          if(answers.size>1 || practice || result==null) ExamControls(
              i,answers.lastIndex,practice,editable,result==null,confirm,conflict,missing,busy,
              editable && unsavedInk.isNotEmpty(), ::move,::leave,
              {confirm=it},{confirm=false; if(conflict)back() else submit()})
        }
      }
    }
}

@Composable
private fun ExamControls(index:Int,last:Int,practice:Boolean,editable:Boolean,submitNeeded:Boolean,
    confirming:Boolean,conflict:Boolean,missing:List<Int>,busy:Boolean,ink:Boolean,move:(Int)->Unit,leave:()->Unit,
    confirm:(Boolean)->Unit,submit:()->Unit) {
    CalmDivider()
    Column(Modifier.fillMaxWidth().padding(horizontal=14.dp,vertical=8.dp)){
        if(confirming) {
            Text(when {
                conflict -> "放弃本机未同步的修改，保留另一台设备上的答案？"
                missing.isEmpty()->"交卷后不能修改答案。"
                else->"第 "+missing.joinToString("、"){(it+1).toString()}+" 题还没作答。"
            },color=CalmMuted,fontSize=14.sp,maxLines=3,overflow=TextOverflow.Ellipsis)
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                TextButton(onClick={confirm(false); if(!conflict&&missing.isNotEmpty())move(missing.first())}){
                    Text(if(conflict)"取消" else if(missing.isNotEmpty())"去补答" else "继续作答")
                }
                Button(onClick=submit,enabled=!ink&&!busy){
                    Text(if(conflict)"放弃并返回" else if(missing.isNotEmpty())"仍然交卷" else "确认交卷")
                }
            }
        } else Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(8.dp)){
            if(index>0)TextButton(onClick={move(index-1)},enabled=!busy,contentPadding=PaddingValues(6.dp)){Text("上一题")}
            if(practice)TextButton(onClick=leave,enabled=!busy){Text("回到原题")}
            Spacer(Modifier.weight(1f))
            if(submitNeeded){
                val send={if(!practice&&editable)confirm(true) else submit()}
                val enabled=!busy&&(!editable||!conflict&&!ink)
                if(index<last)TextButton(onClick=send,enabled=enabled){Text("交卷")}
                else Button(onClick=send,enabled=enabled){
                    Text(when{
                        busy -> "处理中…"
                        practice -> "核对答案"
                        editable -> "交卷并批改"
                        else -> "查看批改"
                    })
                }
            }
            if(index<last)Button(enabled=!busy,onClick={move(index+1)}){Text("下一题")}
        }
    }
}

@Composable
private fun ExamSummary(paper:JSONObject,result:JSONObject,busy:Boolean,open:(JSONObject)->Unit,ask:()->Unit,
    calibrate:(String)->Unit){
    val items=result.getJSONArray("items").objects()
    val saved=paper.examAnswers()
    var teacher by rememberSaveable { mutableStateOf("") }
    ExamDisclosure(if(items.size>1)"整卷复盘" else "复盘与订正"){
        ExamText(result.getString("next_step"))
        val review=paper.getJSONArray("questions").objects().mapIndexedNotNull{index,q->
            val mark=items[index]
            if(mark.optInt("points")==mark.optInt("max_points")&&!mark.optBoolean("pending"))null
            else {
                val hasInk=(paper.getJSONArray("question_data").getJSONObject(index).optJSONArray("strokes")?.length()?:0)>0
                "第 "+(index+1)+" 题\n"+q.getString("prompt")+"\n\n我的作答："+saved[index].ifBlank {
                    if(hasInk)"见原卷手写步骤，待复核" else "未作答"
                }+"\n\n批改："+mark.getString("feedback")
            }
        }.joinToString("\n\n")
        if(review.isNotBlank())OutlinedButton(onClick={
            val title=paper.optionalText("title")?:paper.getString("topic")
            val draft=JSONObject().put("note_id","new").put("draft_title",(title+" · 自测复盘").take(200))
                .put("draft_content",(review+"\n\n"+result.getString("next_step")).take(64000))
            paper.optJSONObject("source")?.optionalText("course_id")?.let{draft.put("course_id",it)}
            open(draft)
        }){Text("保存错题到笔记")}
        if(items.size>1)OutlinedButton(onClick=ask){Text("带着试卷问阿蓝")}
        paper.optJSONObject("calibration")?.let {
            Text("核对老师批改",fontWeight=FontWeight.Medium)
            ExamText(it.getString("explanation"))
            ExamText(it.getString("next_step"))
        }
        ExamDisclosure("对照老师的批改"){
            OutlinedTextField(teacher,{teacher=it.take(8000)},label={Text("老师的实际反馈")},modifier=Modifier.fillMaxWidth())
            Button(enabled=!busy&&teacher.isNotBlank(),onClick={calibrate(teacher.trim())}){
                Text(if(busy)"核对中…" else "核对差异")
            }
        }
    }
}
