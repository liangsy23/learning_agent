package dev.learning.agent

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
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
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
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
    var list by remember(client) { mutableStateOf(emptyList<LocalRecording>()) }
    LaunchedEffect(client, revision) {
        try {
            list = client.recordingItems().sortedByDescending { it.createdAt }
        } catch (e: CancellationException) {
            throw e
        } catch (_: java.io.IOException) {
            // A later recording-store update can refresh the retained list.
        }
    }
    return list
}

/** The glyph stays small, but each action owns a separate 48 dp wide hit area. */
@Composable
private fun CaptureIcon(label:String, enabled:Boolean, state:String="", action:()->Unit,
                        glyph:@Composable ()->Unit) {
    Box(Modifier.width(48.dp).height(36.dp)
        .clickable(enabled=enabled,role=Role.Button,onClick=action)
        .semantics {
            contentDescription=label
            if(state.isNotEmpty()) {
                stateDescription=state
                liveRegion=LiveRegionMode.Polite
            }
        },contentAlignment=Alignment.Center) { glyph() }
}

@Composable
internal fun DoubtBookmark(enabled:Boolean,marked:Boolean) {
    Canvas(Modifier.size(22.dp)) {
        val u=size.minDimension/24f
        val ink=when {
            marked -> Color(0xff13735d)
            enabled -> Color(0xff355481)
            else -> Color(0xffa8b1bd)
        }
        val stroke=Stroke(1.8f*u,cap=StrokeCap.Round,join=StrokeJoin.Round)
        val outline=Path().apply {
            moveTo(5*u,21.5f*u)
            lineTo(5*u,4.5f*u)
            quadraticBezierTo(5*u,2.5f*u,7*u,2.5f*u)
            lineTo(17*u,2.5f*u)
            quadraticBezierTo(19*u,2.5f*u,19*u,4.5f*u)
            lineTo(19*u,21.5f*u)
            lineTo(12*u,17.5f*u)
            close()
        }
        drawPath(outline,ink,style=stroke)
        val symbol=Path()
        if(marked) {
            symbol.moveTo(8.6f*u,10.3f*u)
            symbol.lineTo(11.2f*u,13*u)
            symbol.lineTo(15.9f*u,7.5f*u)
        } else {
            symbol.moveTo(9.4f*u,8.2f*u)
            symbol.cubicTo(9.8f*u,5.1f*u,14.6f*u,5.3f*u,14.6f*u,8.2f*u)
            symbol.cubicTo(14.6f*u,10.1f*u,12*u,10.2f*u,12*u,11.8f*u)
            drawCircle(ink,1.05f*u,Offset(12*u,14.7f*u))
        }
        drawPath(symbol,ink,style=stroke)
    }
}

/** A single control strip follows an active class across the course, document and chat. */
@Composable
internal fun ClassCaptureBar(capture: CaptureState, error: String, showError: (String) -> Unit, details: () -> Unit) {
    val context = LocalContext.current
    var feedback by remember(capture.recordingId) { mutableStateOf("") }
    var ending by remember(capture.recordingId) { mutableStateOf(false) }
    var confirmEnd by remember(capture.recordingId,capture.phase) { mutableStateOf(false) }
    LaunchedEffect(feedback,capture.markCount) {
        if (feedback.isNotBlank()) {
            delay(1900)
            feedback = ""
        }
    }
    LaunchedEffect(ending, capture.phase) {
        if (ending && capture.phase == CapturePhase.RECORDING) {
            delay(3500)
            ending = false
        }
    }
    val expiry = capture.noticeUntil
    var showResult by remember(expiry) { mutableStateOf(expiry > SystemClock.elapsedRealtime()) }
    LaunchedEffect(expiry) {
        if (showResult) {
            delay((expiry - SystemClock.elapsedRealtime()).coerceAtLeast(0L))
            showResult = false
        }
    }
    if (capture.phase == CapturePhase.IDLE && error.isBlank() && !showResult) return
    val recording = capture.phase == CapturePhase.RECORDING
    val label = when (capture.phase) {
        CapturePhase.STARTING -> "正在启动录音"
        CapturePhase.STOPPING -> "正在保存录音"
        CapturePhase.RECORDING -> if (capture.paused) "录音已暂停" else "正在录音"
        CapturePhase.IDLE -> error.ifBlank { capture.notice.orEmpty() }
    }
    if (recording) {
        val duration=String.format(Locale.ROOT,"%02d:%02d",capture.elapsedMs/60000,capture.elapsedMs/1000%60)
        val marked=feedback=="已标记此处疑问"
        val canMark=!ending && !capture.paused && capture.markCount<64
        val warning=error.ifBlank { if(marked)"" else feedback }
        Row(Modifier.fillMaxWidth().padding(start=12.dp,end=6.dp),verticalAlignment=Alignment.CenterVertically) {
            Row(Modifier.weight(1f).heightIn(min=36.dp)
                .clickable(role=Role.Button,onClickLabel="查看录音详情",onClick=details)
                .padding(horizontal=6.dp),verticalAlignment=Alignment.CenterVertically,
                horizontalArrangement=Arrangement.spacedBy(7.dp)) {
                Canvas(Modifier.size(6.dp)) {
                    drawCircle(if(capture.paused)Color(0xff9b762f) else Color(0xffca4640))
                }
                Text(if(ending)"保存中" else label,fontSize=13.sp,lineHeight=18.sp,color=Color(0xff475467),maxLines=1)
                Text(duration,fontSize=13.sp,lineHeight=18.sp,color=Color(0xff475467),maxLines=1)
                CompositionLocalProvider(LocalContentColor provides CalmMuted) {
                    CalmGlyph("chevron-down",Modifier.size(14.dp))
                }
            }
            val markStatus=when {
                marked -> feedback
                capture.paused -> "录音已暂停"
                capture.markCount>=64 -> "标记数已达上限"
                else -> "已标记 "+capture.markCount+" 处"
            }
            CaptureIcon("标疑点",canMark,markStatus,action={
                showError("")
                feedback=if(Recorder.markDoubt(context,capture.recordingId))"已标记此处疑问" else "没能标记，请重试"
            }) { DoubtBookmark(canMark,marked) }
            CaptureIcon("结束录音",!ending,action={confirmEnd=true}) {
                Canvas(Modifier.size(20.dp)) {
                    val edge=size.minDimension
                    val color=if(ending)CalmMuted else Color(0xffab3d38)
                    drawCircle(color.copy(alpha=.1f))
                    drawRoundRect(color,topLeft=Offset(edge*.22f,edge*.22f),size=Size(edge*.56f,edge*.56f),
                        cornerRadius=CornerRadius(edge*.09f))
                }
            }
        }
        if(warning.isNotBlank())Text(warning,Modifier.padding(horizontal=18.dp)
            .semantics { liveRegion=LiveRegionMode.Polite },fontSize=13.sp,color=MaterialTheme.colorScheme.error)
        if(confirmEnd)AlertDialog(onDismissRequest={confirmEnd=false},
            title={Text("结束并保存录音？")},
            text={Text((capture.course ?: "临时课堂")+" · "+duration+"，已标记 "+capture.markCount+" 处疑点。")},
            dismissButton={TextButton(onClick={confirmEnd=false}){Text("取消")}},
            confirmButton={TextButton(enabled=!ending,onClick={
                confirmEnd=false
                showError("")
                ending=true
                try { context.startService(Recorder.stopIntent(context)) }
                catch (_:RuntimeException) { ending=false;showError("无法停止录音，请重试") }
            }){ Text("结束并保存",color=Color(0xffab3d38)) }})
        return
    }
    Row(Modifier.fillMaxWidth().padding(horizontal=16.dp).heightIn(min=36.dp),
        verticalAlignment=Alignment.CenterVertically){
        Text(label,Modifier.weight(1f),fontSize=13.sp,color=if(error.isNotBlank())MaterialTheme.colorScheme.error
            else CalmMuted,maxLines=2,overflow=TextOverflow.Ellipsis)
        if(capture.phase==CapturePhase.IDLE){
            TextButton(onClick=details){Text("查看")}
            if(error.isNotBlank())TextButton(onClick={showError("")}){Text("关闭")}
        }
    }
}

@Composable
internal fun PlayPauseGlyph(playing: Boolean) {
    val ink = LocalContentColor.current
    Canvas(Modifier.size(22.dp)) {
        val u = size.minDimension / 24f
        if (playing) {
            for (x in listOf(6f, 14f)) drawRoundRect(ink, Offset(x*u,4*u), Size(4*u,16*u), CornerRadius(u))
        } else {
            drawPath(Path().apply {
                moveTo(6*u,3*u)
                lineTo(21*u,12*u)
                lineTo(6*u,21*u)
                close()
            }, ink)
        }
    }
}

@Composable
private fun LiveRecording(capture: CaptureState, ending: Boolean, stop: () -> Unit, showNotice: (String) -> Unit) {
    val context = LocalContext.current
    var confirm by remember(capture.recordingId) { mutableStateOf(false) }
    val duration = recordingClock(capture.elapsedMs)
    val canMark = !ending && !capture.paused && capture.markCount < 64
    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (!capture.paused && !ending) RecordingPulse()
            val state = if (ending) "保存中" else if (capture.paused) "已暂停" else "正在录音"
            Text(state + " · " + (capture.course ?: "临时课堂"), maxLines = 1, overflow = TextOverflow.Ellipsis,
                color = CalmMuted, style = MaterialTheme.typography.bodyMedium)
        }
        Text(duration, style = MaterialTheme.typography.displayMedium, maxLines = 1,
            modifier = Modifier.padding(vertical = 6.dp))
        Row(Modifier.padding(vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(28.dp),
            verticalAlignment = Alignment.CenterVertically) {
            FilledTonalIconButton(onClick = { Recorder.togglePause() }, enabled = !ending,
                modifier = Modifier.size(50.dp).semantics { contentDescription = if (capture.paused) "继续" else "暂停" }) {
                PlayPauseGlyph(!capture.paused)
            }
            FilledTonalIconButton(onClick = {
                showNotice(if (Recorder.markDoubt(context,capture.recordingId)) "" else "未能标记，请重试")
            }, enabled = canMark, modifier = Modifier.size(56.dp).semantics {
                contentDescription = if (capture.markCount >= 64) "已满 64 处" else "标疑点"
            }, colors = IconButtonDefaults.filledTonalIconButtonColors(containerColor = CalmBlue.copy(alpha = .1f))) {
                DoubtBookmark(canMark, false)
            }
            val red = MaterialTheme.colorScheme.error
            FilledTonalIconButton(onClick = { confirm = true }, enabled = !ending,
                modifier = Modifier.size(50.dp).semantics { contentDescription = "结束录音" },
                colors = IconButtonDefaults.filledTonalIconButtonColors(containerColor = red.copy(alpha = .09f), contentColor = red)) {
                CalmGlyph("stop", Modifier.size(26.dp))
            }
        }
        capture.lastMarkMs?.let {
            Text("已标 ${capture.markCount} 处 · 最近 " + recordingClock(it),
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                color = CalmMuted, style = MaterialTheme.typography.bodySmall)
        }
    }
    if (confirm) EdgePanel(onDismissRequest = { confirm = false },
        title = { Text("结束并保存录音？") },
        text = { Text((capture.course ?: "临时课堂") + " · " + duration + " · " + capture.markCount + " 处疑点") },
        confirmButton = { TextButton(onClick = { confirm = false; stop() }, enabled = !ending) { Text("结束并保存") } },
        dismissButton = { TextButton(onClick = { confirm = false }) { Text("取消") } })
}

@Composable
internal fun RecordingButton(capture: CaptureState, detail: Boolean = false, showNotice: (String) -> Unit) {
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
    val action: () -> Unit = {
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
        }
    if (detail && active) {
        LiveRecording(capture, pendingFrom != null, action, showNotice)
        return
    }
    OutlinedButton(
        onClick = action,
        enabled = pendingFrom == null && (capture.phase == CapturePhase.IDLE || active),
        colors = if (active) ButtonDefaults.outlinedButtonColors(
            containerColor = MaterialTheme.colorScheme.errorContainer,
            contentColor = MaterialTheme.colorScheme.error,
        ) else ButtonDefaults.outlinedButtonColors(),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 5.dp),
    ) {
        if (active) {
            if (!capture.paused) RecordingPulse()
            Spacer(Modifier.width(4.dp))
            Text(String.format(Locale.ROOT, "%02d:%02d", capture.elapsedMs / 60000, (capture.elapsedMs / 1000) % 60))
            Spacer(Modifier.width(7.dp))
        }
        if (detail) {
            CalmGlyph("mic", Modifier.size(18.dp))
            Spacer(Modifier.width(5.dp))
        }
        Text(if (detail && text == "开始") "开始录音" else text, maxLines = 1)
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
    var seconds by remember(startedAt) { mutableLongStateOf(0L) }
    LaunchedEffect(startedAt) {
        if (startedAt != null) while (true) {
            seconds = ((SystemClock.elapsedRealtime() - startedAt) / 1000).coerceAtLeast(0)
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
                if (!capture.paused) RecordingPulse()
                Column(Modifier.weight(1f)) {
                    Text(
                        (if (capture.paused) "录音已暂停" else "正在听课") + " · " + (capture.course ?: "临时课堂"),
                        style = MaterialTheme.typography.labelLarge,
                        maxLines = 1,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(String.format(Locale.ROOT, "%02d:%02d", capture.elapsedMs / 60000, (capture.elapsedMs / 1000) % 60))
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
                              review: ((ReviewStart) -> Unit)? = null, courseId: String? = null,
                              openPage: ((JSONObject) -> Unit)? = null, askSegment: ((JSONObject) -> Unit)? = null,
                              close: () -> Unit) {
    val scope = rememberCoroutineScope()
    var associating by remember { mutableStateOf<String?>(null) }
    var associationError by remember { mutableStateOf("") }
    val date = remember { java.text.SimpleDateFormat("M月d日 HH:mm",Locale.CHINA) }
    val availableLessons = client.timetable.ifEmpty(client::cachedLessons).filterNot { it.optBoolean("cancelled") }
    val player = rememberPlayback(client.workbookOwner)
    val owner = client.workbookOwner
    var remote by remember(owner) { mutableStateOf<Map<String, JSONObject>?>(null) }
    var checkedAt by remember(owner) { mutableStateOf("") }
    var cloudRevision by remember { mutableIntStateOf(0) }
    var cloudNotice by remember { mutableStateOf("") }
    val uploaded = recordings.filter { it.state == RecordingUploadState.UPLOADED }.map { it.id }
    val context = LocalContext.current
    val total = recordings.sumOf { it.localAudio?.length() ?: 0L }
    LaunchedEffect(owner, uploaded, cloudRevision) {
        try {
            cloudNotice = "正在核对云端状态…"
            remote = (client.apiCall("classroom/recordings") as org.json.JSONArray).objects()
                .associateBy { it.getString("id") }
            checkedAt = java.text.DateFormat.getDateTimeInstance(java.text.DateFormat.SHORT, java.text.DateFormat.MEDIUM)
                .format(java.util.Date())
            cloudNotice = ""
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { cloudNotice = "云端状态暂不可用，本机原声仍可回听和导出。" }
    }
    val lessonsById = client.timetable.ifEmpty(client::cachedLessons).associateBy { it.optString("id") }
    val visible = remember(recordings, remote, courseId, lessonsById) {
        val merged = recordings.associateBy { it.id }.toMutableMap()
        remote.orEmpty().forEach { (id, cloud) ->
            val lessonId = cloud.optionalText("lesson_id")
            val lesson = lessonId?.let(lessonsById::get)
            val previous = merged[id]
            if (cloud.optLong("received") == cloud.optLong("size") &&
                (previous == null || previous.state == RecordingUploadState.UPLOADED)) {
                val values = cloud.optJSONArray("marks_ms")
                val times = values?.let { List(it.length()) { i -> it.getLong(i) } }.orEmpty()
                val row = previous ?: LocalRecording(id, lessonId, null, RecordingUploadState.UPLOADED,
                    size = cloud.getLong("size"), createdAt = (lesson?.optLong("starts")
                        ?: cloud.optLong("archived_starts")) * 1000L)
                merged[id] = row.copy(lessonId = lessonId, course = lesson?.optionalText("course")
                    ?: cloud.optionalText("archived_course") ?: row.course, marksMs = times)
            }
        }
        merged.values.filter { courseId == null || it.lessonId?.let(lessonsById::get)?.optionalText("course_id") == courseId }
            .sortedByDescending { it.createdAt }
    }
    var query by remember(courseId) { mutableStateOf("") }
    val recordingList = androidx.compose.foundation.lazy.rememberLazyListState()
    var inspected by remember(owner,courseId) { mutableStateOf<String?>(null) }
    var pendingRecording by remember { mutableStateOf(capture.recordingId) }
    val matching = remember(query, visible) {
        if (query.isBlank()) visible else {
            val iso=java.text.SimpleDateFormat("yyyy-MM-dd HH:mm",Locale.ROOT)
            visible.filter { row ->
                val whenRecorded=Date(row.createdAt)
                val label=(row.course ?: "临时录音")+" "+date.format(whenRecorded)+" "+iso.format(whenRecorded)
                label.contains(query.trim(),ignoreCase=true)
            }
        }
    }
    LaunchedEffect(capture.phase,capture.recordingId,visible,query) {
        if (capture.recordingId != null) pendingRecording = capture.recordingId
        val id = pendingRecording ?: return@LaunchedEffect
        if (capture.phase != CapturePhase.IDLE) return@LaunchedEffect
        val index = visible.indexOfFirst { it.id == id && it.localAudio != null }
        if (index < 0) return@LaunchedEffect
        if (query.isNotEmpty()) { query = ""; return@LaunchedEffect }
        // The first list item contains the capture controls and storage details.
        recordingList.scrollToItem(if (index == 0) 0 else index + 1)
        inspected = id
        pendingRecording = null
    }
    var microphoneNotice by remember { mutableStateOf("") }
    var search by remember(courseId) { mutableStateOf(false) }
    var storage by remember(owner) { mutableStateOf(false) }
    LaunchedEffect(capture.phase, storage, search) {
        if (capture.phase != CapturePhase.IDLE || storage || search) recordingList.scrollToItem(0)
    }
    val live = capture.phase != CapturePhase.IDLE
    ModalBottomSheet(
        onDismissRequest = close,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Color.White,
        dragHandle = { BottomSheetDefaults.DragHandle(color = CalmMuted.copy(alpha = .35f)) },
    ) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp).navigationBarsPadding().imePadding()) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(if (courseId == null) "课堂录音" else "课程录音", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                if (capture.phase == CapturePhase.IDLE && (visible.size > 1 || search)) CalmIcon("search","搜索课程或日期") {
                    search = !search
                    if (!search) query = ""
                }
                CalmIcon("settings",if (storage) "收起存储与同步" else "存储与同步") { storage = !storage }
                CalmIcon("close","关闭",close)
            }
            if (search && capture.phase == CapturePhase.IDLE) OutlinedTextField(query, { query = it }, placeholder = { Text("搜索课程或日期") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
                trailingIcon = { CalmIcon("close","清除并收起搜索") { query = ""; search = false } })
            if (player.notice.isNotEmpty()) Text(player.notice, color = CalmBlue, style = MaterialTheme.typography.bodySmall)
            if (associationError.isNotBlank()) Text(associationError, color = MaterialTheme.colorScheme.error)
            LazyColumn(Modifier.fillMaxWidth().weight(1f, fill = false), state = recordingList, contentPadding = PaddingValues(bottom = if (live) 26.dp else 44.dp)) {
                item {
                    if (capture.phase != CapturePhase.IDLE) {
                        RecordingButton(capture, detail = true) { microphoneNotice = it }
                    } else if (courseId == null) {
                        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween) {
                            RecordingButton(capture, detail = true) { microphoneNotice = it }
                            if (review != null) TextButton(onClick = { review(ReviewStart()) }) { Text("课堂补读") }
                        }
                    }
                    if (microphoneNotice.isNotBlank()) Text(microphoneNotice, color = MaterialTheme.colorScheme.error)
                    capture.notice?.takeIf { !it.startsWith("录音已保存") || capture.noticeUntil > SystemClock.elapsedRealtime() }
                        ?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    RecordingSpace.warning(context.filesDir.usableSpace)?.let { Text(it,color = MaterialTheme.colorScheme.error) }
                    if (cloudNotice.isNotEmpty() && !cloudNotice.startsWith("正在")) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(cloudNotice, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error)
                            CalmIcon("refresh","重试核对云端") { cloudRevision++ }
                        }
                    }
                    if (storage) {
                        Column(Modifier.fillMaxWidth().padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("存储与同步", Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
                                TextButton(onClick = { cloudRevision++ }) { Text("刷新云端") }
                            }
                            Text("本机占用 " + Formatter.formatShortFileSize(context, total) + " · 可用 " +
                                Formatter.formatShortFileSize(context, context.filesDir.usableSpace),
                                style = MaterialTheme.typography.bodySmall)
                            Text("上传后保留本机原声", style = MaterialTheme.typography.bodySmall, color = CalmMuted)
                            if (cloudNotice.startsWith("正在")) Text(cloudNotice, style = MaterialTheme.typography.bodySmall)
                            else if (checkedAt.isNotEmpty()) Text("上次核对云端 " + checkedAt,
                                style = MaterialTheme.typography.bodySmall, color = CalmMuted)
                            if (courseId == null) Text("录音自动关联当前课次，无课时保存为临时录音。",
                                style = MaterialTheme.typography.bodySmall, color = CalmMuted)
                            if (capture.phase != CapturePhase.IDLE && review != null)
                                TextButton(onClick = { review(ReviewStart()) }) { Text("课堂补读") }
                        }
                    }
                    if (matching.isEmpty() && capture.phase == CapturePhase.IDLE) Text(
                        if(query.isBlank()) "暂无课堂录音" else "没有符合条件的录音",
                        Modifier.padding(vertical = 20.dp), color = CalmMuted)
                }
                if (capture.phase != CapturePhase.IDLE) return@LazyColumn
                items(matching, key = { it.id }) { row ->
                    val selected = inspected == row.id
                    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        RecordingActions(client, row, player, remote?.get(row.id), remote != null, openPage, askSegment,
                            date.format(Date(row.createdAt)), review, selected, { open ->
                                inspected = if (open) row.id else null
                            }) { cloudRevision++ }
                        if (!selected) return@Column
                        if (row.state != RecordingUploadState.UPLOADED) Text(row.label(),
                            style = MaterialTheme.typography.bodySmall,
                            color = if (row.state == RecordingUploadState.FAILED) MaterialTheme.colorScheme.error else CalmMuted)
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
