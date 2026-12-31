package dev.learning.agent

import android.media.AudioAttributes
import android.media.MediaPlayer
import android.text.format.Formatter
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.text.DateFormat
import java.text.SimpleDateFormat
import java.util.*
import kotlinx.coroutines.*
import org.json.JSONObject

internal fun recordingClock(ms: Long): String {
    val seconds=ms.coerceAtLeast(0)/1000
    return if(seconds>=3600) String.format(Locale.ROOT,"%d:%02d:%02d",seconds/3600,seconds/60%60,seconds%60)
        else String.format(Locale.ROOT,"%02d:%02d",seconds/60,seconds%60)
}
private fun clock(ms:Long)=recordingClock(ms)

/** A single player per sheet. Scrolling between rows can never start a second recording. */
internal class RecordingPlayback {
    private var media: MediaPlayer? = null
    var id by mutableStateOf("")
        private set
    var playing by mutableStateOf(false)
        private set
    var preparing by mutableStateOf(false)
        private set
    var duration by mutableLongStateOf(0L)
        private set
    var position by mutableLongStateOf(0L)
    var previous by mutableStateOf<Long?>(null)
        private set
    var notice by mutableStateOf("")
    private var continueWhenReady = false
    private val bookmarks = mutableMapOf<String, Long>()

    fun pause() {
        continueWhenReady = false
        if (playing) runCatching { media?.pause() }
        playing = false
    }

    fun close() {
        if (id.isNotEmpty()) bookmarks[id] = position
        pause()
        media?.release()
        media = null
        id = ""
        preparing = false
        previous = null
    }

    private fun failed() {
        close()
        notice = "本机原声无法播放，仍可尝试导出。"
    }

    fun update() {
        if (playing) position = runCatching { media?.currentPosition?.toLong() }.getOrNull() ?: position
    }

    fun seek(ms: Long, play: Boolean, bookmark: Boolean = false) {
        if (preparing) return
        if (bookmark) previous = position
        position = ms.coerceIn(0, duration)
        continueWhenReady = play
        try {
            pauseForSeek()
            media?.seekTo(position, MediaPlayer.SEEK_CLOSEST)
        } catch (_: Exception) { failed() }
    }

    private fun pauseForSeek() {
        if (playing) media?.pause()
        playing = false
    }

    fun returnToPrevious() {
        val ms = previous ?: return
        previous = null
        seek(ms, false)
    }

    fun play(row: LocalRecording, offset: Long? = null) {
        val wav = row.localAudio ?: return
        if (id == row.id) {
            if (offset != null) seek(offset, true, true)
            else if (playing || preparing) pause()
            else if (position >= duration) seek(0L, true)
            else resume()
            return
        }
        close()
        notice = ""
        id = row.id
        position = offset ?: bookmarks[row.id] ?: 0L
        continueWhenReady = true
        preparing = true
        try {
            val player = MediaPlayer()
            media = player
            player.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            player.setDataSource(wav.absolutePath)
            player.setOnPreparedListener {
                if (media === it) {
                    preparing = false
                    duration = it.duration.toLong().coerceAtLeast(1L)
                    if (position in 1 until duration) seek(position, continueWhenReady)
                    else { position = 0L; if (continueWhenReady) resume() }
                }
            }
            player.setOnSeekCompleteListener { if (media === it && continueWhenReady) resume() }
            player.setOnCompletionListener {
                if (media === it) { playing = false; position = duration; continueWhenReady = false }
            }
            player.setOnErrorListener { current, _, _ -> if (media === current) failed(); true }
            player.prepareAsync()
        } catch (_: Exception) { failed() }
    }

    var speed by mutableFloatStateOf(1f)
        private set

    fun cycleSpeed() {
        speed = when (speed) { 1f -> 1.25f; 1.25f -> 1.5f; 1.5f -> 2f; 2f -> .75f; else -> 1f }
        if (playing) setSpeed()
    }

    private fun setSpeed() {
        val player = media ?: return
        runCatching { player.playbackParams = player.playbackParams.setSpeed(speed) }.onFailure {
            speed = 1f
            notice = "当前设备无法切换倍速，已恢复正常速度。"
        }
    }

    private fun resume() {
        try { media?.start(); setSpeed(); playing = true } catch (_: Exception) { failed() }
    }
}

@Composable
internal fun rememberPlayback(owner: String): RecordingPlayback {
    val playback = remember(owner) { RecordingPlayback() }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, playback) {
        val listener = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE) playback.pause()
        }
        lifecycle.addObserver(listener)
        onDispose { lifecycle.removeObserver(listener); playback.close() }
    }
    LaunchedEffect(playback.playing) {
        while (playback.playing) {
            playback.update()
            delay(250)
        }
    }
    return playback
}

private fun transcript(remote: JSONObject?): String = when (remote?.optString("status")) {
    "uploading" -> "上传未完成"
    "saved" -> "尚未转写"
    "queued", "processing", "transcribing" -> "等待转写或正在处理"
    "failed" -> if (remote.optJSONArray("segments") == null) "语音转写失败" else "转写完成，课堂整理失败"
    "transcribed", "analyzing" -> "已转写，正在整理"
    "ready", "done", "complete", "completed" -> "已整理"
    else -> if (remote?.optJSONArray("segments") != null) "已有转写" else "转写状态待刷新"
}

@Composable
internal fun RecordingActions(
    client: Client, row: LocalRecording, player: RecordingPlayback, remote: JSONObject?,
    cloudChecked: Boolean, openPage: ((JSONObject) -> Unit)? = null,
    askSegment: ((JSONObject) -> Unit)? = null, dateLabel: String, review: ((ReviewStart) -> Unit)?,
    selected: Boolean, select: (Boolean) -> Unit, refreshCloud: () -> Unit,
) {
    val context = LocalContext.current
    val owner = client.workbookOwner
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val current = player.id == row.id
    val file = row.localAudio
    val size = Formatter.formatShortFileSize(context, row.size)
    val uploaded = row.state == RecordingUploadState.UPLOADED
    val verified = uploaded && remote != null && remote.optBoolean("audio_available", true) && remote.optLong("size") == row.size &&
        remote.optLong("received") == row.size && remote.optString("sha256").length == 64
    fun perform(work: suspend () -> String) {
        if (busy || owner.isBlank() || owner != client.workbookOwner) return
        busy = true
        player.notice = ""
        scope.launch {
            try { player.notice = work() }
            catch (e: CancellationException) { throw e }
            catch (e: IllegalStateException) { player.notice = e.message ?: "操作失败，请重试。" }
            catch (_: Exception) { player.notice = "操作未完成，请检查网络、保存位置和可用空间。" }
            finally { busy = false }
        }
    }
    val export = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("audio/wav")) { uri ->
        if (uri != null && file != null) perform {
            withContext(Dispatchers.IO) {
                val output = context.contentResolver.openOutputStream(uri, "wt") ?: error("无法写入所选位置。")
                val count = output.use { target -> file.inputStream().use { it.copyTo(target) } }
                check(count == row.size) { "导出不完整，请重试。" }
            }
            "已导出 WAV 原声 · $size"
        }
    }
    val stamp = row.uploadedAt?.let { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(it)) }
    val remoteState = when {
        !uploaded -> ""
        cloudChecked && remote?.optBoolean("audio_released") == true ->
            if (file == null) " · 云端原声已移除，已有转写和标记仍保留" else " · 云端原声已移除，可回听本机副本"
        cloudChecked && (remote == null || !remote.optBoolean("audio_available", true)) ->
            if (file == null) " · 本机和云端都没有可用原声，请查找原设备或导出副本" else " · 云端缺少原声，保留本机副本"
        remote?.optBoolean("archived") == true -> " · 原声已归档，已解除课程关联"
        else -> " · " + transcript(remote)
    }
    val archived = remote?.optBoolean("archived") == true
    var confirm by remember { mutableStateOf("") }
    if (confirm.isNotBlank()) EdgePanel(onDismissRequest = { confirm = "" },
        title = { Text(when (confirm) { "release" -> "释放本机副本？"; "archive" -> "解除课程关联？"; else -> "永久删除云端原声？" }) },
        text = { Text(when (confirm) {
            "release" -> "核对云端和本机内容一致后，只移除手机上的 WAV。下次回听需要联网下载。"
            "archive" -> "保留原声和转写，停止课堂整理。可在全部录音中继续回听。"
            else -> "这会永久删除云端原声及转写，无法撤销。请先导出备份。已保存在本机或其他设备的 WAV 会保留。"
        }) },
        confirmButton = { TextButton(onClick = {
            val action = confirm
            confirm = ""
            perform {
                if (player.id == row.id) player.close()
                when (action) {
                    "release" -> client.releaseRecording(row)
                    "archive" -> client.archiveRecording(row)
                    else -> client.purgeArchivedRecording(row)
                }
                refreshCloud()
                when (action) { "release" -> "已释放本机副本。"; "archive" -> "已归档原声。"; else -> "已删除云端原声。" }
            }
        }) { Text(if (confirm == "delete") "永久删除" else "确认") } },
        dismissButton = { TextButton(onClick = { confirm = "" }) { Text("取消") } })
    val label = if (file == null) "本机无副本" else "本机 $size"
    val syncTimes = listOfNotNull(stamp?.let { "上传于 $it" }, row.downloadedAt?.let {
        "本机下载于 " + DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(it))
    })
    val secondary=ButtonDefaults.textButtonColors(contentColor=CalmMuted)
    val segments = remember(remote) { remote?.optJSONArray("segments")?.objects().orEmpty() }
    var expanded by remember(row.id, selected) { mutableStateOf("") }
    val manage = expanded == "manage"
    val showTranscript = expanded == "transcript"
    val showMarks = expanded == "marks"
    fun toggle(section: String) { expanded = if (expanded == section) "" else section }
    val lesson = row.lessonId
    val reviewLesson = if (uploaded && lesson != null) review else null
    val failure = uploaded && (remote?.optString("status") == "failed" ||
        (cloudChecked && (remote == null || remote.optBoolean("audio_released") || !remote.optBoolean("audio_available", true))))
    val stillSelected by rememberUpdatedState(selected)
    fun download(offset: Long? = null) = perform {
        val wasPlaying = player.id
        client.restoreRecording(row, requireNotNull(remote).getString("sha256"))
        if (offset != null && stillSelected && owner == client.workbookOwner && player.id == wasPlaying) {
            val local = client.recordingItems().firstOrNull { it.id == row.id && it.localAudio != null }
                ?: error("原声暂时不可用。")
            player.play(local, offset)
            ""
        } else "原声已下载"
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (file != null) {
            val action = if (!current) "回听原声" else if (player.preparing) "准备播放" else if (player.playing) "暂停" else "播放"
            FilledTonalIconButton(onClick = { select(true); player.play(row) }, enabled = !current || !player.preparing,
                modifier = Modifier.semantics { contentDescription = action }) {
                if (current && player.preparing) CircularProgressIndicator(Modifier.size(19.dp), strokeWidth = 2.dp)
                else PlayPauseGlyph(current && player.playing)
            }
        }
        else if (verified) {
            FilledTonalIconButton(onClick = { download() }, enabled = !busy,
                modifier = Modifier.semantics { contentDescription = if (busy) "下载中" else "下载原声" }) {
                if (busy) CircularProgressIndicator(Modifier.size(19.dp), strokeWidth = 2.dp)
                else CalmGlyph("download", Modifier.size(20.dp))
            }
        } else Box(Modifier.size(48.dp),contentAlignment=Alignment.Center) { CalmGlyph("audio") }
        val hint = if (selected) "收起录音" else "展开录音"
        Row(Modifier.weight(1f).heightIn(min = 52.dp).clickable(onClickLabel = hint) { select(!selected) },
            verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(row.course ?: "临时录音", style = MaterialTheme.typography.titleMedium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                val state = when {
                    current && player.playing -> "播放中"
                    failure -> if (remote?.optString("status") == "failed") "处理失败" else "原声异常"
                    row.state == RecordingUploadState.FAILED -> "上传失败"
                    row.state == RecordingUploadState.UNASSIGNED -> "待关联"
                    row.state == RecordingUploadState.UPLOADING -> "上传中"
                    row.state == RecordingUploadState.SAVED -> "待上传"
                    archived -> "已归档"
                    else -> ""
                }
                Text(listOfNotNull(dateLabel, if (row.offsets.isEmpty()) null else "${row.offsets.size} 处疑点",
                    state.ifBlank { null }).joinToString(" · "), style = MaterialTheme.typography.bodySmall,
                    color = if (failure || row.state == RecordingUploadState.FAILED) MaterialTheme.colorScheme.error else CalmMuted)
            }
            CompositionLocalProvider(LocalContentColor provides CalmMuted) {
                CalmGlyph(if (selected) "chevron-down" else "forward",Modifier.size(17.dp))
            }
        }
    }
    if (!selected) return
    if (failure) Text(remoteState.removePrefix(" · "), style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.error)
    else if (file == null && !verified && cloudChecked) Text("原声暂时不可用，请刷新云端状态。",
        color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
    if (manage) {
        Text(label + if (failure) "" else remoteState, style = MaterialTheme.typography.bodySmall, color = CalmMuted)
        if (syncTimes.isNotEmpty()) Text(syncTimes.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = CalmMuted)
        @OptIn(ExperimentalLayoutApi::class)
        FlowRow(modifier=Modifier.fillMaxWidth()) {
            if (file != null) TextButton(enabled = !busy, colors=secondary, onClick = {
                val time = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ROOT).format(Date(row.createdAt))
                try { export.launch("课堂原声-$time.wav") }
                catch (_: Exception) { player.notice = "无法打开系统文件选择器。" }
            }) { Text("导出 WAV") }
            if (verified && file != null) TextButton(enabled = !busy, colors=secondary,onClick = { confirm = "release" }) { Text("释放本机副本") }
            if (verified && !archived) TextButton(enabled = !busy, colors=secondary,onClick = { confirm = "archive" }) { Text("归档原声") }
            if (archived) TextButton(enabled = !busy,colors=ButtonDefaults.textButtonColors(contentColor=MaterialTheme.colorScheme.error),
                onClick = { confirm = "delete" }) { Text("永久删除云端原声") }
        }
    }
    @OptIn(ExperimentalLayoutApi::class)
    FlowRow(modifier=Modifier.fillMaxWidth()) {
        if (row.offsets.isNotEmpty() && (file != null || reviewLesson != null)) {
            TextButton(onClick = { toggle("marks") }) {
                Text(if (showMarks) "收起疑点" else "疑点 · ${row.offsets.size}")
            }
        }
        if (segments.isNotEmpty() && file != null) {
            TextButton(colors = secondary, onClick = { toggle("transcript") }) {
                Text(if (showTranscript) "收起转写" else "按句回听")
            }
        }
        if (reviewLesson != null && lesson != null && row.pageMarks.isNotEmpty() && !row.pagesPending) TextButton(colors = secondary, onClick = {
            player.pause()
            reviewLesson(ReviewStart(lesson = lesson, mark = row.pageMarks.first().id))
        }) { Text("课堂补读") }
        CalmIcon(if (manage) "close" else "more", if (manage) "收起录音管理" else "管理录音与导出") { toggle("manage") }
        if (verified && !archived && remote?.optString("status") in listOf("saved", "failed")) {
            TextButton(enabled = !busy, onClick = { perform {
                client.apiCall("classroom/recordings/${row.id}/process", "POST", JSONObject())
                refreshCloud()
                "已请求处理录音，原声保留在本机或云端。"
            } }) { Text(if (remote?.optJSONArray("segments") != null) "重试整理" else if (failure) "重试转写" else "开始转写") }
        }
    }
    if (segments.isNotEmpty() && file != null && showTranscript) {
            val list=androidx.compose.foundation.lazy.rememberLazyListState()
            val active=if(!current) -1 else segments.indexOfFirst{
                player.position>=it.optLong("start_ms") && player.position<it.optLong("end_ms")
            }
            LaunchedEffect(active){if(active>=0)list.scrollToItem(active)}
            androidx.compose.foundation.lazy.LazyColumn(state=list,modifier=Modifier.fillMaxWidth().heightIn(max=184.dp)){
                items(segments.size){index->
                    val segment=segments[index]
                    val at=segment.getLong("start_ms")
                    TextButton(enabled=!current||!player.preparing,onClick={player.play(row,at)}){
                        Text(clock(at)+"   "+segment.optString("text"),color=if(index==active)CalmBlue else CalmMuted)
                    }
                }
            }
    }
    if (current && !player.preparing) {
        var dragging by remember { mutableStateOf<Float?>(null) }
        val ms = dragging?.toLong() ?: player.position
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { player.seek(ms - 5000, player.playing) },
                modifier = Modifier.semantics { contentDescription = "后退 5 秒" }) { Text("−5s", color = CalmMuted) }
            Slider(modifier = Modifier.weight(1f), value = ms.toFloat(), valueRange = 0f..player.duration.coerceAtLeast(1).toFloat(),
                onValueChange = { dragging = it }, onValueChangeFinished = {
                    dragging?.let { player.seek(it.toLong(), player.playing) }
                    dragging = null
                })
            IconButton(onClick = { player.seek(ms + 5000, player.playing) },
                modifier = Modifier.semantics { contentDescription = "前进 5 秒" }) { Text("+5s", color = CalmMuted) }
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(clock(ms) + " / " + clock(player.duration), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
            TextButton(colors=secondary,onClick = player::cycleSpeed) { Text(player.speed.toString() + "×") }
            val canMark = !busy && row.state != RecordingUploadState.UPLOADING
            IconButton(enabled = canMark, modifier = Modifier.semantics { contentDescription = "标疑点" }, onClick = { perform {
                client.updateTimeMark(row, ms, false)
                refreshCloud()
                "已标记 " + clock(ms)
            } }) { DoubtBookmark(canMark, false) }
        }
        val currentIndex = segments.indexOfFirst { ms >= it.optLong("start_ms") && ms < it.optLong("end_ms") }
        if (currentIndex >= 0) {
            val segment = segments[currentIndex]
            val links = remote?.optJSONArray("evidence")?.objects().orEmpty().filter {
                it.optInt("segment", -1) == currentIndex && it.optionalText("material_id") != null
            }
            fun segmentSource(link: JSONObject?): JSONObject {
                val target=JSONObject().put("recording_id",row.id).put("segment",currentIndex)
                    .put("start_ms",segment.getLong("start_ms")).put("course",row.course)
                if(link!=null && link.optInt("page")>0)target.put("asset_id",link.getString("material_id"))
                    .put("page",link.getInt("page")).put("link_id",link.optionalText("link_id"))
                return target
            }
            if (!showTranscript) Text(segment.optString("text"), color = CalmBlue, style = MaterialTheme.typography.titleSmall)
            Row(Modifier.horizontalScroll(rememberScrollState())) {
                if (openPage != null) links.forEach { linked ->
                    val asset = linked.getString("material_id")
                    val page = linked.optInt("page")
                    val name = if (links.size > 1) client.files.firstOrNull { it.id == asset }?.name.orEmpty() else ""
                    TextButton(onClick = {
                        player.pause()
                        openPage(if (page > 0) segmentSource(linked)
                            else JSONObject().put("asset_id",asset).put("page",1))
                    }) { Text("打开" + name + if (page > 0) "第 $page 页" else "课件首页") }
                }
                if (!archived && askSegment != null) TextButton(onClick = {
                    player.pause()
                    askSegment(segmentSource(links.singleOrNull()))
                }) { Text("问这一段") }
            }
        }
        player.previous?.let { at ->
            TextButton(onClick = { player.returnToPrevious() }) { Text("回到 " + clock(at)) }
        }
    }
    val offsets = row.offsets
    if (showMarks && offsets.isNotEmpty()) {
        androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxWidth().heightIn(max = 224.dp)) {
          items(offsets.size, key = { offsets[it] }) { index ->
            val offset = offsets[index]
            @OptIn(ExperimentalLayoutApi::class)
            FlowRow(Modifier.fillMaxWidth()) {
                if (file != null) TextButton(enabled = !current || !player.preparing,
                    onClick = { player.play(row, offset) }) { Text("回听 " + clock(offset)) }
                else if (verified) TextButton(enabled = !busy, onClick = { download(offset) }) {
                    Text(if (busy) "下载中…" else "下载并回听 " + clock(offset))
                }
                else Text(clock(offset),Modifier.padding(vertical = 12.dp),color = CalmMuted)
                if (reviewLesson != null && lesson != null && (row.pagesPending || offset in row.marksMs)) {
                    TextButton(colors = secondary, onClick = {
                        player.pause()
                        reviewLesson(ReviewStart(lesson = lesson, recording = row.id, offsetMs = offset))
                    }) { Text("补标页码") }
                }
                if (file != null && offset in row.marksMs) TextButton(enabled = !busy, colors = secondary, onClick = { perform {
                    client.updateTimeMark(row, offset, true)
                    refreshCloud()
                    "已移除时间标记，原页疑点保留。"
                } }) { Text("移除") }
            }
          }
        }
    }
}

// A recording can cross a slide boundary while the player remains open.
// Only attach the recording to a note when this sentence actually links to the page.
internal class PlaybackPages(recording: JSONObject, lesson: JSONObject?) {
    val released=recording.optBoolean("audio_released")
    private val segments = recording.optJSONArray("segments")?.objects().orEmpty()
    private val links = recording.optJSONArray("evidence")?.objects().orEmpty().filter {
        it.optionalText("material_id") != null && it.optInt("page") > 0
    }.groupBy { it.optInt("segment", -1) }
    private val course = lesson?.optionalText("course_id")
    private val material = lesson?.optionalText("material_id")
    private val id = recording.getString("id")

    private fun indexAt(ms:Long)=segments.indexOfFirst { ms>=it.optLong("start_ms") && ms<it.optLong("end_ms") }
    fun nearby(mark:Int):List<Pair<Int,JSONObject>> =
        ((mark-1)..(mark+1)).mapNotNull { i -> segments.getOrNull(i)?.let { i to it } }

    fun sentence(ms:Long):String? {
        // Older transcripts give the beginning of each sentence only. The next
        // sentence limits the excerpt, but never infer evidence links this way.
        val segment=segments.lastOrNull { it.has("start_ms") && it.optLong("start_ms")<=ms } ?:return null
        if(segment.has("end_ms") && ms>=segment.optLong("end_ms"))return null
        return segment.optionalText("text")
    }

    fun at(ms: Long): List<JSONObject> {
        val index = indexAt(ms)
        val matches = if (index >= 0) links[index].orEmpty() else emptyList()
        if (matches.isEmpty()) {
            val asset = material ?: return emptyList()
            return listOf(JSONObject().put("asset_id", asset).put("course_id", course).put("page", 1))
        }
        return matches.map { link ->
            JSONObject().put("asset_id", link.getString("material_id")).put("course_id", course)
                .put("page", link.getInt("page")).put("recording_id", id).put("segment", index)
                .put("link_id", link.optionalText("link_id")).put("start_ms", segments[index].getLong("start_ms"))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun WorkbookAudio(client: Client, source: JSONObject, returnLabel: String = "作业本", ask: ((JSONObject)->Unit)? = null, openPage: (JSONObject, Long) -> Unit, close: () -> Unit) {
    val id = source.getString("recording_id")
    val at = source.optLong("play_ms",source.optLong("start_ms",0L))
    val stopAt=source.optLong("end_ms",0L)
    var limit by remember(id,at){mutableLongStateOf(stopAt)}
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var player by remember(id,at) { mutableStateOf<MediaPlayer?>(null) }
    var position by remember(id,at) { mutableLongStateOf(source.optLong("resume_ms", at)) }
    var pages by remember(id,at) { mutableStateOf<PlaybackPages?>(null) }
    LaunchedEffect(id, at) {
        runCatching {
            val rec = (client.apiCall("classroom/recordings") as org.json.JSONArray).objects().first { it.optString("id") == id }
            val lesson = client.timetable.ifEmpty(client::cachedLessons).find { it.optString("id") == rec.optionalText("lesson_id") }
            pages = PlaybackPages(rec, lesson)
        }
    }
    var duration by remember(id,at) { mutableLongStateOf(0L) }
    var playing by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    fun stop() {
        player?.release()
        player = null
        playing = false
    }
    fun start() {
        stop()
        failed = false
        player = client.playCitation(Citation(id, position, "", "", null, "")) { failed=true; stop() }
    }
    DisposableEffect(id, at, lifecycle) {
        if (!source.has("resume_ms")) start()
        val listener = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_PAUSE) stop() }
        lifecycle.addObserver(listener)
        onDispose { lifecycle.removeObserver(listener); stop() }
    }
    LaunchedEffect(player) {
        val media = player ?: return@LaunchedEffect
        while (isActive && player === media) {
            delay(250)
            if (player !== media) break
            val running = runCatching { media.isPlaying }.getOrDefault(false)
            if (running || playing) {
                position = media.currentPosition.toLong()
                duration = media.duration.toLong().coerceAtLeast(0L)
                if(limit>0L && position>=limit){stop();position=at;break}
            }
            playing = running
        }
    }
    ModalBottomSheet(onDismissRequest=close,sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),
        containerColor=MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().verticalScroll(rememberScrollState())
            .padding(horizontal=20.dp,vertical=12.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
            Text((source.optionalText("course")?:"课堂原声")+" · " + clock(source.optLong("start_ms",at))+
                (if(stopAt>0) "–"+clock(stopAt) else ""), style=MaterialTheme.typography.titleLarge)
            if(pages?.released==true)Text("原声已清理，保留课堂转写。",color=CalmMuted)
            else if (failed) Text("原声暂时不可用，请检查网络或文件是否还在。")
            else Text(clock(position) + if (duration > 0) " / " + clock(duration) else "",color=CalmMuted)
            @OptIn(ExperimentalLayoutApi::class)
            FlowRow(Modifier.fillMaxWidth()){
                if(pages?.released!=true)FilledTonalButton(onClick={
                    if (playing) stop()
                    else { if (duration > 0 && position >= duration) position=at; start() }
                }) { Text(if (playing) "暂停" else "播放") }
                if(pages?.released!=true)TextButton(onClick={ position=at;limit=stopAt;start() }) { Text("重听这段") }
                if(ask!=null&&source.has("segment"))TextButton(onClick={stop();ask(source)}){Text("问阿蓝")}
                TextButton(onClick=close,colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){ Text("返回$returnLabel") }
            }
            if(source.optBoolean("preview")&&source.has("segment")){
                source.optionalText("quote")?.let { quote ->
                    Text(quote,style=MaterialTheme.typography.bodyLarge)
                }
                Text("附近转写可能有误，可回听核对。",style=MaterialTheme.typography.bodySmall,color=CalmMuted)
                pages?.nearby(source.getInt("segment"))?.forEach{ (index,segment) ->
                    val ms=segment.optLong("start_ms")
                    Row(Modifier.fillMaxWidth(), verticalAlignment=Alignment.Top){
                        TextButton(enabled=pages?.released!=true,onClick={position=ms;limit=0;start()},
                            contentPadding=PaddingValues(horizontal=4.dp)){Text(clock(ms))}
                        Text(segment.optString("text"),modifier=Modifier.weight(1f).padding(vertical=9.dp,horizontal=6.dp),
                            color=if(index==source.optInt("segment"))MaterialTheme.colorScheme.onSurface else CalmMuted,
                            style=MaterialTheme.typography.bodyMedium)
                    }
                }
            }else pages?.sentence(position)?.let { text->Text(text,style=MaterialTheme.typography.bodyLarge) }
            pages?.at(position)?.forEach { target ->
                TextButton(onClick = {
                    if (playing) position = runCatching { player?.currentPosition?.toLong() }.getOrNull() ?: position
                    stop()
                    openPage(target, position)
                }) {
                    val file = client.files.firstOrNull { it.id == target.getString("asset_id") }
                    Text(if (target.has("segment")) "打开" + (file?.name ?: "对应课件") + " · 第 " + target.getInt("page") + " 页"
                         else "打开本节课件首页")
                }
            }
        }
    }
}
