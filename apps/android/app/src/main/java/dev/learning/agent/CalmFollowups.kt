package dev.learning.agent

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.util.Calendar
import java.util.Date

internal fun showReminderPicker(context: Context, seconds: Long, zone:java.util.TimeZone=java.util.TimeZone.getDefault(), onTime: (Long) -> Unit) {
    val selected = Calendar.getInstance(zone).apply { if (seconds > 0) timeInMillis = seconds * 1000 }
    DatePickerDialog(context, { _, year, month, day ->
        selected.set(year, month, day)
        TimePickerDialog(context, { _, hour, minute ->
            selected.set(Calendar.HOUR_OF_DAY, hour)
            selected.set(Calendar.MINUTE, minute)
            selected.set(Calendar.SECOND, 0)
            selected.set(Calendar.MILLISECOND, 0)
            onTime(selected.timeInMillis / 1000)
        }, selected.get(Calendar.HOUR_OF_DAY), selected.get(Calendar.MINUTE), true).show()
    }, selected.get(Calendar.YEAR), selected.get(Calendar.MONTH), selected.get(Calendar.DAY_OF_MONTH)).show()
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmFollowups(
    client: Client, requestedGoal: String?, goalOpened: () -> Unit,
    openStudy: (JSONObject) -> Unit, ask: (String) -> Unit,
    quiet: Boolean = false, askStudy: StudyQuestion = client::askStudy,
    recordings: List<LocalRecording> = emptyList(),
    historyMode:Boolean=false,askMarked:(JSONObject)->Unit={},
    openExam: (String)->Unit, openReport: (String,String)->Unit, adding: Boolean = false, added: () -> Unit = {}, openPractice: (String, String, String) -> Unit,
) {
    var task by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var schedule by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    task?.let { id -> TaskResult(client,id,schedule){ task=null } }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val zone=java.util.TimeZone.getTimeZone(client.studyZone)
    fun reminderTime(seconds: Long)=java.text.SimpleDateFormat("M 月 d 日 HH:mm",java.util.Locale.CHINA)
        .apply{timeZone=zone}.format(Date(seconds*1000))
    var goals by remember { mutableStateOf(emptyList<JSONObject>()) }
    var goalsReady by remember { mutableStateOf(false) }
    var fromNotice by remember { mutableStateOf(false) }
    val lifecycle by LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
    val canNotify=remember(context,lifecycle,client.reminderRevision) { ReminderAlarms(context).canNotify() }
    var sentence by remember { mutableStateOf(false) }
    var recommendations by remember { mutableStateOf(emptyList<JSONObject>()) }
    var history by remember { mutableStateOf(emptyList<JSONObject>()) }
    var showHistory by remember { mutableStateOf(false) }
    var selectedGoal by remember { mutableStateOf<JSONObject?>(null) }
    var scheduledReview by remember { mutableStateOf<JSONObject?>(null) }
    var editing by remember { mutableStateOf(false) }
    var title by remember { mutableStateOf("") }
    var due by remember { mutableLongStateOf(0) }
    var revision by remember { mutableIntStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    var goalError by remember { mutableStateOf("") }
    var reviewError by remember { mutableStateOf("") }
    var actionError by remember { mutableStateOf("") }

    fun closeSheet() { selectedGoal = null; scheduledReview = null; editing = false; fromNotice = false }

    fun describeGoal(goal:JSONObject):Pair<String,String> {
        val delivery=goal.optString("delivery")
        val dueAt=goal.optLong("remind_at")
        val notifyAt=goal.optLong("notify_at")
        val clock=if(dueAt>0)" · "+reminderTime(dueAt) else ""
        val status=when {
            goal.optBoolean("completed") -> "已完成"
            goal.optBoolean("paused") -> "提醒已暂停"+clock
            delivery=="invalid" -> "提醒时间无效"
            dueAt<=0 -> "未设置提醒"
            delivery=="expired" -> "提醒已过期"+clock
            delivery=="posted" -> "已发出通知"+clock
            else -> "已安排"+clock
        }
        val detail=when {
            goal.optBoolean("completed") || dueAt<=0 || delivery in listOf("expired","posted","invalid") -> ""
            delivery=="disabled" -> "阿蓝的安卓提醒已关闭"
            !canNotify -> "手机通知未开启"
            goal.optBoolean("paused") -> ""
            delivery=="rest" -> "休息时段内不通知"
            notifyAt>dueAt -> "安静时段结束后，"+reminderTime(notifyAt)+" 提醒"
            delivery=="approximate" -> "系统可能延迟通知"
            else -> ""
        }
        return status to detail
    }

    fun noticeReminder(name:String):NoticeReminder {
        if(goalError.isNotBlank())return NoticeReminder("无法读取提醒",action="重试",open={goalError="";revision++})
        if(!goalsReady)return NoticeReminder("正在读取提醒…")
        // Use the same lookup for the summary and the edit target. Ignore only whitespace
        // differences between the date labels generated on Android and on the web.
        val target=name.filterNot(Char::isWhitespace)
        val goal=goals.firstOrNull{ !it.optBoolean("completed") && it.optString("title").filterNot(Char::isWhitespace)==target }
        val (status,detail)=goal?.let(::describeGoal) ?: ("未设置提醒" to "")
        val action=if(goal==null || goal.optLong("remind_at")<=0)"设置" else "修改"
        return NoticeReminder(status,detail,action,open={
            if(!busy) {
                actionError=""
                fromNotice=true
                selectedGoal=goal
                title=goal?.getString("title") ?: name
                due=goal?.optLong("remind_at") ?: 0L
                editing=goal==null || due<=0
            }
        },exists=goal!=null)
    }
    // A quick reopen must see the acknowledged value during the separate alarm sync.
    suspend fun changeFlag(path: String, goal: JSONObject, field: String) {
        val saved = client.apiCall(path, "PATCH", JSONObject().put(field, !goal.optBoolean(field))) as JSONObject
        val id = saved.getString("id")
        goals = goals.map { current ->
            if (current.getString("id") != id) current
            else JSONObject(current.toString()).put(field, saved.getBoolean(field))
        }
    }
    fun perform(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        actionError = ""
        scope.launch {
            try {
                action()
                closeSheet()
                goalsReady=false
                revision++
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                actionError = e.localizedMessage ?: "保存失败，请重试"
            } finally {
                busy = false
            }
        }
    }
    fun startReview(id: String) = perform {
        val result = client.apiCall("advice/recommendations/$id/start", "POST", JSONObject()) as JSONObject
        openPractice(id, result.getString("conversation_id"), result.getString("run_id"))
    }
    fun beginSchedule(item: JSONObject) {
        actionError = ""
        scheduledReview = item
        due = Calendar.getInstance(zone).apply {
            add(Calendar.DAY_OF_MONTH, 1)
            set(Calendar.HOUR_OF_DAY, 19)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
        }.timeInMillis / 1000
    }
    LaunchedEffect(client, revision, requestedGoal, client.reminderRevision, lifecycle) {
        if(lifecycle!=Lifecycle.State.RESUMED)return@LaunchedEffect
        try {
            goals = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                ClassSync(Classes(context)).syncReminderPlan()
            }.map { goal ->
                // Match the alarm receipt shape, including the user's study timezone.
                JSONObject(goal.toString()).put("goal_id",goal.getString("id")).put("timezone",zone.id)
            }
            goalsReady=true
            goalError = ""
            if (requestedGoal != null) {
                closeSheet()
                selectedGoal = goals.firstOrNull { it.getString("id") == requestedGoal }
                if (selectedGoal == null) actionError = "这条提醒已结束"
                goalOpened()
            }
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { goalError = "事项暂时无法读取" }
    }
    LaunchedEffect(client, revision) {
        while (true) {
            try {
                recommendations = (client.apiCall("advice/recommendations") as JSONArray).objects()
                history = (client.apiCall("advice/recommendations", query = "history" to "true") as JSONArray).objects()
                reviewError = ""
            } catch (e: CancellationException) { throw e }
            catch (e: ApiRequestRejected) {
                if (e.status == 404) { recommendations = emptyList(); reviewError = ""; break }
                reviewError = "推荐暂时无法读取"
            } catch (e: Exception) { reviewError = "推荐暂时无法读取" }
            delay(60_000)
        }
    }

    var line by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    var preview by remember { mutableStateOf<JSONObject?>(null) }
    var checking by remember {mutableStateOf(false)}
    var checkError by remember {mutableStateOf("")}
    val previewScope=rememberCoroutineScope()
    val listState = rememberLazyListState()
    var newlySaved by remember { mutableStateOf<String?>(null) }
    var questionRecordings by remember(client) { mutableStateOf<Set<String>?>(null) }
    LaunchedEffect(newlySaved, goals, goalError) {
        val id = newlySaved ?: return@LaunchedEffect
        val index = goals.indexOfFirst { it.optString("id") == id }
        if (goalError.isNotEmpty()) newlySaved = null
        else if (index >= 0) {
            // Goal rows form the tail. Let Compose apply the updated item provider first.
            withFrameNanos { }
            listState.scrollToItem((listState.layoutInfo.totalItemsCount - goals.size + index).coerceAtLeast(0))
            newlySaved = null
        }
    }
    // A keyed list keeps its first visible item when a new row is prepended.
    // Keep the explicitly opened input outside it so it remains reachable at any scroll position.
    Column(Modifier.fillMaxSize()) {
        if (adding) Column(Modifier.fillMaxWidth().padding(horizontal = 22.dp).padding(top = 10.dp)) {
            OutlinedTextField(line,{line=it.take(1000)},Modifier.fillMaxWidth().padding(bottom=14.dp),enabled=!checking,
                shape=RoundedCornerShape(17.dp),maxLines=4,placeholder={Text("明晚八点提醒我复习信道容量",fontSize=14.sp)},
                trailingIcon={IconButton(enabled=line.isNotBlank()&&!checking,modifier=Modifier.semantics { contentDescription="查看安排" },onClick={
                    checking=true;checkError=""
                    previewScope.launch{
                        try{preview=client.apiCall("advice/schedule-intent/preview","POST",JSONObject().put("text",line.trim())) as JSONObject;sentence=true}
                        catch(e:CancellationException){throw e}
                        catch(_:Exception){checkError="暂时无法理解安排，请稍后重试"}
                        finally{checking=false}
                    }
                }){CalmGlyph(if(checking)"more" else "up")}})
            if(checkError.isNotBlank())Text(checkError,color=MaterialTheme.colorScheme.error)
        }
        val visibleList=if(historyMode)androidx.compose.foundation.lazy.rememberLazyListState() else listState
        LazyColumn(Modifier.align(Alignment.CenterHorizontally).weight(1f).widthIn(max=830.dp).fillMaxWidth(),
            state=visibleList,contentPadding=PaddingValues(horizontal=16.dp,vertical=10.dp)) {
            item(key="continuations"){
                Column {
                    Text(if(historyMode)"历史记录" else java.text.SimpleDateFormat("M 月 d 日　EEEE",java.util.Locale.CHINA).apply{timeZone=zone}.format(Date()),
                        fontSize=if(historyMode)18.sp else 13.sp,color=if(historyMode)Color(0xff142a4a) else CalmMuted,
                        modifier=Modifier.padding(bottom=13.dp))
                    FollowQueue(client,openStudy,openExam,openReport,recordings,historyMode,askMarked,
                        reminder=::noticeReminder){questionRecordings=it}
                }
            }
            if(!historyMode){
            item(key = "next-step") {
                StudyNow(client, NextPlace.Follow, openStudy, questionRecordings=questionRecordings,active = !quiet && !sentence &&
                    !editing && selectedGoal == null && scheduledReview == null, compose = ask, ask = askStudy)
            }

            if (recommendations.isNotEmpty() || history.isNotEmpty()) item {
                Row(Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (recommendations.isNotEmpty()) Text("为你推荐", fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                    Spacer(Modifier.weight(1f))
                    if (history.isNotEmpty()) TextButton(onClick = { showHistory = true }) { Text("练过的题") }
                }
            }
            items(recommendations, key = { "review-" + it.getString("id") }) { item ->
                val id = item.getString("id")
                var menu by remember { mutableStateOf(false) }
                val action = if (item.optString("state") == "practicing") "继续练习" else "练一题"
                Surface(color = Color(0xFFF4F7FB), shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp)) {
                    Row(verticalAlignment = Alignment.Top) {
                        Column(Modifier.weight(1f).testTag("review-$id").clickable(enabled = !busy, onClickLabel = action) { startReview(id) }
                            .padding(start = 18.dp, top = 15.dp, bottom = 14.dp)) {
                            item.optionalText("course")?.let { Text(it, color = CalmMuted, fontSize = 13.sp) }
                            Text(item.getString("title"), fontSize = 17.sp, fontWeight = FontWeight.Medium,
                                maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 4.dp))
                            item.optionalText("reason")?.let {
                                Text(it, fontSize = 14.sp, lineHeight = 21.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 5.dp))
                            }
                            Row(verticalAlignment=Alignment.CenterVertically) {
                                Text("$action →", fontSize = 14.sp, color = CalmBlue)
                                item.optJSONObject("source")?.takeIf { source ->
                                    !source.optBoolean("unavailable") &&
                                        listOf("note_id","asset_id","recording_id").any { source.optionalText(it)!=null }
                                }?.let { source ->
                                    Spacer(Modifier.width(12.dp))
                                    TextButton(enabled=!busy,onClick={openStudy(source)}) { Text("查看来源") }
                                }
                            }
                        }
                        if (item.optString("state") in setOf("available","practicing")) Box {
                            IconButton(enabled = !busy, onClick = { menu = true },
                                modifier = Modifier.testTag("review-options-$id").semantics { contentDescription = "推荐选项" }) { CalmGlyph("more", Modifier.size(20.dp)) }
                            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                                DropdownMenuItem(text = { Text("提醒我再练") }, onClick = { menu = false; beginSchedule(item) })
                                DropdownMenuItem(text = { Text("忽略这条推荐") }, onClick = {
                                    menu = false
                                    perform { client.apiCall("advice/recommendations/$id/ignore", "POST", JSONObject()) }
                                })
                            }
                        }
                    }
                }
            }
            if (reviewError.isNotEmpty() || actionError.isNotEmpty() && !editing && scheduledReview == null && selectedGoal == null) item {
                TextButton(onClick = { actionError = ""; revision++ }) { Text(reviewError.ifEmpty { actionError } + " · 刷新") }
            }
            item {
                if(goals.isNotEmpty()) Text("已安排", fontSize = 18.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.padding(top = 24.dp, bottom = 7.dp))
                if (goalError.isNotEmpty()) TextButton(onClick = { revision++ }) { Text("$goalError · 重试") }
            }
            item { AgentScheduledTasks(client, {cid,job -> schedule=job;task=cid}, revision, goals.isEmpty()) }
            items(goals, key = { "goal-" + it.getString("id") }) { goal ->
                val tag = goal.optionalText("recommendation_id")?.let { Modifier.testTag("scheduled-review-$it") } ?: Modifier
                Column(Modifier.fillMaxWidth().then(tag).clickable { actionError = ""; selectedGoal = goal }.padding(vertical = 15.dp)) {
                    Text(goal.getString("title"), fontSize = 17.sp, fontWeight = FontWeight.Medium)
                    val (status,detail)=describeGoal(goal)
                    Text(status, fontSize = 14.sp, color = CalmMuted, modifier = Modifier.padding(top = 6.dp))
                    if(detail.isNotBlank())Text(detail, fontSize=13.sp,color=Color(0xff895221))
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
            }
        }
    }
    if (sentence) preview?.let{ScheduleSentence(client,line,it,{sentence=false}){id -> newlySaved=id;line="";added();revision++}}
    if (showHistory) ModalBottomSheet(onDismissRequest = { showHistory = false }) {
        LazyColumn(Modifier.fillMaxWidth(), contentPadding = PaddingValues(24.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Text("练过的题", fontSize = 20.sp, fontWeight = FontWeight.SemiBold) }
            items(history, key = { it.optionalText("conversation_id") ?: it.getString("id") }) { item ->
                val cid = item.optionalText("conversation_id")
                Column(Modifier.fillMaxWidth().testTag("review-history-" + item.getString("id")).clickable(enabled = cid != null) {
                    if (cid != null) { showHistory = false; openPractice(item.getString("id"), cid, "") }
                }.padding(vertical = 10.dp)) {
                    Text(item.getString("title"), fontSize = 16.sp)
                    val whenGraded = item.optLong("graded_at").takeIf { it > 0 }?.let(::reminderTime)
                    val detail = listOfNotNull(item.optionalText("course"), whenGraded).joinToString(" · ")
                    if (detail.isNotEmpty()) Text(detail, color = CalmMuted, fontSize = 13.sp)
                }
            }
        }
    }
    if (editing || selectedGoal != null || scheduledReview != null) {
        ModalBottomSheet(onDismissRequest = { if (!busy) closeSheet() },
            sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),containerColor=Color.White) {
            Column(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().verticalScroll(rememberScrollState())
                .padding(horizontal=22.dp,vertical=12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (editing || scheduledReview != null) {
                    Text(if (scheduledReview != null) "提醒我再练" else if (selectedGoal != null) "修改事项" else "设置个人提醒",
                        fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
                    scheduledReview?.let { Text(it.getString("title"), fontSize = 16.sp) }
                    if (fromNotice) {
                        Text(title, fontSize=16.sp)
                        if(selectedGoal?.optBoolean("paused")==true) Text("修改时间后仍会暂停提醒。",color=CalmMuted)
                    }
                    else if (scheduledReview == null) OutlinedTextField(title, { if (it.length <= 160) title = it },
                        label = { Text("要做什么") }, enabled = !busy, modifier = Modifier.fillMaxWidth())
                    TextButton(enabled = !busy, onClick = { showReminderPicker(context, due, zone) { due = it } }) {
                        Text(if (due > 0) (if(zone.id=="Asia/Shanghai")"北京时间 " else zone.id+" ")+reminderTime(due)
                            else "选择提醒时间")
                    }
                    Button(enabled = !busy && (scheduledReview != null || title.isNotBlank()) && due > System.currentTimeMillis() / 1000,
                        onClick = { perform {
                            val review = scheduledReview
                            if (review != null) {
                                client.apiCall("advice/recommendations/${review.getString("id")}/schedule",
                                    "POST", JSONObject().put("remind_at", due))
                            } else {
                                val id = selectedGoal?.getString("id")
                                client.apiCall(if (id == null) "advice/goals" else "advice/goals/$id",
                                    if (id == null) "POST" else "PATCH", JSONObject().put("title", title).put("remind_at", due))
                            }
                        } }) { Text("保存提醒") }
                } else selectedGoal?.let { goal ->
                    val path = "advice/goals/${goal.getString("id")}"
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                        Text(goal.getString("title"),Modifier.weight(1f), fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
                        IconButton(enabled=!busy,onClick=::closeSheet,modifier=Modifier.semantics{contentDescription="关闭"}) { CalmGlyph("close") }
                    }
                    if (goal.optLong("remind_at")>0 || goal.optString("delivery")=="invalid") ReminderReceipt(client,goal)
                    goal.optionalText("recommendation_id")?.let { id ->
                        if (!goal.optBoolean("completed")) Button(enabled = !busy, onClick = { startReview(id) }) { Text("开始练习") }
                    }
                    if(fromNotice) {
                        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
                            horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                            Button(enabled=!busy,onClick={
                                showReminderPicker(context,goal.optLong("remind_at"),zone) { picked ->
                                    if(selectedGoal?.optString("id")==goal.optString("id")){ due=picked;editing=true }
                                }
                            }){Text("修改提醒时间")}
                            TextButton(enabled=!busy,onClick={perform { changeFlag(path,goal,"paused") }}) {
                                Text(if(goal.optBoolean("paused")) "继续提醒" else "暂停提醒")
                            }
                        }
                    } else {
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                        OutlinedButton(modifier=Modifier.weight(1f),enabled=!busy,contentPadding=PaddingValues(8.dp),onClick={
                            title = goal.getString("title"); due = goal.optLong("remind_at"); editing = true
                        }) { Text("修改事项") }
                        Button(modifier=Modifier.weight(1f),enabled=!busy,contentPadding=PaddingValues(8.dp),
                            onClick={ perform { changeFlag(path,goal,"completed") } }) {
                            Text(if(goal.optBoolean("completed")) "撤销完成" else "完成事项")
                        }
                    }
                    HorizontalDivider(color=Color(0xFFE9EDF2))
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween) {
                        TextButton(enabled=!busy,colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),
                            onClick={ perform { changeFlag(path,goal,"paused") } }) {
                            Text(if(goal.optBoolean("paused")) "继续提醒" else "暂停提醒")
                        }
                        TextButton(enabled=!busy,colors=ButtonDefaults.textButtonColors(contentColor=MaterialTheme.colorScheme.error),
                            onClick={ perform { client.apiCall(path,"DELETE")
                                goals=goals.filterNot { it.getString("id")==goal.getString("id") }
                            } }) { Text("结束跟进") }
                    }
                    }
                }
                if (actionError.isNotEmpty()) Text(actionError, color = MaterialTheme.colorScheme.error)
                if(editing || scheduledReview!=null)TextButton(enabled = !busy, onClick = ::closeSheet) { Text("关闭") }
            }
        }
    }
}

@Composable
private fun TaskResult(client: Client, id:String, schedule:String, close:()->Unit) {
    var result by remember(id,schedule) { mutableStateOf<List<JSONObject>?>(null) }
    var failed by remember(id,schedule) { mutableStateOf(false) }
    var retry by remember { mutableStateOf(0) }
    LaunchedEffect(id,schedule,retry) {
        failed=false
        try {
            var before=0L
            var tagged=false
            var first=emptyList<JSONObject>()
            while (true) {
                val cursor=if(before>0) mapOf("before" to before.toString()) else emptyMap()
                val page=client.apiCall("agent/conversations/$id",query="limit" to "60",extraQuery=cursor) as JSONObject
                val entries=page.getJSONArray("messages").objects()
                if(before==0L) first=entries
                val matches=entries.filter { it.optJSONObject("data")?.optionalText("schedule_id")==schedule }
                if(matches.isNotEmpty()){result=matches.reversed();break}
                tagged=tagged || entries.any { msg ->
                    msg.optJSONObject("data")?.let { it.has("schedule_id") || it.optString("kind")=="scheduled_result" } == true
                }
                val next=page.optLong("before")
                if(next<=0 || (before>0 && next>=before)){
                    result=if(tagged) emptyList() else first
                    break
                }
                before=next
            }
        }
        catch(e: CancellationException){throw e}
        catch(_: Exception){failed=true}
    }
    StudyDrawer(false,close) {
        Column(Modifier.fillMaxSize()) {
            CalmHeader("委托结果",close)
            LazyColumn(Modifier.weight(1f),contentPadding=PaddingValues(16.dp)) {
                val messages=result.orEmpty()
                if(failed) item { TextButton(onClick={retry++}){Text("未能读取结果 · 重试")} }
                else if(messages.isEmpty())item{Text(if(result==null)"正在读取…" else "尚无执行结果")}
                else if(messages.first().optJSONObject("data")?.optionalText("schedule_id")==null)
                    item{ Text("暂未找到该任务的执行结果，以下为关联对话。",color=CalmMuted) }
                items(messages) { msg ->
                    Text(if(msg.optString("role")=="user") "任务" else "阿蓝",color=CalmMuted)
                    LearningText(msg.optString("text"), Modifier.padding(vertical=12.dp))
                }
            }
            TextButton(onClick=close){Text("返回跟进")}
        }
    }
}
