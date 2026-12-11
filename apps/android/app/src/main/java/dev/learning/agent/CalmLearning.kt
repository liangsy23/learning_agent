package dev.learning.agent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

@Composable
internal fun calmSearchColors() = TextFieldDefaults.colors(
    focusedContainerColor = Color(0xFFF5F6F8), unfocusedContainerColor = Color(0xFFF5F6F8),
    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
    cursorColor = CalmBlue,
)

@Composable
internal fun CalmLearning(
    client: Client, notes: List<JSONObject>, recent: JSONObject?, error: String,
    searching: Boolean, query: String, onQuery: (String) -> Unit, onSearch: (Boolean) -> Unit,
    refresh: () -> Unit, read: (JSONObject) -> Unit, calendar: () -> Unit, exams: () -> Unit, manage: (FileAssignment) -> Unit,
) {
    var course by rememberSaveable { mutableStateOf("") }
    val courses = client.timetable.distinctBy { it.optString("term") + ":" + it.optString("course") }
    val selected = client.timetable.find { it.optString("course_id") == course }
    val courseName = selected?.optString("course").orEmpty()
    val groupedIds = client.timetable.filter {
        it.optString("term") == selected?.optString("term") && it.optString("course") == courseName
    }.map { it.optString("course_id") }.toSet()
    val now = System.currentTimeMillis() / 1000
    val timezone = TimeZone.getTimeZone(client.adviceSettings?.optString("timezone")?.takeIf{it.isNotBlank()} ?: "Asia/Shanghai")
    val dayFormat = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).apply { timeZone=timezone }
    val today = dayFormat.format(Date(now * 1000))
    val scheduled = client.timetable.filter { !it.optBoolean("cancelled") }.sortedBy { it.optLong("starts") }
    val todayLessons = scheduled.filter { dayFormat.format(Date(it.optLong("starts") * 1000)) == today }
    val upcoming = scheduled.firstOrNull { it.optLong("ends") > now }
    val shownLessons = todayLessons.ifEmpty { listOfNotNull(upcoming) }
    val list = rememberLazyListState()
    val keyboard = LocalSoftwareKeyboardController.current
    BackHandler(searching) { onSearch(false) }
    LaunchedEffect(query, course) { list.scrollToItem(0) }

    Column(Modifier.fillMaxSize()) {
        if (searching) {
            val focus = remember { FocusRequester() }
            TextField(
                query, onQuery, placeholder = { Text("搜索课程、笔记或资料…") }, singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 6.dp).focusRequester(focus),
                shape = RoundedCornerShape(18.dp), colors = calmSearchColors(),
                trailingIcon = { CalmIcon("close", "关闭学习搜索") { onSearch(false) } },
            )
            LaunchedEffect(Unit) { focus.requestFocus(); keyboard?.show() }
        }
        LazyColumn(
            state = list, modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 2.dp, bottom = 28.dp),
        ) {
            if (course.isNotBlank()) item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    CalmIcon("back", "返回全部课程") { course = "" }
                    Text(courseName, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                }
            }
            if (error.isNotBlank()) item {
                Text(error, color = CalmMuted, fontSize = 13.sp)
                TextButton(onClick = refresh) { Text("重试") }
            }
            if (course.isBlank() && query.isBlank()) {
                recent?.optJSONObject("source")?.let { src -> item {
                    CalmLabel("继续阅读")
                    Surface(onClick = { read(JSONObject(src.toString())) }, color = Color(0xFFF5F6F8),
                        shape = RoundedCornerShape(20.dp), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(src.optString("course", "上次阅读"), fontSize = 13.sp, color = CalmMuted)
                            Text(recent.optString("title", "继续阅读"), fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
                            Text("接着上次的位置读 ›", fontSize = 13.sp, color = CalmMuted)
                        }
                    }
                } }
                item {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.weight(1f)) { CalmLabel(if (todayLessons.isEmpty() && upcoming != null) "下一节课" else "今天") }
                        TextButton(onClick = calendar) { Text("本周课表", fontSize = 13.sp) }
                    }
                }
                items(shownLessons, key = { it.getString("id") }) { lesson ->
                    val format = SimpleDateFormat(if (todayLessons.isEmpty()) "M月d日 HH:mm" else "HH:mm", Locale.CHINA).apply { timeZone=timezone }
                    val time = format.format(Date(lesson.optLong("starts") * 1000))
                    val detail = listOf(time, lesson.optString("location")).filter { it.isNotBlank() }.joinToString(" · ")
                    CalmRow(lesson.optString("course"), detail) { course = lesson.optString("course_id") }
                }
                if (shownLessons.isEmpty()) item { Text("暂无上课安排", color = CalmMuted) }
                item { TextButton(onClick = exams) { Text("限时自测 ›") } }
                item { CalmLabel("我的课程") }
                items(courses) { c -> CalmRow(c.optString("course"), c.optString("term")) { course = c.optString("course_id") } }
                item { TextButton(onClick = { onSearch(true) }) { Text("查找全部笔记与资料") } }
            } else {
                if (course.isBlank() && query.isNotBlank()) {
                    val matches = courses.filter { it.optString("course").contains(query, true) }
                    if (matches.isNotEmpty()) {
                        item { CalmLabel("课程") }
                        items(matches) { c -> CalmRow(c.optString("course"), c.optString("term")) {
                            course = c.optString("course_id"); onSearch(false)
                        } }
                    }
                }
                item {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.weight(1f)) { CalmLabel("笔记") }
                        TextButton(onClick = { read(JSONObject().put("note_id", "new")
                            .put("course_id", selected?.optString("course_id")).put("course", courseName)) }) { Text("新建") }
                    }
                }
                val matchingNotes = notes.filter { n ->
                    val source = n.optJSONObject("source")
                    (course.isBlank() || source?.optString("course_id")?.let { it in groupedIds } == true) &&
                        (query.isBlank() || n.optString("title").contains(query, true) || source?.optString("course")?.contains(query, true) == true)
                }
                items(matchingNotes) { n ->
                    CalmRow(n.optString("title"), n.optJSONObject("source")?.optString("course") ?: "笔记",icon="file") {
                        read(JSONObject(n.optJSONObject("source")?.toString() ?: "{}").put("note_id", n.optString("id")))
                    }
                }
                if (matchingNotes.isEmpty()) item { Text("暂无匹配笔记", fontSize = 14.sp, color = CalmMuted) }
                item {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.weight(1f)) { CalmLabel("课件与资料") }
                        TextButton(onClick = { manage(FileAssignment(selected?.optionalText("course_id"))) }) { Text("管理") }
                    }
                }
                items(client.files.filter {
                    (course.isBlank() || it.courseId?.let { id -> id in groupedIds } == true) &&
                        (query.isBlank() || it.name.contains(query, true))
                }) { a ->
                    CalmRow(a.name, formatSize(a.size),icon="file") {
                        read(JSONObject().put("asset_id", a.id).put("name", a.name).put("course_id",a.courseId).put("course", a.course).put("page", 1))
                    }
                }
                item { TextButton(onClick = calendar) { Text("查看课堂与录音") } }
            }
        }
    }
}
