package dev.learning.agent

import android.media.AudioAttributes
import android.media.MediaPlayer
import android.text.format.Formatter
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.text.DateFormat
import java.text.SimpleDateFormat
import java.util.*
import kotlinx.coroutines.*
import org.json.JSONObject

private fun clock(ms: Long): String = String.format(Locale.ROOT, "%02d:%02d", ms / 60000, (ms / 1000) % 60)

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

    private fun resume() {
        try { media?.start(); playing = true } catch (_: Exception) { failed() }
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
    "failed" -> "整理失败"
    "transcribed", "analyzing" -> "已转写，正在整理"
    "ready", "done", "complete", "completed" -> "已整理"
    else -> if (remote?.optJSONArray("segments") != null) "已有转写" else "转写状态待刷新"
}

@Composable
internal fun RecordingActions(
    client: Client, row: LocalRecording, player: RecordingPlayback, remote: JSONObject?,
    cloudChecked: Boolean, refreshCloud: () -> Unit,
) {
    val context = LocalContext.current
    val owner = client.workbookOwner
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val current = player.id == row.id
    val file = row.localAudio
    val size = Formatter.formatShortFileSize(context, row.size)
    val uploaded = row.state == RecordingUploadState.UPLOADED
    val verified = uploaded && remote != null && remote.optLong("size") == row.size &&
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
        cloudChecked && remote == null -> " · 未找到云端原件"
        else -> " · " + transcript(remote)
    }
    val label = if (file == null) "本机无副本" else "本机 $size"
    Text(label + remoteState, style = MaterialTheme.typography.bodySmall, color = CalmMuted)
    if (stamp != null) Text("上传于 $stamp", style = MaterialTheme.typography.bodySmall, color = CalmMuted)
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.horizontalScroll(rememberScrollState())) {
        if (file != null) {
            TextButton(onClick = { player.play(row) }, enabled = !current || !player.preparing) {
                Text(if (!current) "回听原声" else if (player.preparing) "准备播放…" else if (player.playing) "暂停" else "播放")
            }
            TextButton(enabled = !busy, onClick = {
                val time = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ROOT).format(Date(row.createdAt))
                try { export.launch("课堂原声-$time.wav") }
                catch (_: Exception) { player.notice = "无法打开系统文件选择器。" }
            }) { Text("导出 WAV") }
        } else if (verified) {
            TextButton(enabled = !busy, onClick = { perform {
                client.restoreRecording(row, requireNotNull(remote).getString("sha256"))
                "已下载到本机，内容校验通过。"
            } }) { Text(if (busy) "下载中…" else "下载原声") }
        }
        if (verified && remote?.optString("status") in listOf("saved", "failed")) {
            TextButton(enabled = !busy, onClick = { perform {
                client.apiCall("classroom/recordings/${row.id}/process", "POST", JSONObject())
                refreshCloud()
                "已请求处理录音，原声保留在本机或云端。"
            } }) { Text(if (remote?.optString("status") == "failed") "重试整理" else "开始转写") }
        }
    }
    if (current && !player.preparing) {
        var dragging by remember { mutableStateOf<Float?>(null) }
        val ms = dragging?.toLong() ?: player.position
        Text(clock(ms) + " / " + clock(player.duration), style = MaterialTheme.typography.bodySmall)
        Slider(value = ms.toFloat(), valueRange = 0f..player.duration.coerceAtLeast(1).toFloat(),
            onValueChange = { dragging = it }, onValueChangeFinished = {
                dragging?.let { player.seek(it.toLong(), player.playing) }
                dragging = null
            })
        player.previous?.let { at ->
            TextButton(onClick = { player.returnToPrevious() }) { Text("回到 " + clock(at)) }
        }
    }
    if (file != null && row.offsets.isNotEmpty()) {
        Row(Modifier.horizontalScroll(rememberScrollState())) {
            row.offsets.forEach { offset ->
                TextButton(onClick = { player.play(row, offset) }) { Text("听 " + clock(offset)) }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun WorkbookAudio(client: Client, source: JSONObject, close: () -> Unit) {
    val id = source.getString("recording_id")
    val at = source.optLong("start_ms",0L)
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var player by remember(id,at) { mutableStateOf<MediaPlayer?>(null) }
    var position by remember(id,at) { mutableLongStateOf(at) }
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
        start()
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
            }
            playing = running
        }
    }
    ModalBottomSheet(onDismissRequest=close,containerColor=MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().padding(20.dp)) {
            Text("课堂原声 · " + clock(at), style=MaterialTheme.typography.titleLarge)
            if (failed) Text("原声暂时不可用，请检查网络或文件是否还在。")
            else Text(clock(position) + if (duration > 0) " / " + clock(duration) else "")
            Row {
                TextButton(onClick={
                    if (playing) stop()
                    else { if (duration > 0 && position >= duration) position=at; start() }
                }) { Text(if (playing) "暂停" else "播放") }
                TextButton(onClick={ position=at; start() }) { Text("重听这句") }
                TextButton(onClick=close){ Text("返回作业本") }
            }
        }
    }
}
