package dev.learning.agent

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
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
import kotlinx.coroutines.launch

private val dayLabel = DateTimeFormatter.ofPattern("M月d日 E", Locale.SIMPLIFIED_CHINESE)
private val shortDayLabel = DateTimeFormatter.ofPattern("M月d日", Locale.SIMPLIFIED_CHINESE)
private val timeLabel = DateTimeFormatter.ofPattern("HH:mm", Locale.SIMPLIFIED_CHINESE)

@Composable
internal fun WeekSchedule(
    client: Client,
    recordings: List<LocalRecording>,
    openSettings: () -> Unit,
    openRecordings: () -> Unit,
    back: (() -> Unit)? = null,
    status: @Composable () -> Unit = {},
    openFiles: (FileAssignment) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var options by remember { mutableStateOf(false) }
    var importOpen by remember { mutableStateOf(false) }
    var manageOpen by remember { mutableStateOf(false) }
    val owner = client.workbookOwner
    val rows = client.timetable.sortedBy { it.optLong("starts") }
    val courses = courseChoices(rows, emptyList())
    var deleteTarget by remember(owner) { mutableStateOf<CourseChoice?>(null) }
    var exportCourse by rememberSaveable { mutableStateOf("") }
    var exportOwner by rememberSaveable { mutableStateOf("") }
    var exportStatus by remember(owner) { mutableStateOf("") }
    var exporting by remember(owner) { mutableStateOf(false) }
    val exportAudio = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.CreateDocument("application/zip")
    ) { uri ->
        val target = exportCourse
        val requestedBy = exportOwner
        exportCourse = ""
        exportOwner = ""
        if (uri != null && target.isNotBlank() && requestedBy == owner) scope.launch {
            exporting = true
            try {
                exportStatus = "正在核验并导出云端原声…"
                client.exportCourseAudio(target, uri, requestedBy)
                exportStatus = "已导出可用的云端原声。"
            } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (_: Exception) { exportStatus = "导出未完成。请检查是否已有完整云端原声及可用空间。" }
            finally { exporting = false }
        }
    }
    var deleteStatus by remember { mutableStateOf("") }
    var deleting by remember { mutableStateOf(false) }
    if (importOpen) SchoolImport(client) { importOpen = false }
    if (manageOpen) EdgePanel(onDismissRequest = { if (!deleting) manageOpen = false }, title = { Text("管理课程") },
        text = { Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) { if (exportStatus.isNotBlank()) Text(exportStatus); if (deleteStatus.isNotBlank()) Text(deleteStatus); courses.forEach { course ->
            TextButton(onClick = {
                exportCourse = course.id
                exportOwner = owner
                try { exportAudio.launch(course.label + "-课堂原声.zip") }
                catch (_: android.content.ActivityNotFoundException) {
                    exportCourse = ""
                    exportOwner = ""
                    exportStatus = "无法打开系统文件选择器。"
                }
            }, enabled = !deleting && !exporting) { Text("批量导出原声 · " + course.label) }
            TextButton(onClick = { deleteTarget = course }, enabled = !deleting && !exporting) { Text("删除 · " + course.label) }
        } } }, confirmButton = { TextButton(onClick = { manageOpen = false }) { Text("关闭") } })
    deleteTarget?.let { course -> EdgePanel(onDismissRequest = { if (!deleting) deleteTarget = null }, title = { Text("删除《${course.label}》？") },
        text = { Text("删除全部课次和相关提醒。原声解除课程关联后保留在录音列表，可继续回听。错题预约会取消，练习对话移入归档。课件和笔记会保留。") },
        confirmButton = { TextButton(enabled = !deleting, onClick = { scope.launch {
            deleting = true
            try { client.deleteCoursePreservingAudio(course.id, owner); deleteTarget = null; deleteStatus = "课程已删除，原声已归档"; client.syncClasses() }
            catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch(e: Exception) { deleteStatus = e.message ?: "删除失败"; deleteTarget = null }
            finally { deleting = false }
        } }) { Text("确认删除") } }, dismissButton = { TextButton(onClick = { deleteTarget = null }, enabled = !deleting) { Text("取消") } }) }

    val zone = client.studyZone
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

    if (historyMenu) EdgePanel(
        onDismissRequest = { historyMenu = false }, title = { Text("课程历史") },
        text = { Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState())) {
            courses.forEach { course -> TextButton(onClick = { history = course.id; historyMenu = false }, modifier = Modifier.fillMaxWidth()) {
                Text(course.label, modifier = Modifier.fillMaxWidth())
            } }
        } }, confirmButton = { TextButton(onClick = { historyMenu = false }) { Text("关闭") } },
    )
    CalmSecondaryPage(if (historyCourse == null) "本周课表" else "课程历史", back, status, actions = {
        Box {
            CalmIcon("more", "课表选项") { options = true }
            DropdownMenu(expanded = options, onDismissRequest = { options = false }) {
                DropdownMenuItem(text = { Text("从学校导入") }, onClick = { options = false; importOpen = true })
                DropdownMenuItem(text = { Text("管理课程") }, onClick = { options = false; manageOpen = true })
                DropdownMenuItem(text = { Text("课程历史") }, enabled = courses.isNotEmpty(), onClick = { options = false; historyMenu = true })
                DropdownMenuItem(text = { Text(if (pending > 0) "录音待处理 · $pending" else "录音详情") }, onClick = { options = false; openRecordings() })
                DropdownMenuItem(text = { Text("刷新课表") }, enabled = !client.timetableBusy, onClick = { options = false; client.syncClasses() })
            }
        }
    }) {
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 8.dp, bottom = 28.dp),
        ) {
            item {
                if (historyCourse == null) Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    CalmIcon("back", "上一周") { offset-- }
                    TextButton(onClick = { offset = 0 }, modifier = Modifier.weight(1f), colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.onSurface)) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Text(if (offset == 0) "本周" else "${week.format(shortDayLabel)}起", fontSize = 15.sp, fontWeight = FontWeight.Medium)
                            Text("${week.format(shortDayLabel)} – ${week.plusDays(6).format(shortDayLabel)}", fontSize = 12.sp, color = CalmMuted)
                        }
                    }
                    CalmIcon("forward", "下一周") { offset++ }
                } else Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(historyCourse.label, fontSize = 17.sp, modifier = Modifier.weight(1f))
                    TextButton(onClick = { history = null; offset = 0 }) { Text("返回本周") }
                }
                if (client.timetableBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (client.timetableNotice.isNotBlank()) Text(client.timetableNotice, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    TextButton(onClick = openSettings) { Text("开启上课提醒", fontSize = 13.sp) }
                }
                if (historyCourse == null && offset == 0 && next != null) {
                    Surface(color = Color(0xFFF3F6FC), shape = androidx.compose.foundation.shape.RoundedCornerShape(16.dp)) {
                        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                            Text(if (next.optLong("starts") <= now.epochSecond) "正在上课" else "下一节", color = CalmBlue, fontSize = 12.sp)
                            Text(next.optString("course"), fontSize = 17.sp, fontWeight = FontWeight.Medium)
                            Text("${next.startAt(zone).format(dayLabel)} ${next.startAt(zone).format(timeLabel)}" +
                                (next.optionalText("location")?.let { " · $it" } ?: ""), fontSize = 12.sp, color = CalmMuted)
                        }
                    }
                }
            }
            if (days.isEmpty() && client.timetableLoaded && !client.timetableBusy) item {
                Text(if (rows.isEmpty()) "还没有课次，可以从右上角导入课表。" else "这段时间没有课次。", color = CalmMuted, fontSize = 14.sp, modifier = Modifier.padding(vertical = 28.dp))
            }
            days.forEach { (day, lessons) ->
                item(key = "day:$day") { CalmLabel(if (day == today) "今天 · ${day.format(dayLabel)}" else day.format(dayLabel)) }
                items(lessons, key = { it.getString("id") }) { lesson ->
                    val courseId = lesson.optionalText("course_id")
                    val cancelled = lesson.optBoolean("cancelled")
                    val details = listOfNotNull(lesson.optionalText("location"), lesson.optionalText("teacher")).joinToString(" · ")
                    Surface(onClick = { if (courseId != null) openFiles(FileAssignment(courseId, lesson.getString("id"))) }, color = Color.Transparent, enabled = courseId != null) {
                        Row(Modifier.fillMaxWidth().padding(vertical = 16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                            Column(Modifier.width(48.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(lesson.startAt(zone).format(timeLabel), fontSize = 14.sp)
                                Text(Instant.ofEpochSecond(lesson.optLong("ends")).atZone(zone).format(timeLabel), fontSize = 12.sp, color = CalmMuted)
                            }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                Text(lesson.optString("course"), fontSize = 17.sp, lineHeight = 24.sp, color = if (cancelled) CalmMuted else MaterialTheme.colorScheme.onSurface)
                                if (details.isNotBlank()) Text(details, fontSize = 12.sp, color = CalmMuted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                lesson.optJSONObject("change")?.let{Text("调课 · "+reminderDescription(it),fontSize=14.sp,color=CalmBlue)}
                                if (cancelled) Text("已取消", fontSize = 12.sp, color = CalmMuted)
                            }
                            if (courseId != null) CalmGlyph("forward", Modifier.size(16.dp))
                        }
                    }
                    CalmDivider()
                }
            }
        }
    }
}

private fun JSONObject.startAt(zone: ZoneId) = Instant.ofEpochSecond(optLong("starts")).atZone(zone)
