package dev.learning.agent

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.ui.platform.testTag
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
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
internal fun FollowQueue(client:Client, read:(JSONObject)->Unit, exam:(String)->Unit, report:(String,String)->Unit) {
    val scope=rememberCoroutineScope()
    var items by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var busy by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var applied by remember { mutableStateOf("") }
    var old by rememberSaveable { mutableStateOf(false) }
    var expanded by rememberSaveable { mutableStateOf("") }
    var revision by remember { mutableIntStateOf(0) }
    var last by remember { mutableStateOf("") }
    LaunchedEffect(client,revision,busy) {
        if(busy.isNotEmpty()) return@LaunchedEffect
        while(true) {
            try {items=(client.apiCall(QUEUE) as JSONArray).objects()}
            catch (e:CancellationException){throw e}
            catch(_:Exception){error="跟进记录暂时未能刷新"}
            delay(20_000)
        }
    }
    fun act(card:JSONObject,op:String,answers:JSONArray?=null){
        if(busy.isNotEmpty())return
        val id=card.getString("key")
        busy=id
        error=""
        scope.launch {
            try {
                if(op=="note"){
                    val ref=card.getJSONObject("source")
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
                    if(op=="start" || op=="submit"){expanded=id;if(op=="submit")old=true}
                    if(op in setOf("later","ignored","done")){last=id;expanded=""}else last=""
                }
            }catch(e:CancellationException){throw e}
            catch(e:Exception){error=e.message?:"操作未保存，请重试"}
            finally{busy=""}
        }
    }
    if(error.isNotBlank())TextButton(onClick={error="";revision++}){Text("$error · 刷新")}
    if(items.isEmpty())return
    val previous=items.filter{it.optString("status")!="active"}
    val active=items-previous.toSet()
    if(active.isNotEmpty())Text("待跟进",fontWeight=FontWeight.SemiBold,fontSize=18.sp)
    @Composable fun render(card:JSONObject) {
        val kind=card.getString("kind")
        val id=card.getString("key")
        val locked=busy.isNotBlank()
        val completed=card.optString("status")!="active"
        val source=card.optJSONObject("source")
        val q=card.optJSONArray("questions")
        val result=card.optJSONObject("result")?.optJSONArray("answers")
        key(id) {
            Column(Modifier.fillMaxWidth().padding(vertical=12.dp)){
                Text(card.getString("title"),fontSize=17.sp,fontWeight=FontWeight.Medium)
                val reason=card.getString("reason")
                if(kind=="check"){
                    TextButton(onClick={expanded=if(expanded==id)"" else id}){Text(if(expanded==id)"收起记录" else "核对记录")}
                    if(expanded==id)LearningText(reason)
                }else Text(reason,color=CalmMuted,fontSize=14.sp,lineHeight=22.sp)
                if(kind=="research")card.optionalText("run")?.let { run ->
                    key(run){FollowResearchProgress(client,run,card.optString("updated"))}
                }
                @OptIn(ExperimentalLayoutApi::class)
                FlowRow(modifier=Modifier.fillMaxWidth()){
                    card.optionalText("book")?.let { b ->
                        TextButton(onClick={read(JSONObject().put("book_id",b).put("pageId",card.optionalText("pageId")))}){Text("回到原稿")}
                    }
                    source?.optionalText("recording_id")?.let {
                        TextButton(onClick={ read(JSONObject(source,arrayOf("recording_id","course_id","segment","start_ms"))) }) {
                            Text("回听原声")
                        }
                    }
                    source?.optionalText("asset_id")?.let {
                        TextButton(onClick={ read(JSONObject(source,arrayOf("asset_id","course_id","name","page"))) }) {
                            Text("打开课件")
                        }
                    }
                    if(kind=="question")TextButton(enabled=!locked&&applied!=id,onClick={act(card,"note")}){Text(if(applied==id)"已存入笔记" else "存为笔记")}
                    if(kind=="exam")TextButton(onClick={exam(card.getString("exam"))}){Text("回到考试")}
                    if(kind=="research"){
                        when(card.optString("state")){
                            "failed","cancelled","interrupted" -> TextButton(enabled=!locked,onClick={act(card,"retry")}){Text("重试研究")}
                            "running","recovering","waiting_input","queued" -> TextButton(enabled=!locked,onClick={act(card,"cancel")}){Text("取消研究")}
                            else -> Unit
                        }
                    }
                    if(kind=="practice")TextButton(enabled=!locked,onClick={
                        if(q==null)act(card,"start") else expanded=if(expanded==id)"" else id
                    }){Text(when{busy==id -> "正在处理…";expanded==id -> "收起";result!=null -> "查看作答";q==null -> "试两道新题";else->"继续作答"})}
                }
                // Failed and stopped runs can also have an assistant message ID.
                if(kind=="research" && card.optString("state")=="completed")card.optionalText("report")?.let { msg ->
                    card.optionalText("conversation")?.let { conversation ->
                        TextButton(onClick={report(conversation,msg)}){Text("打开研究报告")}
                    }
                }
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
                if(kind!="exam"&&result==null) Row {
                    val options=if(completed)listOf("active" to "撤销") else listOf("later" to "明天再看","done" to "完成","ignored" to "忽略")
                    options.forEach{(op,label)->TextButton(enabled=!locked,onClick={act(card,op)}){Text(label,color=CalmMuted)}}
                }
            }
            HorizontalDivider()
        }
    }
    active.forEach { render(it) }
    previous.firstOrNull{it.getString("key")==last}?.let{card->TextButton(onClick={act(card,"active")}){Text("撤销上一步")}}
    if(previous.isNotEmpty()){
        TextButton(onClick={old=!old}){Text((if(old)"收起" else "已处理与稍后")+" · "+previous.size)}
        if(old)previous.forEach { render(it) }
    }
}
