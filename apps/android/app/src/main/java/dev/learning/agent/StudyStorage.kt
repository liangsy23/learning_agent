package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.time.*
import java.time.temporal.TemporalAdjusters
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable internal fun QuickWeek(client:Client, shift:Int, move:(Int)->Unit, choose:(String)->Unit,
                                  manage:()->Unit, close:()->Unit,target:String="", status:@Composable ()->Unit={}) {
    val zone = client.studyZone
    val monday = LocalDate.now(zone).with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)).plusWeeks(shift.toLong())
    val start = monday.atStartOfDay(zone).toEpochSecond()
    val end = monday.plusDays(7).atStartOfDay(zone).toEpochSecond()
    val entries = client.timetable.filter { !it.optBoolean("cancelled") && it.optLong("starts") in start until end }
        .sortedBy { it.getLong("starts") }
    val formatter = DateTimeFormatter.ofPattern("M月d日 E HH:mm", Locale.CHINA)
    StudyDrawer(false, close) {
        Column(Modifier.fillMaxSize().padding(horizontal=16.dp)) {
            Text("周课表", style=MaterialTheme.typography.titleLarge)
            status()
            Text("$monday — " + monday.plusDays(6))
            Row {
                TextButton(onClick={ move(shift-1) }) { Text("上一周") }
                TextButton(onClick={ move(0) }) { Text("本周") }
                TextButton(onClick={ move(shift+1) }) { Text("下一周") }
            }
            val list=androidx.compose.foundation.lazy.rememberLazyListState()
            val index=entries.indexOfFirst{it.optString("id")==target}
            LaunchedEffect(shift,index){if(entries.isNotEmpty())list.scrollToItem(index.coerceAtLeast(0))}
            LazyColumn(Modifier.weight(1f),state=list) {
                if (entries.isEmpty()) item { Text("本周没有课次") }
                items(entries) { lesson ->
                    val at = Instant.ofEpochSecond(lesson.getLong("starts")).atZone(zone)
                    val edited=lesson.optJSONObject("change")
                    val detail=formatter.format(at)+"–"+lesson.classTime("ends")+" · "+(lesson.optionalText("location")?:"地点待定")
                    val chooseCourse={choose(lesson.getString(if(target.isBlank())"course_id" else "id"))}
                    if(edited!=null){
                        Surface(onClick=chooseCourse,color=androidx.compose.ui.graphics.Color(0xfff2f6ff),
                            shape=androidx.compose.foundation.shape.RoundedCornerShape(14.dp)){
                            Column(Modifier.fillMaxWidth().padding(15.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                                Text(lesson.getString("course"),style=MaterialTheme.typography.titleMedium)
                                Text(detail)
                                Text("本次调课 · 原定 "+edited.optString("old_when")+" · "+reminderDescription(edited),
                                    color=CalmBlue,style=MaterialTheme.typography.bodyMedium)
                            }
                        }
                    }else CalmRow(lesson.optString("course"),detail,"calendar",chooseCourse)
                }
            }
            TextButton(onClick=manage) { Text("管理课程与课表") }
        }
    }
}

@Composable internal fun CourseStyleDialog(client:Client, row:JSONObject, close:()->Unit, saved:(JSONObject)->Unit) {
    var category by remember { mutableStateOf(row.optString("category")) }
    var cover by remember { mutableStateOf(row.optString("cover")) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope=rememberCoroutineScope()
    val choices=mapOf("" to "自动匹配", "pages" to "人文 · 书页", "history" to "历史", "language" to "语言",
        "art" to "艺术", "law" to "法律", "mind" to "哲学", "science" to "理科", "bio" to "生命科学",
        "code" to "计算机", "finance" to "财经", "ball" to "体育", "wave" to "电磁场", "network" to "网络",
        "orbit" to "信息论", "sample" to "数字信号", "model" to "建模", "circuit" to "电路", "radio" to "无线通信", "signal" to "信号")
    EdgePanel(onDismissRequest=close, title={Text("分类与封面")}, text={
        Column {
            OutlinedTextField(category,{category=it.take(40)},label={Text("课程分类")},singleLine=true)
            Text("封面 · " + choices[cover])
            LazyColumn(Modifier.heightIn(max=245.dp)) {
                items(choices.keys.toList()) { id ->
                    TextButton(onClick={cover=id}) { Text((if (cover==id) "✓ " else "")+choices[id]) }
                }
            }
            if (error.isNotBlank()) Text(error)
        }
    },confirmButton={TextButton(enabled=!busy,onClick={
        busy=true
        scope.launch {
            val payload=JSONObject().put("category",category).put("cover",cover)
            runCatching { client.apiCall("classroom/courses/"+row.getString("course_id")+"/style","PUT",payload) }
                .onSuccess { saved(payload) }.onFailure { error=it.message?:"未保存，请重试" }
            busy=false
        }
    }){Text("保存")}},dismissButton={TextButton(onClick=close){Text("取消")}})
}

@Composable internal fun DeletedNotes(client: Client, restored: (JSONObject) -> Unit) {
    val scope=rememberCoroutineScope()
    var open by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var rows by remember { mutableStateOf(emptyList<JSONObject>()) }
    TextButton(onClick={
        open=!open
        if(open)scope.launch {
            runCatching{(client.workspace("note-trash") as JSONArray).objects()}
                .onSuccess{rows=it;error=if(it.isEmpty())"没有已删除的笔记。" else ""}
                .onFailure{error=it.message?:"读取失败"}
        }
    }){Text(if(open)"收起已删除的笔记" else "已删除的笔记")}
    if(open) {
        if(error.isNotBlank())Text(error)
        rows.forEach { row ->
            TextButton(onClick={scope.launch{
                runCatching { client.workspace("notes/"+row.getString("id")+"/undelete","POST", JSONObject()) as JSONObject }
                    .onSuccess { restored(JSONObject(it.getJSONObject("source").toString()).put("note_id",it.getString("id"))) }
                    .onFailure { error=it.message?:"无法恢复笔记" }
            }}){Text("恢复 · "+row.optString("title"))}
        }
    }
}

@Composable internal fun CourseProducts(client: Client,course:String,read:(JSONObject)->Unit,close:()->Unit) {
    var products by remember(course){ mutableStateOf(emptyList<JSONObject>()) }
    var query by remember { mutableStateOf("") }
    var notice by remember { mutableStateOf("正在读取…") }
    var wave by remember { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(course) {
        runCatching { (client.apiCall("classroom/courses/$course/products") as JSONArray).objects() }
            .onSuccess { products=it;notice=if(it.isEmpty())"还没有关联这门课的作业、试算或报告。" else "" }
            .onFailure { notice=it.message?:"无法读取课程成果" }
    }
    StudyDrawer(false,close) {
        Column(Modifier.fillMaxSize().padding(horizontal=12.dp)) {
            Text("作业与成果",style=MaterialTheme.typography.titleLarge)
            OutlinedTextField(query,{query=it},label={ Text("按题号或标题查找") },singleLine=true)
            if(notice.isNotEmpty())Text(notice)
            LazyColumn(Modifier.weight(1f)) {
                items(products.filter { it.optString("title").contains(query.trim(),true) },key={it.getString("kind")+it.getString("id")}) { row ->
                    val id=row.getString("id")
                    val title=row.getString("title")
                    when(row.getString("kind")){
                        "book" -> CalmRow(title,"打开作业","edit"){ close();read(JSONObject().put("book_id",id)) }
                        "wave" -> CalmRow(title,"打开波形试算","layers"){ wave=JSONObject(row.toString()).put("course_id",course) }
                        "report" -> Column {
                            Text(title)
                            AgentReport(client,ChatMessage("assistant","",id=id),conversation=row.getString("conversation"),
                                openFile={close();read(it)})
                        }
                    }
                }
            }
        }
    }
    wave?.let { WaveDialog(it,client){wave=null} }
}
