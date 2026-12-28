package dev.learning.agent

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import android.text.format.Formatter
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import java.text.DateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import org.json.JSONObject

@Composable
internal fun rememberRecordingItems(client: Client): List<LocalRecording> {
    val revision by Classes.recordingsChanged.collectAsState()
    val list by produceState(emptyList<LocalRecording>(), client, revision) {
        try {
            value = client.recordingItems().sortedByDescending { it.createdAt }
        } catch (e: CancellationException) {
            throw e
        } catch (_: java.io.IOException) {
            // A later recording-store update can refresh the retained list.
        }
    }
    return list
}

@Composable
internal fun RecordingButton(capture: CaptureState, showNotice: (String) -> Unit) {
    val context = LocalContext.current
    var pendingFrom by remember { mutableStateOf<CapturePhase?>(null) }
    val start = {
        showNotice("")
        pendingFrom = CapturePhase.IDLE
        try {
            context.startForegroundService(Recorder.startIntent(context))
        } catch (e: RuntimeException) {
            pendingFrom = null
            showNotice("无法开始录音，请检查麦克风权限后重试。")
        }
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted && capture.phase == CapturePhase.IDLE) start()
        else if (!granted) showNotice("录音需要麦克风权限，可在系统设置中开启。")
    }
    LaunchedEffect(capture.phase, pendingFrom) {
        if (pendingFrom != null) {
            if (capture.phase == pendingFrom) delay(3500)
            pendingFrom = null
        }
    }
    val active = capture.phase == CapturePhase.RECORDING
    val text = when (capture.phase) {
        CapturePhase.IDLE -> if (pendingFrom != null) "启动中" else "开始"
        CapturePhase.STARTING -> "启动中"
        CapturePhase.RECORDING -> "结束"
        CapturePhase.STOPPING -> "保存中"
    }
    OutlinedButton(
        onClick = {
            if (active) {
                showNotice("")
                pendingFrom = CapturePhase.RECORDING
                try {
                    context.startService(Recorder.stopIntent(context))
                } catch (e: RuntimeException) {
                    pendingFrom = null
                    showNotice("无法停止录音，请重试。")
                }
            } else if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                start()
            } else {
                permission.launch(Manifest.permission.RECORD_AUDIO)
            }
        },
        enabled = pendingFrom == null && (capture.phase == CapturePhase.IDLE || active),
        colors = if (active) ButtonDefaults.outlinedButtonColors(
            containerColor = MaterialTheme.colorScheme.errorContainer,
            contentColor = MaterialTheme.colorScheme.error,
        ) else ButtonDefaults.outlinedButtonColors(),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 5.dp),
    ) {
        if (active) {
            RecordingPulse()
            Spacer(Modifier.width(4.dp))
            ElapsedTime(capture.startedAt)
            Spacer(Modifier.width(7.dp))
        }
        Text(text, maxLines = 1)
    }
}

@Composable
private fun RecordingPulse() {
    val color = MaterialTheme.colorScheme.error
    val pulse by rememberInfiniteTransition(label = "录音").animateFloat(
        initialValue = .2f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(950), RepeatMode.Reverse),
        label = "录音状态",
    )
    Canvas(Modifier.size(13.dp)) {
        val radius = 3.dp.toPx()
        drawCircle(color.copy(alpha = .16f + pulse * .09f), radius * (1.35f + pulse / 2))
        drawCircle(color, radius)
    }
}

@Composable
private fun ElapsedTime(startedAt: Long?) {
    val seconds by produceState(0L, startedAt) {
        if (startedAt != null) while (true) {
            value = ((SystemClock.elapsedRealtime() - startedAt) / 1000).coerceAtLeast(0)
            delay(200)
        }
    }
    Text(String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60), maxLines = 1)
}

@Composable
internal fun RecordingStatus(capture: CaptureState, latest: LocalRecording?, notice: String, details: () -> Unit) {
    val context = LocalContext.current
    var markFeedback by remember { mutableStateOf("") }
    LaunchedEffect(markFeedback) {
        if (markFeedback.isNotBlank()) {
            delay(2200)
            markFeedback = ""
        }
    }

    if (capture.phase == CapturePhase.RECORDING) {
        Surface(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
            shape = RoundedCornerShape(22.dp),
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 2.dp,
            shadowElevation = 2.dp,
        ) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                RecordingPulse()
                Column(Modifier.weight(1f)) {
                    Text(
                        "正在听课 · ${capture.course ?: "临时课堂"}",
                        style = MaterialTheme.typography.labelLarge,
                        maxLines = 1,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        ElapsedTime(capture.startedAt)
                        if (markFeedback.isNotBlank()) {
                            Text(markFeedback, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                        } else if (capture.markCount > 0) {
                            Text("已标 ${capture.markCount} 处疑点", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                Button(
                    onClick = {
                        if (Recorder.markDoubt(context)) {
                            markFeedback = "✓ 已记下此刻疑点"
                        }
                    },
                    shape = RoundedCornerShape(999.dp),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                ) {
                    Text("⚡ 记个疑点", style = MaterialTheme.typography.labelMedium)
                }
            }
        }
        return
    }

    val error = notice.ifBlank {
        capture.notice.orEmpty().takeUnless { it.startsWith("录音已保存") }.orEmpty()
    }
    val status = when {
        capture.phase == CapturePhase.STOPPING -> "正在保存录音"
        error.isNotBlank() -> error
        latest != null && latest.state != RecordingUploadState.UPLOADED -> latest.label()
        latest == null && !capture.notice.isNullOrBlank() -> capture.notice
        else -> return
    }
    Row(
        Modifier.fillMaxWidth().padding(start = 18.dp, end = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            status,
            Modifier.weight(1f),
            color = if (error.isNotBlank()) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall,
            maxLines = 2,
        )
        if (latest != null) {
            TextButton(onClick = details) { Text("录音详情") }
        }
    }
}

private fun LocalRecording.label(): String = when (state) {
    RecordingUploadState.UNASSIGNED -> "已保存本机，待关联课次"
    RecordingUploadState.SAVED -> "已保存本机，等待上传"
    RecordingUploadState.UPLOADING -> "上传中"
    RecordingUploadState.UPLOADED -> "已上传"
    RecordingUploadState.FAILED -> "上传失败，原录音已保留"
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun RecordingDetails(client: Client, capture: CaptureState, recordings: List<LocalRecording>,
                              review: ((ReviewStart) -> Unit)? = null, close: () -> Unit) {
    val scope = rememberCoroutineScope()
    var associating by remember { mutableStateOf<String?>(null) }
    var associationError by remember { mutableStateOf("") }
    val date = remember { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT) }
    val availableLessons = client.timetable.ifEmpty(client::cachedLessons).filterNot { it.optBoolean("cancelled") }
    val player = rememberPlayback(client.workbookOwner)
    var remote by remember { mutableStateOf<Map<String, JSONObject>?>(null) }
    var cloudRevision by remember { mutableIntStateOf(0) }
    var cloudNotice by remember { mutableStateOf("") }
    val uploaded = recordings.filter { it.state == RecordingUploadState.UPLOADED }.map { it.id }
    val context = LocalContext.current
    val total = recordings.sumOf { it.localAudio?.length() ?: 0L }
    LaunchedEffect(uploaded, cloudRevision) {
        if (uploaded.isEmpty()) return@LaunchedEffect
        try {
            cloudNotice = "正在核对云端状态…"
            remote = (client.apiCall("classroom/recordings") as org.json.JSONArray).objects()
                .filter { it.optString("id") in uploaded }.associateBy { it.getString("id") }
            cloudNotice = ""
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { cloudNotice = "云端状态暂不可用，本机原声仍可回听和导出。" }
    }
    ModalBottomSheet(onDismissRequest = close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 12.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("录音详情", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                if (uploaded.isNotEmpty()) TextButton(onClick = { cloudRevision++ }) { Text("刷新云端") }
            }
            Text("本机占用 " + Formatter.formatShortFileSize(context, total) + " · 上传后保留原声", style = MaterialTheme.typography.bodySmall)
            if (cloudNotice.isNotEmpty()) Text(cloudNotice, style = MaterialTheme.typography.bodySmall)
            if (player.notice.isNotEmpty()) Text(player.notice, color = CalmBlue)
            if (capture.phase == CapturePhase.RECORDING) {
                Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("正在录音 · ${capture.course ?: "临时课堂"}")
                    ElapsedTime(capture.startedAt)
                }
            }
            if (recordings.isEmpty() && capture.phase == CapturePhase.IDLE) Text("暂无课堂录音")
            if (associationError.isNotBlank()) Text(associationError, color = MaterialTheme.colorScheme.error)
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 420.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(recordings, key = { it.id }) { row ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(row.course ?: "临时录音", style = MaterialTheme.typography.titleMedium)
                        Text(date.format(Date(row.createdAt)), style = MaterialTheme.typography.bodySmall)
                        Text(row.label() + if (row.markCount > 0) " · 含 ${row.markCount} 处课中疑点" else "")
                        RecordingActions(client, row, player, remote?.get(row.id), remote != null) { cloudRevision++ }
                        if (row.state == RecordingUploadState.UPLOADED && review != null && row.lessonId != null) {
                            TextButton(onClick = {
                                review(ReviewStart(lesson = row.lessonId, mark = if (row.pagesPending) "" else row.pageMarks.firstOrNull()?.id.orEmpty()))
                            }) { Text("查看疑点与补读") }
                            (if (row.pagesPending) row.offsets else row.marksMs).forEach { offset ->
                                TextButton(onClick = {
                                    review(ReviewStart(lesson = row.lessonId, recording = row.id, offsetMs = offset))
                                }) { Text("为 " + (offset / 1000) + " 秒处补标页码") }
                            }
                        }
                        if (row.state == RecordingUploadState.UPLOADING) {
                            if (row.size > 0) {
                                val progress = (row.sent.toFloat() / row.size).coerceIn(0f, 1f)
                                LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                                Text("${(progress * 100).toInt()}% · ${formatSize(row.sent)} / ${formatSize(row.size)}",
                                    style = MaterialTheme.typography.bodySmall)
                            } else {
                                LinearProgressIndicator(Modifier.fillMaxWidth())
                            }
                        }
                        if (!row.message.isNullOrBlank()) Text(row.message, style = MaterialTheme.typography.bodySmall)
                        if (row.state == RecordingUploadState.UNASSIGNED) {
                            val lessons = availableLessons.sortedBy { abs(it.getLong("starts") * 1000 - row.createdAt) }
                            if (lessons.isEmpty()) {
                                Text("暂无可关联课次。可在 Web 端添加后刷新手机课表。", style = MaterialTheme.typography.bodySmall)
                            }
                            Row {
                                LessonMenu(lessons, date, enabled = associating == null && lessons.isNotEmpty()) { lesson ->
                                    associationError = ""
                                    associating = row.id
                                    scope.launch {
                                        try {
                                            if (!client.associateRecording(row.id, lesson.getString("id"))) {
                                                associationError = "无法关联课次，请刷新课表后重试。"
                                            }
                                        } catch (e: CancellationException) {
                                            throw e
                                        } catch (_: Exception) {
                                            associationError = "无法保存录音关联，请稍后重试。"
                                        } finally {
                                            associating = null
                                        }
                                    }
                                }
                                TextButton(onClick = client::syncClasses, enabled = !client.timetableBusy) { Text("刷新课表") }
                            }
                        }
                        if (row.state == RecordingUploadState.SAVED || row.state == RecordingUploadState.FAILED) {
                            TextButton(onClick = client::retryRecordings) { Text("重试上传") }
                            if (row.state == RecordingUploadState.FAILED && row.pageMarks.isNotEmpty() && !row.pagesPending) {
                                TextButton(onClick = { scope.launch {
                                    if (!runCatching { client.deferRecordingPages(row.id) }.getOrDefault(false))
                                        associationError = "录音状态已变化，请刷新后再试。"
                                } }) { Text("先传录音和时间点，稍后补标页码") }
                            }
                        }
                    }
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
            TextButton(onClick = close, modifier = Modifier.align(Alignment.End)) { Text("关闭") }
        }
    }
}

@Composable
private fun LessonMenu(lessons: List<JSONObject>, date: DateFormat, enabled: Boolean, select: (JSONObject) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick = { expanded = true }, enabled = enabled) { Text("关联课次") }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }, modifier = Modifier.heightIn(max = 330.dp)) {
            lessons.forEach { lesson ->
                DropdownMenuItem(
                    text = {
                        Text("${lesson.getString("course")} · ${date.format(Date(lesson.getLong("starts") * 1000))}")
                    },
                    onClick = {
                        expanded = false
                        select(lesson)
                    },
                )
            }
        }
    }
}
