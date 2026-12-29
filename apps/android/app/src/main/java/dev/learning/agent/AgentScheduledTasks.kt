package dev.learning.agent

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.text.DateFormat
import java.time.Instant
import java.util.Calendar
import java.util.Date
import java.util.TimeZone
import java.util.UUID

private fun repeatLabel(days: Int) = when (days) {
    0 -> "仅一次"
    1 -> "每天"
    7 -> "每周"
    14 -> "每两周"
    else -> "每隔 $days 天"
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun AgentScheduledTasks(client: Client, open: (String, String) -> Unit, revision: Int, header:Boolean=false) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var jobs by remember { mutableStateOf(emptyList<JSONObject>()) }
    var selected by remember { mutableStateOf<JSONObject?>(null) }
    var editing by remember { mutableStateOf(false) }
    var title by remember { mutableStateOf("") }
    var text by remember { mutableStateOf("") }
    var due by remember { mutableLongStateOf(0) }
    var repeatDays by remember { mutableIntStateOf(0) }
    var repeatMenu by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var formId by remember { mutableStateOf(UUID.randomUUID().toString()) }
    var commandKey by remember { mutableStateOf("") }
    var commandId by remember { mutableStateOf("") }
    var request by remember { mutableIntStateOf(0) }
    suspend fun refresh() {
        val generation = ++request
        val next = client.agentGet("schedules").objects()
        if (generation != request) return
        jobs = next
        if (!editing) selected = selected?.let { old -> next.find { it.getString("id") == old.getString("id") } }
    }
    fun status(job: JSONObject): String {
        val state = job.optJSONObject("state")?.optString("last_status").orEmpty()
        val days = job.optJSONObject("schedule")?.optInt("repeat_every_days") ?: 0
        return when {
            state == "running" -> "正在处理"
            !job.optBoolean("enabled") -> "已暂停"
            state == "error" -> "这次运行未成功"
            days > 0 -> {
                val next = runCatching { Date.from(Instant.parse(job.getJSONObject("state").getString("next_run_at"))) }.getOrNull()
                repeatLabel(days) + (next?.let { " · 下次 " + DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(it) } ?: "")
            }
            state == "success" -> "已运行，查看结果"
            else -> runCatching { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date.from(Instant.parse(job.getJSONObject("schedule").getString("run_at")))) }.getOrDefault("已安排")
        }
    }
    fun operation(path: String, method: String, body: JSONObject) {
        if (busy) return
        busy = true; error = ""
        scope.launch {
            try {
                var run = client.apiCall("agent/$path", method, body) as JSONObject
                var count = 0
                while (run.optString("state") !in listOf("completed", "failed", "cancelled", "interrupted") && count++ < 100) {
                    delay(200)
                    run = client.apiCall("agent/runs/${run.getString("id")}") as JSONObject
                }
                check(run.optString("state") == "completed") { run.optString("error").ifBlank { "正在核对设置，请稍后刷新任务列表" } }
                refresh(); selected = null; editing = false
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { error = e.message ?: "任务设置未能确认，请重试" }
            finally { busy = false }
        }
    }
    fun edit(job: JSONObject?) {
        formId = UUID.randomUUID().toString(); selected = job
        title = job?.optString("title").orEmpty(); text = job?.optString("text").orEmpty()
        val next = job?.optJSONObject("state")?.optString("next_run_at")?.takeUnless { it.isBlank() || it == "null" }
        due = runCatching { Instant.parse(next ?: job?.optJSONObject("schedule")?.optString("run_at")).toEpochMilli() }.getOrDefault(0)
        repeatDays = job?.optJSONObject("schedule")?.optInt("repeat_every_days") ?: 0
        repeatMenu = false
        editing = true; error = ""
    }
    LaunchedEffect(revision) {
        while (true) {
            try { refresh() } catch (e: CancellationException) { throw e } catch (e: Exception) { error = "任务暂时无法读取，请稍后重试。" }
            delay(10000)
        }
    }
    Column(Modifier.fillMaxWidth()) {
        if(header && jobs.isNotEmpty()) Text("已安排",style=MaterialTheme.typography.titleMedium)
        jobs.forEach { job ->
            Column(Modifier.fillMaxWidth().clickable { selected=job; editing=false; error="" }.padding(vertical=18.dp)) {
                Text(job.optString("title"),fontSize=17.sp)
                Text("阿蓝执行 · "+status(job),color=CalmMuted,fontSize=14.sp,modifier=Modifier.padding(top=8.dp))
            }
            HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
        }
        if (error.isNotBlank()) Text(error,color=MaterialTheme.colorScheme.error,fontSize=13.sp)
    }
    if (selected != null || editing) ModalBottomSheet(onDismissRequest={if(!busy){selected=null;editing=false}},
        sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),containerColor=MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding().padding(24.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Text(if(editing) "安排任务" else selected!!.optString("title"),fontSize=21.sp,fontWeight=FontWeight.SemiBold)
            if (editing) {
                OutlinedTextField(title,{if(it.length<=160)title=it},label={Text("任务名称")},modifier=Modifier.fillMaxWidth(),enabled=!busy)
                OutlinedTextField(text,{if(it.length<=8000)text=it},label={Text("让阿蓝做什么")},minLines=3,modifier=Modifier.fillMaxWidth(),enabled=!busy)
                TextButton(enabled=!busy,onClick={
                    val cal=Calendar.getInstance().apply{if(due>0)timeInMillis=due}
                    DatePickerDialog(context,{_,y,m,d->cal.set(y,m,d);TimePickerDialog(context,{_,h,min->cal.set(Calendar.HOUR_OF_DAY,h);cal.set(Calendar.MINUTE,min);cal.set(Calendar.SECOND,0);cal.set(Calendar.MILLISECOND,0);due=cal.timeInMillis},cal.get(Calendar.HOUR_OF_DAY),cal.get(Calendar.MINUTE),true).show()},cal.get(Calendar.YEAR),cal.get(Calendar.MONTH),cal.get(Calendar.DAY_OF_MONTH)).show()
                }){Text(if(due>0)DateFormat.getDateTimeInstance().format(Date(due)) else "选择执行时间")}
                Box {
                    TextButton(enabled=!busy,onClick={repeatMenu=true}) { Text("重复 · " + repeatLabel(repeatDays)) }
                    DropdownMenu(expanded=repeatMenu,onDismissRequest={repeatMenu=false}) {
                        listOf(0,1,7,14,repeatDays).distinct().forEach { days ->
                            DropdownMenuItem(text={Text(repeatLabel(days))},onClick={repeatDays=days;repeatMenu=false})
                        }
                    }
                }
                Button(enabled=!busy&&title.isNotBlank()&&text.isNotBlank()&&due>System.currentTimeMillis(),onClick={
                    val cid=selected?.optString("conversation_id")?.takeIf{it.isNotBlank()}?:client.conversationId
                    operation("schedules"+(selected?.let{"/${it.getString("id")}"}?:""),if(selected==null)"POST" else "PUT",JSONObject().put("id",formId).put("conversation_id",cid).put("title",title).put("text",text).put("run_at",Instant.ofEpochMilli(due).toString()).put("timezone",TimeZone.getDefault().id).put("repeat_every_days",if(repeatDays==0) JSONObject.NULL else repeatDays))
                }) { Text("保存任务") }
            } else selected?.let { job ->
                Text(job.optString("text"),fontSize=16.sp)
                Text("阿蓝执行 · "+status(job),color=CalmMuted)
                job.optString("conversation_id").takeIf{it.isNotBlank()&&it!="null"}?.let { cid -> TextButton(enabled=!busy,onClick={selected=null;open(cid,job.getString("id"))}){Text("查看对话与结果")} }
                TextButton(enabled=!busy&&job.optJSONObject("schedule")?.optString("type")!="cron",onClick={edit(job)}){Text("修改任务与时间")}
                fun act(action:String){val key=job.getString("id")+":"+action;if(commandKey!=key){commandKey=key;commandId=UUID.randomUUID().toString()};operation("schedules/${job.getString("id")}/action","POST",JSONObject().put("id",commandId).put("conversation_id",job.optString("conversation_id").takeIf{it.isNotBlank()&&it!="null"}?:client.conversationId).put("action",action))}
                TextButton(enabled=!busy,onClick={act(if(job.optBoolean("enabled"))"pause" else "resume")}){Text(if(job.optBoolean("enabled"))"暂停后续执行" else "继续任务")}
                TextButton(enabled=!busy,onClick={act("delete")}){Text("取消后续执行")}
            }
            if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
            TextButton(enabled=!busy,onClick={selected=null;editing=false}){Text("关闭")}
            Spacer(Modifier.height(16.dp))
        }
    }
}
