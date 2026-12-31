package dev.learning.agent

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.ui.platform.testTag
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

private const val QUEUE="workspace/continuations"

private data class QueueAction(val label:String,val enabled:Boolean=true,val click:()->Unit)

@OptIn(ExperimentalLayoutApi::class)
@Composable private fun QueueActions(kind:String,actions:List<QueueAction>,decisions:List<QueueAction>) {
    val extra=actions.drop(2)
    FlowRow(Modifier.fillMaxWidth().padding(top=5.dp),horizontalArrangement=Arrangement.spacedBy(6.dp)) {
        actions.firstOrNull()?.let { action ->
            FilledTonalButton(enabled=action.enabled,onClick=action.click,shape=RoundedCornerShape(12.dp),
                contentPadding=PaddingValues(horizontal=14.dp,vertical=8.dp),
                colors=ButtonDefaults.filledTonalButtonColors(containerColor=Color(0xFFEDF2F9),contentColor=Color(0xFF2C476F))) {
                Text(action.label)
            }
        }
        actions.getOrNull(1)?.let { action ->
            TextButton(enabled=action.enabled,onClick=action.click,colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)) {
                Text(action.label)
            }
        }
        if(extra.isNotEmpty() || decisions.isNotEmpty()) Box(Modifier.testTag("follow-actions-$kind")) {
            var open by remember { mutableStateOf(false) }
            CalmIcon("more","更多跟进操作"){open=true}
            DropdownMenu(expanded=open,onDismissRequest={open=false}) {
                (extra+decisions).forEachIndexed { index,action ->
                    if(index>0 && index==extra.size)HorizontalDivider()
                    DropdownMenuItem(enabled=action.enabled,text={Text(action.label)},onClick={open=false;action.click()})
                }
            }
        }
    }
}

@Composable private fun FollowResearchProgress(client:Client,run:String,updated:String) {
    var open by rememberSaveable(run) { mutableStateOf(false) }
    TextButton(onClick={open=!open}) { Text(if(open)"收起材料与进度" else "材料与进度") }
    if(!open)return
    var attempt by remember { mutableIntStateOf(0) }
    var details by remember(run) { mutableStateOf<JSONObject?>(null) }
    var failed by remember(run) { mutableStateOf(false) }
    LaunchedEffect(client,run,updated,attempt) {
        failed=false
        try {
            val result=client.apiCall("agent/runs/$run") as JSONObject
            check(result.getString("id")==run)
            details=result
        } catch(e:CancellationException){throw e}
        catch(_:Exception){failed=true}
    }
    val data=details
    when {
        failed -> TextButton(onClick={attempt++}){Text("进度暂不可用 · 重新读取")}
        data==null -> Text("正在读取研究进度…",color=CalmMuted)
        else -> {
            data.optionalText("error")?.let { Text(displayChatNotice(it),color=MaterialTheme.colorScheme.error) }
            val progress=data.optJSONObject("research_progress")
            if(progress==null)Text("暂无详细进度记录。",color=CalmMuted)
            else {
                Text(progress.optString("stage"),fontWeight=FontWeight.Medium)
                ResearchProgressDetails(progress)
            }
        }
    }
}

@Composable
internal fun FollowQueue(client:Client, read:(JSONObject)->Unit, exam:(String)->Unit, report:(String,String)->Unit,
    recordings:List<LocalRecording> = emptyList(),historyMode:Boolean=false,
    askMarked:(JSONObject)->Unit={},reminder:(String)->NoticeReminder={ NoticeReminder("提醒暂不可用") },onQuestions:(Set<String>)->Unit = {}) {
    val recordingsById=remember(recordings){recordings.associateBy{it.id}}
    val scope=rememberCoroutineScope()
    var items by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var loaded by remember(client) { mutableStateOf(false) }
    var busy by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var applied by remember { mutableStateOf("") }
    var justGraded by rememberSaveable { mutableStateOf("") }
    var expanded by rememberSaveable { mutableStateOf("") }
    var revision by remember { mutableIntStateOf(0) }
    var last by remember { mutableStateOf("") }
    LaunchedEffect(client,revision,busy) {
        if(busy.isNotEmpty()) return@LaunchedEffect
        while(true) {
            try {items=(client.apiCall(QUEUE) as JSONArray).objects();loaded=true}
            catch (e:CancellationException){throw e}
            catch(_:Exception){error="跟进记录暂时未能刷新";loaded=true}
            delay(if(items.any{it.optString("kind")=="semester" && it.optString("state") in listOf("running","queued","cancelling","recovering")})3_000L else 20_000L)
        }
    }
    LaunchedEffect(items,loaded) {
        if(loaded)onQuestions(items.filter { it.optString("kind")=="question" }
            .mapNotNull{it.optJSONObject("source")?.optionalText("recording_id")}.toSet())
    }
    fun act(card:JSONObject,op:String,answers:JSONArray?=null){
        if(busy.isNotEmpty())return
        val id=card.getString("key")
        busy=id
        error=""
        scope.launch {
            try {
                if(op=="note"){
                    val ref=card.optJSONObject("mark")?:card.getJSONObject("source")
                    val source=JSONObject()
                    listOf("recording_id","segment","course_id").forEach{ k -> if(!ref.isNull(k))source.put(k,ref.get(k)) }
                    client.apiCall("workspace/notes","POST",JSONObject().put("id",UUID.randomUUID().toString())
                        .put("title",card.getString("title")).put("content",card.getString("reason")).put("source",source))
                    applied=id
                } else {
                    val res=client.apiCall("$QUEUE/$id","POST",JSONObject().put("op",op).put("answers",answers)) as? JSONObject
                    // Research commands return a run or an acknowledgement, not
                    // the replacement card. A retry also allocates a new key.
                    if(op=="cancel"||op=="retry")revision++
                    if(res?.optionalText("key")==id)items=items.map { if(it.optString("key")==id)res else it }
                    if(op=="start" || op=="submit"){expanded=id;if(op=="submit")justGraded=id}
                    if(op in setOf("later","ignored","done")){last=id;expanded=""}else last=""
                }
            }catch(e:CancellationException){throw e}
            catch(e:Exception){error=e.message?:"操作未保存，请重试"}
            finally{busy=""}
        }
    }
    if(error.isNotBlank())TextButton(onClick={error="";revision++}){Text("$error · 刷新")}
    val previous=items.filter{it.optString("status")!="active"}
    val active=items.filter{it.optString("status")=="active"||it.optString("key")==justGraded}
    if(historyMode&&loaded&&previous.isEmpty())Text("还没有收起或处理过的事项。",color=CalmMuted)
    if(items.isEmpty())return
    @Composable fun render(card:JSONObject) {
        val kind=card.getString("kind")
        val id=card.getString("key")
        val locked=busy.isNotBlank()
        val completed=card.optString("status")!="active"
        val source=card.optJSONObject("source")
        val q=card.optJSONArray("questions")
        val result=card.optJSONObject("result")?.optJSONArray("answers")
        key(id) {
            if(kind=="lesson_change"){
                LessonChange(client,card.getJSONObject("change"),brief=true){revision++}
            }else if(kind=="notice"){
                NoticeHistory(card,read){entry,op->act(entry,op)}
            }else if(kind=="question"||kind=="semester"&&card.optionalText("note_id")!=null&&card.optString("state")=="completed"){
                FollowEntry(card,read,askMarked,applied==id){entry,op->act(entry,op)}
            }else Column(Modifier.fillMaxWidth().padding(vertical=12.dp)){
                val reason=card.getString("reason").trim()
                // Only the server's optional related explanation is secondary. A question can span several lines.
                val marker="\n可能相关 · "
                val question=reason.substringBefore(marker).takeIf{kind=="question" && it.isNotBlank()}
                val explanation=if(question==null)reason else reason.removePrefix(question).trim()
                Text(question ?: card.getString("title"),fontSize=17.sp,fontWeight=FontWeight.Medium)
                source?.optionalText("recording_id")?.let { recording ->
                    val local=recordingsById[recording]
                    val lesson=client.timetable.firstOrNull { it.optString("id")==local?.lessonId }
                    val stamp=local?.createdAt?.takeIf{it>0} ?: lesson?.optLong("starts")?.takeIf{it>0}?.times(1000)
                    val location=listOfNotNull(
                        source.optionalText("course") ?: local?.course ?: lesson?.optionalText("course"),
                        stamp?.let { java.text.SimpleDateFormat("M月d日 HH:mm",java.util.Locale.CHINA).format(java.util.Date(it)) },
                        if(source.has("start_ms"))"录音 "+recordingClock(source.optLong("start_ms")) else null
                    ).joinToString(" · ")
                    if(location.isNotEmpty())Text(location,Modifier.padding(vertical=4.dp),fontSize=13.sp,color=CalmMuted)
                }
                if(kind=="check"){
                    if(expanded==id)LearningText(reason)
                }else if(explanation.isNotBlank())Text(explanation,color=CalmMuted,fontSize=14.sp,lineHeight=22.sp)
                if(kind=="research"||kind=="semester")card.optionalText("run")?.let { run ->
                    key(run){FollowResearchProgress(client,run,card.optString("updated"))}
                }
                val actions=buildList {
                    if(kind=="check")add(QueueAction(if(expanded==id)"收起记录" else "核对记录") {
                        expanded=if(expanded==id)"" else id
                    })
                    if(kind=="practice"){
                        val label=when{busy==id -> "正在处理…";expanded==id -> "收起";result!=null -> "查看作答";q==null -> "试两道新题";else->"继续作答"}
                        add(QueueAction(label,!locked) {
                            if(q==null)act(card,"start") else expanded=if(expanded==id)"" else id
                        })
                    }
                    if(kind=="exam"){
                        val closed=card.optString("state") in listOf("expired","submitted")
                        add(QueueAction(if(closed)"查看试卷" else "继续作答"){exam(card.getString("exam"))})
                    }
                    if(kind=="semester"){
                        when(card.optString("state")){
                            "failed","cancelled","interrupted"->add(QueueAction("重新整理",!locked){act(card,"retry")})
                            "running","recovering","queued"->if(!card.optBoolean("committing"))add(QueueAction("停止整理",!locked){act(card,"cancel")})
                            "completed"->{
                                val note=card.optionalText("note_id")
                                if(note!=null)add(QueueAction("打开课程笔记"){
                                    read(JSONObject().put("note_id",note).put("course_id",card.optString("course_id")))
                                })
                                else card.optionalText("message_id")?.let { msg->
                                    add(QueueAction("查看整理结果"){
                                        read(JSONObject().put("message_id",msg).put("conversation_id",card.optString("conversation")))
                                    })
                                }
                            }
                        }
                    }
                    if(kind=="research"){
                        when(card.optString("state")){
                            "failed","cancelled","interrupted" -> add(QueueAction("重试研究",!locked){act(card,"retry")})
                            "running","recovering","waiting_input","queued" -> add(QueueAction("取消研究",!locked){act(card,"cancel")})
                            "completed" -> card.optionalText("report")?.let { msg ->
                                card.optionalText("conversation")?.let { conversation ->
                                    add(QueueAction("打开研究报告"){report(conversation,msg)})
                                }
                            }
                        }
                    }
                    card.optionalText("book")?.let { b ->
                        add(QueueAction("回到原稿") {read(JSONObject().put("book_id",b).put("pageId",card.optionalText("pageId")))})
                    }
                    source?.optionalText("recording_id")?.let {
                        add(QueueAction("回听原声"){read(JSONObject(source,arrayOf("recording_id","course_id","segment","start_ms")))})
                    }
                    source?.optionalText("asset_id")?.let {
                        add(QueueAction("打开课件"){read(JSONObject(source,arrayOf("asset_id","course_id","name","page")))})
                    }
                    if(kind=="question")add(QueueAction(if(applied==id)"已存入笔记" else "存为笔记",!locked&&applied!=id){act(card,"note")})
                    if(kind!="exam" && result==null && completed)add(QueueAction("撤销",!locked){act(card,"active")})
                }
                val decisions=if(kind!="exam" && result==null && !completed && (kind!="semester"||card.optString("state") in listOf("completed","failed","interrupted","cancelled")))
                    listOf("done" to "完成","later" to "明天再看","ignored" to "忽略").map{(op,label)->
                        QueueAction(label,!locked){act(card,op)}
                    } else emptyList()
                QueueActions(kind,actions,decisions)
                if(expanded==id && q!=null) {
                    var draft by rememberSaveable(id) { mutableStateOf(listOf("-1","","-1","")) }
                    for(n in 0..1){
                        val problem=q.getJSONObject(n)
                        val graded=result?.getJSONObject(n)
                        Text((n+1).toString()+". "+problem.getString("prompt"),modifier=Modifier.padding(vertical=6.dp))
                        for(j in 0..2){
                            val selected=(graded?.optInt("pick")?:draft[n*2].toInt())==j
                            Row(Modifier.fillMaxWidth().testTag("practice-choice-$n-$j").clickable(enabled=!locked&&graded==null){
                                draft=draft.toMutableList().apply{set(n*2,j.toString())}
                            }.heightIn(min=44.dp),verticalAlignment=Alignment.CenterVertically){
                                RadioButton(selected,onClick=null)
                                Text(problem.getJSONArray("choices").getString(j),Modifier.padding(start=10.dp))
                            }
                        }
                        if(graded!=null){
                            Text("你的理由 · "+graded.getString("reason"))
                            Text((if(graded.getBoolean("correct"))"判断正确 · " else "再看看 · ")+graded.getString("explanation"))
                        } else OutlinedTextField(draft[n*2+1],{draft=draft.toMutableList().apply{set(n*2+1,it.take(1500))}},
                            modifier=Modifier.fillMaxWidth().testTag("practice-reason-$n"),enabled=!locked,label={Text("为什么这样判断？")})
                    }
                    if(result==null)Button(enabled=!locked&&draft.none{it.isBlank()||it=="-1"},onClick={
                        val answers=JSONArray()
                        for(n in 0..1)answers.put(JSONObject().put("pick",draft[n*2].toInt()).put("reason",draft[n*2+1]))
                        act(card,"submit",answers)
                    }){Text("核对两题")}
                }
            }
            HorizontalDivider()
        }
    }
    if(historyMode){previous.forEach { render(it) };return}
    val (notices,other)=active.partition { it.optString("kind")=="notice" }
    notices.groupBy{it.optString("course_id")+"-"+it.optString("day")}.forEach{ (id,entries) ->
        key(id){FollowDate(entries,read,reminder){card,op->act(card,op)}}
    }
    previous.firstOrNull{it.getString("key")==last}?.let{card->
        Row(verticalAlignment=Alignment.CenterVertically){
            Text(if(card.optString("action")=="homework"&&card.optString("status")=="done")"作业已标为已交" else "跟进已更新",color=CalmMuted)
            TextButton(onClick={act(card,"active")}){Text("撤销")}
        }
    }
    val (finished,open)=other.partition { it.optString("state")=="completed" }
    val (review,jobs)=open.partition{
        it.optString("kind") in listOf("question","practice") ||
                (it.optString("kind")=="exam" && it.optString("state") in listOf("expired","submitted"))
    }
    listOf("进行中" to jobs,"值得回看" to review,"刚刚完成" to finished).forEach{(title,entries)->
        if(entries.isNotEmpty()){
            Text(title,modifier=Modifier.padding(top=17.dp,bottom=4.dp),fontWeight=FontWeight.SemiBold,fontSize=17.sp)
            entries.forEach{render(it)}
        }
    }
}
