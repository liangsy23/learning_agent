package dev.learning.agent

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import java.time.DayOfWeek
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.TemporalAdjusters
import java.util.Locale
import kotlinx.coroutines.delay
import org.json.JSONObject

private val dayLabel = DateTimeFormatter.ofPattern("M月d日 E", Locale.SIMPLIFIED_CHINESE)
private val shortDayLabel = DateTimeFormatter.ofPattern("M月d日", Locale.SIMPLIFIED_CHINESE)
private val timeLabel = DateTimeFormatter.ofPattern("HH:mm", Locale.SIMPLIFIED_CHINESE)

@Composable
internal fun WeekSchedule(
    client: Client,
    recordings: List<LocalRecording>,
    openSettings: () -> Unit,
    openRecordings: () -> Unit,
    openFiles: (FileAssignment) -> Unit,
) {
    val context = LocalContext.current
    val zone = ZoneId.systemDefault()
    val now by produceState(Instant.now()) {
        while (true) {
            delay(30_000)
            value = Instant.now()
        }
    }
    var offset by rememberSaveable { mutableIntStateOf(0) }
    var history by rememberSaveable { mutableStateOf<String?>(null) }
    var historyMenu by remember { mutableStateOf(false) }
    val today = now.atZone(zone).toLocalDate()
    val week = today.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)).plusWeeks(offset.toLong())
    val rows = client.timetable.sortedBy { it.optLong("starts") }
    val courses = courseChoices(rows, emptyList())
    val historyCourse = courses.find { it.id == history }
    val days = rows.filter { row ->
        if (historyCourse != null) row.optString("course_id") == historyCourse.id
        else {
            val day = row.startAt(zone).toLocalDate()
            day >= week && day < week.plusDays(7)
        }
    }.groupBy { it.startAt(zone).toLocalDate() }
    val next = rows.firstOrNull { !it.optBoolean("cancelled") && it.optLong("ends") > now.epochSecond }
    val pending = recordings.count {
        it.state == RecordingUploadState.UNASSIGNED || it.state == RecordingUploadState.FAILED
    }

    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(top = 12.dp, bottom = 20.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    historyCourse?.name ?: "我的课表",
                    Modifier.weight(1f),
                    style = MaterialTheme.typography.titleLarge,
                )
                TextButton(onClick = client::syncClasses, enabled = !client.timetableBusy) { Text("刷新课表") }
            }
            if (client.timetableBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (client.timetableNotice.isNotBlank()) Text(client.timetableNotice, color = MaterialTheme.colorScheme.error)
            if (Build.VERSION.SDK_INT >= 33 &&
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) {
                TextButton(onClick = openSettings) { Text("设置课堂提醒") }
            }
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                if (historyCourse == null) {
                    Box(Modifier.weight(1f)) {
                        TextButton(onClick = { historyMenu = true }, enabled = courses.isNotEmpty()) { Text("课程历史") }
                        DropdownMenu(expanded = historyMenu, onDismissRequest = { historyMenu = false }) {
                            courses.forEach { course ->
                                DropdownMenuItem(text = { Text(course.label) }, onClick = {
                                    history = course.id
                                    historyMenu = false
                                })
                            }
                        }
                    }
                } else {
                    TextButton(onClick = { history = null; offset = 0 }, modifier = Modifier.weight(1f)) {
                        Text("返回本周")
                    }
                }
                TextButton(onClick = openRecordings) { Text(if (pending > 0) "录音待处理 · $pending" else "录音详情") }
            }
            if (historyCourse == null) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { offset-- }) { Text("上一周") }
                    Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(if (offset == 0) "本周" else "${week.format(shortDayLabel)}起", style = MaterialTheme.typography.titleSmall)
                        Text("${week.format(shortDayLabel)} – ${week.plusDays(6).format(shortDayLabel)}", style = MaterialTheme.typography.bodySmall)
                    }
                    TextButton(onClick = { offset++ }) { Text("下一周") }
                }
            }
            if (historyCourse == null && offset == 0 && next != null) {
                val current = next.optLong("starts") <= now.epochSecond
                Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = MaterialTheme.shapes.medium) {
                    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp)) {
                        Text(if (current) "正在上课" else "下一节", style = MaterialTheme.typography.labelMedium)
                        Text("${next.optString("course")} · ${next.startAt(zone).format(dayLabel)} ${next.startAt(zone).format(timeLabel)}")
                    }
                }
            }
        }
        if (days.isEmpty() && client.timetableLoaded && !client.timetableBusy) {
            item {
                Text(
                    if (rows.isEmpty()) "还没有课次，可以在 Web 端添加或导入课表。" else "这段时间没有课次。",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 16.dp),
                )
            }
        }
        days.forEach { (day, lessons) ->
            item(key = "day:$day") {
                Text(if (day == today) "今天 · ${day.format(dayLabel)}" else day.format(dayLabel), style = MaterialTheme.typography.titleMedium)
            }
            items(lessons, key = { it.getString("id") }) { lesson ->
                val courseId = lesson.optionalText("course_id")
                val start = lesson.startAt(zone).format(timeLabel)
                val end = Instant.ofEpochSecond(lesson.optLong("ends")).atZone(zone).format(timeLabel)
                val cancelled = lesson.optBoolean("cancelled")
                val label = buildList {
                    if (cancelled) add("已取消")
                    lesson.optionalText("teacher")?.let { add("教师 $it") }
                    lesson.optionalText("location")?.let { add("地点 $it") }
                    val teachingWeek = lesson.optInt("teaching_week")
                    if (teachingWeek > 0) {
                        val recurrence = when (lesson.optString("week_pattern")) {
                            "odd" -> "单周"
                            "even" -> "双周"
                            else -> "每周"
                        }
                        add("第 $teachingWeek 教学周（$recurrence）")
                    }
                }.joinToString(" · ")
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
                        Text("$start – $end", style = MaterialTheme.typography.labelMedium)
                        Text(lesson.optString("course"), style = MaterialTheme.typography.titleMedium)
                        if (label.isNotEmpty()) Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (courseId != null) TextButton(onClick = { openFiles(FileAssignment(courseId, lesson.getString("id"))) }) { Text("课次资料") }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
        }
    }
}

private fun JSONObject.startAt(zone: ZoneId) = Instant.ofEpochSecond(optLong("starts")).atZone(zone)
