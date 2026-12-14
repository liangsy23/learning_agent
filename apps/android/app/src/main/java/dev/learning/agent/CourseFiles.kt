package dev.learning.agent

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import org.json.JSONObject

internal data class FileAssignment(val courseId: String? = null, val lessonId: String? = null)

internal data class CourseChoice(val id: String, val name: String, val term: String?) {
    val label get() = if (term.isNullOrBlank()) name else "$name · $term"
}

internal fun JSONObject.optionalText(name: String): String? =
    if (isNull(name)) null else optString(name).takeIf { it.isNotBlank() }

internal fun courseChoices(lessons: List<JSONObject>, files: List<Asset>): List<CourseChoice> =
    (lessons.mapNotNull { row ->
        val id = row.optionalText("course_id") ?: return@mapNotNull null
        val name = row.optionalText("course") ?: return@mapNotNull null
        CourseChoice(id, name, row.optionalText("term"))
    } + files.mapNotNull { file ->
        val id = file.courseId ?: return@mapNotNull null
        val name = file.course ?: return@mapNotNull null
        CourseChoice(id, name, file.term)
    }).distinctBy { it.id }.sortedWith(compareBy<CourseChoice> { it.name }.thenBy { it.term })

private const val NO_COURSE = "unassigned"
private val supportedPreview = setOf("pdf", "ppt", "pptx", "txt", "md", "jpg", "jpeg", "png", "webp", "gif")
private val lessonDate = DateTimeFormatter.ofPattern("M月d日 HH:mm", Locale.SIMPLIFIED_CHINESE)

@Composable
internal fun CourseFiles(
    client: Client,
    initial: FileAssignment,
    openWorkspace: (JSONObject) -> Unit,
    download: (Asset) -> Unit,
    back: (() -> Unit)? = null,
    status: @Composable () -> Unit = {},
) {
    val context = LocalContext.current
    val courses = courseChoices(client.timetable, client.files)
    var filter by rememberSaveable(initial.courseId, initial.lessonId) { mutableStateOf(initial.courseId) }
    var pendingCourse by rememberSaveable { mutableStateOf<String?>(null) }
    var pendingLesson by rememberSaveable { mutableStateOf<String?>(null) }
    var assigning by rememberSaveable { mutableStateOf<String?>(null) }
    var deletingFile by rememberSaveable { mutableStateOf<String?>(null) }
    var showAttachments by rememberSaveable { mutableStateOf(false) }
    var chooseUpload by rememberSaveable { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) {
            client.upload(context.contentResolver, uris, FileAssignment(pendingCourse, pendingLesson))
        }
    }
    fun pick(target: FileAssignment) {
        pendingCourse = target.courseId
        pendingLesson = target.lessonId
        picker.launch(arrayOf("*/*"))
    }
    val currentCourse = courses.find { it.id == filter }
    val currentLesson = initial.lessonId.takeIf { filter != null && filter == initial.courseId }
    val visible = client.files.filter { asset ->
        val roleMatch = if (showAttachments) asset.isAttachment() else !asset.isAttachment()
        roleMatch && when (filter) {
            null -> true
            NO_COURSE -> asset.courseId == null
            else -> asset.courseId == filter
        }
    }
    val grouped = visible.groupBy { it.courseId }.entries.sortedWith(
        compareBy<Map.Entry<String?, List<Asset>>> { it.key == null }
            .thenBy { entry -> entry.value.firstOrNull()?.course.orEmpty() },
    )

    fun addFiles() {
        when {
            currentLesson != null -> pick(FileAssignment(currentCourse?.id, currentLesson))
            filter == NO_COURSE || courses.isEmpty() -> pick(FileAssignment())
            else -> chooseUpload = true
        }
    }
    CalmSecondaryPage("课程资料", back, status, actions = {
        CalmIcon("refresh", "刷新资料", client::loadFiles)
        CalmIcon("plus", "添加资料", ::addFiles)
    }) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 8.dp, bottom = 28.dp),
    ) {
        item {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) {
                    CourseMenu(
                        currentCourse?.name ?: if (filter == NO_COURSE) "未归类" else "全部课程",
                        courses,
                        listOf("全部课程" to null, "未归类" to NO_COURSE),
                    ) { filter = it }
                }
                Text("${visible.size} 份资料", fontSize = 12.sp, color = CalmMuted)
            }
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = !showAttachments, onClick = { showAttachments = false }, label = { Text("课件与教材") })
                FilterChip(selected = showAttachments, onClick = { showAttachments = true }, label = { Text("图片与附件") })
            }
            if (currentLesson != null) {
                client.timetable.find { it.optString("id") == currentLesson }?.let { row ->
                    Text("${lessonLabel(row)} · 添加的资料会关联此课次", fontSize = 12.sp, color = CalmMuted,
                        modifier = Modifier.padding(top = 6.dp, bottom = 8.dp))
                }
            }
            if (client.filesBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (client.filesNotice.isNotBlank()) Text(
                client.filesNotice,
                color = if (client.filesError) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        items(client.fileUploads, key = { "upload:${it.id}" }) { upload ->
            OutlinedCard(Modifier.fillMaxWidth()) {
                Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(upload.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val message = when (upload.state) {
                            FileUploadState.QUEUED -> "等待上传"
                            FileUploadState.UPLOADING -> "正在上传"
                            FileUploadState.FAILED -> upload.error ?: "上传失败"
                        }
                        Text(message, style = MaterialTheme.typography.bodySmall, color =
                            if (upload.state == FileUploadState.FAILED) MaterialTheme.colorScheme.error
                            else MaterialTheme.colorScheme.onSurfaceVariant)
                        if (upload.state == FileUploadState.UPLOADING) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 6.dp))
                    }
                    if (upload.state == FileUploadState.FAILED) {
                        TextButton(onClick = { client.retryFile(context.contentResolver, upload.id) }) { Text("重试") }
                        TextButton(onClick = { client.dismissFileUpload(upload.id) }) { Text("移除") }
                    }
                }
            }
        }
        if (client.filesLoaded && visible.isEmpty() && !client.filesBusy && client.fileUploads.isEmpty()) {
            item {
                Text("这里还没有资料。", Modifier.padding(vertical = 15.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        grouped.forEach { (courseId, files) ->
            if (filter == null) item(key = "file-group:$courseId") {
                val label = courses.find { it.id == courseId }?.name ?: "未归类"
                CalmLabel(label)
            }
            items(files.sortedWith { a, b -> naturalCompare(a.name, b.name) }, key = { "asset:${it.id}" }) { file ->
                val kind = file.name.substringAfterLast('.', "").lowercase()
                var more by remember { mutableStateOf(false) }
                fun openFile() {
                    if (kind in supportedPreview) {
                        val source = JSONObject().put("asset_id", file.id).put("name", file.name).put("page", 1)
                        file.courseId?.let { source.put("course_id", it) }
                        file.lessonId?.let { source.put("lesson_id", it) }
                        openWorkspace(source)
                    } else download(file)
                }
                Row(Modifier.fillMaxWidth().clickable(onClick = ::openFile).padding(vertical = 14.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Surface(color = Color(0xFFF3F5F9), shape = RoundedCornerShape(11.dp), modifier = Modifier.size(40.dp)) {
                        Box(contentAlignment = Alignment.Center) { Text(kind.uppercase().take(4).ifBlank { "文件" }, fontSize = 10.sp, color = CalmMuted) }
                    }
                    Column(Modifier.weight(1f)) {
                        Text(file.name, fontSize = 16.sp, lineHeight = 23.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        val date = client.timetable.find { it.optString("id") == file.lessonId }?.let(::lessonLabel)
                        Text(listOfNotNull(formatSize(file.size), date).joinToString(" · "), fontSize = 12.sp, color = CalmMuted, modifier = Modifier.padding(top = 4.dp))
                    }
                    Box {
                        IconButton(onClick = { more = true }, modifier = Modifier.semantics { contentDescription = "管理资料 ${file.name}" }) { CalmGlyph("more") }
                        DropdownMenu(expanded = more, onDismissRequest = { more = false }) {
                            DropdownMenuItem(text = { Text("保存到手机") }, enabled = !client.filesBusy, onClick = { more = false; download(file) })
                            DropdownMenuItem(text = { Text("更改归属") }, enabled = !client.filesBusy, onClick = { more = false; assigning = file.id })
                            DropdownMenuItem(
                                text = { Text("删除资料", color = MaterialTheme.colorScheme.error) },
                                enabled = !client.filesBusy,
                                onClick = { more = false; deletingFile = file.id },
                            )
                        }
                    }
                }
                CalmDivider()
            }
        }
    }
    }

    if (chooseUpload) AssignmentDialog("添加资料", "选择文件", FileAssignment(currentCourse?.id), courses, client.timetable,
        close = { chooseUpload = false }, confirm = { assignment ->
            chooseUpload = false
            pick(assignment)
        })
    client.files.find { it.id == assigning }?.let { file ->
        AssignmentDialog("归类资料", "保存归属", FileAssignment(file.courseId, file.lessonId), courses, client.timetable,
            close = { assigning = null }, confirm = { assignment ->
                assigning = null
                client.assignFile(file.id, assignment)
            })
    }
    client.files.find { it.id == deletingFile }?.let { file ->
        AlertDialog(
            onDismissRequest = { deletingFile = null },
            title = { Text("删除这份资料？") },
            text = { Text(file.name) },
            confirmButton = {
                TextButton(enabled = !client.filesBusy, onClick = {
                    val id = file.id
                    deletingFile = null
                    client.deleteFile(id)
                }) { Text("删除", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { deletingFile = null }) { Text("取消") } },
        )
    }
}

@Composable
private fun CourseMenu(
    label: String,
    choices: List<CourseChoice>,
    extra: List<Pair<String, String?>>,
    onSelect: (String?) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick = { open = true }, shape = RoundedCornerShape(12.dp),
            colors = ButtonDefaults.textButtonColors(containerColor = Color(0xFFF5F6F8), contentColor = MaterialTheme.colorScheme.onSurface),
            contentPadding = PaddingValues(horizontal = 12.dp), modifier = Modifier.widthIn(max = 260.dp)) {
            Text(label, modifier = Modifier.weight(1f, fill = false), maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.width(6.dp))
            CalmGlyph("chevron-down", Modifier.size(14.dp))
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }, modifier = Modifier.heightIn(max = 360.dp)) {
            (extra + choices.map { it.label to it.id }).forEach { (title, id) ->
                DropdownMenuItem(text = { Text(title) }, onClick = { open = false; onSelect(id) })
            }
        }
    }
}

@Composable
private fun AssignmentDialog(
    title: String,
    action: String,
    initial: FileAssignment,
    courses: List<CourseChoice>,
    lessons: List<JSONObject>,
    close: () -> Unit,
    confirm: (FileAssignment) -> Unit,
) {
    var course by rememberSaveable(initial.courseId) { mutableStateOf(initial.courseId) }
    var lesson by rememberSaveable(initial.lessonId) { mutableStateOf(initial.lessonId) }
    var showLessons by remember { mutableStateOf(false) }
    val matching = if (course == null) emptyList() else lessons.filter { it.optString("course_id") == course }
        .sortedByDescending { it.optLong("starts") }
    AlertDialog(
        onDismissRequest = close,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Text("课程", style = MaterialTheme.typography.labelMedium)
                CourseMenu(courses.find { it.id == course }?.label ?: "未归类", courses, listOf("未归类" to null)) {
                    if (it != course) lesson = null
                    course = it
                }
                if (course != null && matching.isNotEmpty()) {
                    Text("课次（可选）", style = MaterialTheme.typography.labelMedium)
                    Box {
                        OutlinedButton(onClick = { showLessons = true }) {
                            Text(matching.find { it.optString("id") == lesson }?.let(::lessonLabel) ?: "整门课")
                        }
                        DropdownMenu(expanded = showLessons, onDismissRequest = { showLessons = false }, modifier = Modifier.heightIn(max = 300.dp)) {
                            DropdownMenuItem(text = { Text("整门课") }, onClick = { lesson = null; showLessons = false })
                            matching.forEach { row ->
                                DropdownMenuItem(text = { Text(lessonLabel(row)) }, onClick = {
                                    lesson = row.optString("id")
                                    showLessons = false
                                })
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { Button(onClick = { confirm(FileAssignment(course, lesson)) }) { Text(action) } },
        dismissButton = { TextButton(onClick = close) { Text("取消") } },
    )
}

private fun lessonLabel(row: JSONObject): String = Instant.ofEpochSecond(row.optLong("starts"))
    .atZone(ZoneId.systemDefault()).format(lessonDate)
