package dev.learning.agent

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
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
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.util.Calendar
import java.util.Date

internal fun showReminderPicker(context: Context, seconds: Long, onTime: (Long) -> Unit) {
    val selected = Calendar.getInstance().apply { if (seconds > 0) timeInMillis = seconds * 1000 }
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

private fun reminderTime(seconds: Long): String = DateFormat.getDateTimeInstance(
    DateFormat.SHORT, DateFormat.SHORT,
).format(Date(seconds * 1000))

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmFollowups(
    client: Client, requestedGoal: String?, goalOpened: () -> Unit,
    openStudy: (JSONObject) -> Unit, ask: (String) -> Unit,
    openTask: (String) -> Unit, openPractice: (String, String, String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var goals by remember { mutableStateOf(emptyList<JSONObject>()) }
    var sentence by remember { mutableStateOf(false) }
    var suggestions by remember { mutableStateOf(emptyList<JSONObject>()) }
    var suggestionError by remember { mutableStateOf(false) }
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

    fun closeSheet() { selectedGoal = null; scheduledReview = null; editing = false }
    fun perform(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        actionError = ""
        scope.launch {
            try {
                action()
                closeSheet()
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
        due = Calendar.getInstance().apply {
            add(Calendar.DAY_OF_MONTH, 1)
            set(Calendar.HOUR_OF_DAY, 19)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
        }.timeInMillis / 1000
    }
    LaunchedEffect(client, revision, requestedGoal) {
        try {
            goals = (client.apiCall("advice/goals") as JSONArray).objects()
            ReminderAlarms(context).replace(goals)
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
                val result=try { client.apiCall("advice/study-suggestions") }
                catch(e:java.io.IOException){
                    if(e is ApiRequestRejected||e is SessionRejected)throw e
                    delay(400)
                    client.apiCall("advice/study-suggestions")
                }
                suggestions = (result as JSONArray).objects()
                suggestionError=false
            } catch (e: CancellationException) { throw e }
            catch (e:ApiRequestRejected) { suggestionError=e.status!=404 }
            catch (_:Exception) { suggestionError=true }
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

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 22.dp, vertical = 10.dp)) {
        if (suggestions.isNotEmpty()) item { CalmLabel("为你推荐") }
        if (suggestionError) item {
            TextButton(onClick={revision++}){Text("建议暂时无法读取 · 重试")}
        }
        items(suggestions, key = { it.getString("id") }) { suggestion ->
            val source = suggestion.optJSONObject("source")
            Surface(color = Color(0xFFF4F7FB), shape = RoundedCornerShape(18.dp),
                modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp)) {
                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                    Text(suggestion.getString("title"), fontSize = 17.sp, fontWeight = FontWeight.Medium)
                    Text(suggestion.getString("reason"), color = CalmMuted, fontSize = 14.sp,
                        modifier = Modifier.padding(top = 6.dp))
                    Row {
                        TextButton(onClick = { if (source != null) openStudy(source) else ask(suggestion.optString("prompt")) }) {
                            Text(if (source != null) "打开" else "接着聊")
                        }
                        TextButton(enabled = !busy, onClick = { perform {
                            client.apiCall("advice/study-suggestions/" + suggestion.getString("id"), "DELETE")
                        } }) { Text("忽略") }
                    }
                }
            }
        }
        if (recommendations.isNotEmpty() || history.isNotEmpty()) item {
            Row(Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                if (recommendations.isNotEmpty()) Text(if (suggestions.isEmpty()) "为你推荐" else "复习练习", fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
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
                        Text("$action →", fontSize = 14.sp, color = CalmBlue, modifier = Modifier.padding(top = 10.dp))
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
            Text("已安排", fontSize = 18.sp, fontWeight = FontWeight.Medium,
                modifier = Modifier.padding(top = 24.dp, bottom = 7.dp))
            if (goalError.isNotEmpty()) TextButton(onClick = { revision++ }) { Text("$goalError · 重试") }
        }
        item { AgentScheduledTasks(client, openTask, revision) }
        items(goals, key = { "goal-" + it.getString("id") }) { goal ->
            val tag = goal.optionalText("recommendation_id")?.let { Modifier.testTag("scheduled-review-$it") } ?: Modifier
            Column(Modifier.fillMaxWidth().then(tag).clickable { actionError = ""; selectedGoal = goal }.padding(vertical = 15.dp)) {
                Text(goal.getString("title"), fontSize = 17.sp, fontWeight = FontWeight.Medium)
                val status = when {
                    goal.optBoolean("completed") -> "已完成"
                    goal.optBoolean("paused") -> "已暂停，不再提醒"
                    goal.optLong("remind_at") > 0 -> reminderTime(goal.getLong("remind_at")) + " 提醒"
                    else -> "已记录 · 未设置提醒时间"
                }
                Text("提醒我 · "+status, fontSize = 14.sp, color = CalmMuted, modifier = Modifier.padding(top = 6.dp))
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        }
        item { TextButton(onClick = { sentence = true }) { Text("交代一件事 →") } }
    }
    if (sentence) ScheduleSentence(client, { sentence = false }) { revision++ }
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
        ModalBottomSheet(onDismissRequest = { if (!busy) closeSheet() }) {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding().padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (editing || scheduledReview != null) {
                    Text(if (scheduledReview != null) "提醒我再练" else if (selectedGoal != null) "修改事项" else "交代一件事",
                        fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
                    scheduledReview?.let { Text(it.getString("title"), fontSize = 16.sp) }
                    if (scheduledReview == null) OutlinedTextField(title, { if (it.length <= 160) title = it },
                        label = { Text("要做什么") }, enabled = !busy, modifier = Modifier.fillMaxWidth())
                    TextButton(enabled = !busy, onClick = { showReminderPicker(context, due) { due = it } }) {
                        Text(if (due > 0) reminderTime(due) else "选择提醒时间")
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
                    Text(goal.getString("title"), fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
                    goal.optionalText("recommendation_id")?.let { id ->
                        if (!goal.optBoolean("completed")) Button(enabled = !busy, onClick = { startReview(id) }) { Text("开始练习") }
                    }
                    TextButton(enabled = !busy, onClick = { perform {
                        client.apiCall(path, "PATCH", JSONObject().put("paused", !goal.optBoolean("paused")))
                    } }) { Text(if (goal.optBoolean("paused")) "继续提醒" else "暂停提醒") }
                    TextButton(enabled = !busy, onClick = {
                        title = goal.getString("title"); due = goal.optLong("remind_at"); editing = true
                    }) { Text("修改事项") }
                    TextButton(enabled = !busy, onClick = { perform { client.apiCall(path, "PATCH", JSONObject().put("completed", true)) } }) {
                        Text("完成事项")
                    }
                    TextButton(enabled = !busy, onClick = { perform { client.apiCall(path, "DELETE") } }) { Text("结束跟进") }
                }
                if (actionError.isNotEmpty()) Text(actionError, color = MaterialTheme.colorScheme.error)
                TextButton(enabled = !busy, onClick = ::closeSheet) { Text("关闭") }
            }
        }
    }
}
