package dev.learning.agent

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.io.File
import java.io.IOException
import java.util.Locale

/** A foreground-only microphone. A lesson or a backgrounded activity takes it back immediately. */
private class Utterance(val path: File, val mic: AudioRecord, val interrupted: () -> Unit) {
    @Volatile var listening = true
    @Volatile var error: String? = null
    val writer = Thread({
        try {
            path.outputStream().buffered().use { out ->
                val block = ByteArray(3200)
                var bytes = 0
                while (listening) {
                    val n = mic.read(block, 0, block.size)
                    if (n < 0 && listening) throw IOException("麦克风读取中断，可以重新口述。")
                    if (n > 0) {
                        bytes += n
                        if (bytes > 64*1024*1024) throw IOException("本次口述过长，请分两次录制。")
                        out.write(block, 0, n)
                    }
                }
            }
        } catch (e: Exception) { error = e.message ?: "录音中断" }
    }, "english-utterance")

    fun stop() {
        listening = false
        runCatching { mic.stop() }
        writer.join()
        mic.release()
    }
}

internal object SpeechMicrophone {
    private var current: Utterance? = null

    @SuppressLint("MissingPermission")
    @Synchronized fun start(context: Context, onInterrupt: () -> Unit) {
        check(Recorder.captureState.value.phase == CapturePhase.IDLE && current == null) { "课堂正在录音，结束后可以开始口述。" }
        check(context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        val dir = File(context.cacheDir, "english-speech").apply { mkdirs() }
        dir.listFiles()?.filter { it.isFile && it.extension == "pcm" }?.forEach { it.delete() }
        val buffer = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        check(buffer > 0) { "设备未能打开麦克风" }
        val mic = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(buffer, 6400))
        try {
            val utterance = Utterance(File.createTempFile("utterance-", ".pcm", dir), mic, onInterrupt)
            mic.startRecording()
            check(mic.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "设备未能开始录音" }
            current = utterance
            utterance.writer.start()
        } catch (e: Exception) { mic.release(); throw e }
    }

    @Synchronized fun finish(): File {
        val capture = checkNotNull(current) { "这次口述已结束" }
        current = null
        capture.stop()
        val problem = capture.error
        if (problem != null || capture.path.length() == 0L) {
            capture.path.delete()
            throw IOException(problem ?: "没有录到声音，请再试一次。")
        }
        return capture.path
    }

    @Synchronized fun interrupt() {
        val capture = current ?: return
        current = null
        capture.stop()
        capture.path.delete()
        capture.interrupted()
    }
}

private enum class SpeechStage { READING, READY, LISTENING, TRANSCRIBING, REVIEW, RETRY }

@Composable
internal fun SpeechPractice(client: Client, close: () -> Unit, prompt: String? = null,
                            submitLabel: String = "给我反馈", canSubmit: Boolean = true, dictation: Boolean = false,
                            send: (String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val classroom by Recorder.captureState.collectAsState()
    var stage by remember { mutableStateOf(if(prompt==null) SpeechStage.READY else SpeechStage.READING) }
    var audio by remember { mutableStateOf<File?>(null) }
    var words by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    DisposableEffect(Unit) { onDispose { SpeechMicrophone.interrupt(); audio?.delete() } }
    fun start() {
        runCatching { SpeechMicrophone.start(context) {
            stage = SpeechStage.READY; error = "这次口述已停止，回到这里可以重新开始。"
        } }.onSuccess {
            words = ""; error = ""; audio?.delete(); audio = null; stage = SpeechStage.LISTENING
        }.onFailure { error = it.message ?: "暂时无法打开麦克风" }
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        if (it) start() else error = "开始口述需要麦克风权限。"
    }
    fun begin() {
        if (classroom.phase != CapturePhase.IDLE || !MainActivity.visible) {
            error = "现在无法打开口述，课堂录音结束或回到前台后可继续。"
            stage = SpeechStage.READY
            return
        }
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) start()
        else permission.launch(Manifest.permission.RECORD_AUDIO)
    }
    fun transcribe(file: File) {
        stage = SpeechStage.TRANSCRIBING; error = ""
        scope.launch {
            try { words = client.transcribeUtterance(file); stage = SpeechStage.REVIEW }
            catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                error = when (e) {
                    is java.io.EOFException, is java.net.SocketException, is java.net.SocketTimeoutException ->
                        "连接中断了，点重试可以继续用刚才的录音。"
                    else -> e.message?.takeIf { text -> text.any { ch -> ch.code in 0x3400..0x9fff } }
                        ?: "转写连接中断了，可以用刚才的录音重试。"
                }
                stage = SpeechStage.RETRY
            }
        }
    }
    LaunchedEffect(classroom.phase) {
        if (classroom.phase!=CapturePhase.IDLE && stage==SpeechStage.READING) {
            stage=SpeechStage.READY
            error="课堂正在录音，结束后可以继续。"
        }
    }
    if (stage==SpeechStage.READING && prompt!=null) ReadAloud(prompt) { read ->
        stage = SpeechStage.READY
        if(read) begin() else error = "当前设备没能朗读这道题，你仍可以直接口述。"
    }
    EdgePanel(onDismissRequest = close, title = { Text(if(dictation) "语音输入" else if(prompt==null) "英语口述" else "听题作答") },
        text = { Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            when (stage) {
                SpeechStage.READING -> Text("正在朗读题目，读完后开始听你的答案。")
                SpeechStage.READY -> if (classroom.phase != CapturePhase.IDLE) Text("课堂正在录音，结束后可以开始口述。")
                SpeechStage.LISTENING -> Text("正在听，你说完再点结束。")
                SpeechStage.TRANSCRIBING -> Text("正在整理这次口述…")
                SpeechStage.REVIEW -> OutlinedTextField(words, { words = it }, modifier = Modifier.fillMaxWidth(),
                    label = { Text("核对刚才说的话") }, minLines = 3)
                SpeechStage.RETRY -> Unit
            }
            if (dictation && client.chatDraft.length + words.trim().length + (if (client.chatDraft.isEmpty()) 0 else 1) > 16000) Text("超过消息上限，请缩短后继续。")
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            if (stage in listOf(SpeechStage.REVIEW, SpeechStage.RETRY))
                TextButton(enabled = classroom.phase == CapturePhase.IDLE, onClick = ::begin) { Text("重新口述") }
        } }, confirmButton = {
            when (stage) {
                SpeechStage.READING -> TextButton(onClick = ::begin) { Text("直接口述") }
                SpeechStage.READY -> TextButton(enabled = classroom.phase == CapturePhase.IDLE, onClick = ::begin) { Text("开始口述") }
                SpeechStage.LISTENING -> TextButton(onClick = {
                    try { val file = SpeechMicrophone.finish(); audio = file; transcribe(file) }
                    catch (e: Exception) { error = e.message ?: "录音没有保存"; stage = SpeechStage.READY }
                }) { Text("我说完了") }
                SpeechStage.REVIEW -> TextButton(enabled = words.trim().length in 1..16000 && canSubmit &&
                    (!dictation || client.chatDraft.length + words.trim().length + (if (client.chatDraft.isEmpty()) 0 else 1) <= 16000) &&
                    (prompt!=null || !client.chatRunning && !client.chatBusy && client.chatLoaded && !client.chatNeedsRefresh),
                    onClick = { send(words.trim()); close() }) { Text(submitLabel) }
                SpeechStage.RETRY -> TextButton(onClick = { audio?.let(::transcribe) }) { Text("重试转写") }
                SpeechStage.TRANSCRIBING -> Unit
            }
        }, dismissButton = { TextButton(onClick = close) { Text("取消") } })
}

@Composable internal fun ReadAloud(prompt: String, finished: (Boolean) -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val currentFinished by rememberUpdatedState(finished)
    DisposableEffect(prompt,lifecycle) {
        val main = Handler(Looper.getMainLooper())
        var active = true
        var engine: TextToSpeech? = null
        fun done(success:Boolean) { main.post { if(active) currentFinished(success) } }
        val reader = TextToSpeech(context.applicationContext) { status -> main.post {
            val tts = engine
            if (!active) return@post
            if (status!=TextToSpeech.SUCCESS || tts==null || !MainActivity.visible) { done(false); return@post }
            val language = if(prompt.any { it.code in 0x3400..0x9fff }) Locale.SIMPLIFIED_CHINESE else Locale.ENGLISH
            if(tts.setLanguage(language)<0 && (language!=Locale.SIMPLIFIED_CHINESE || tts.setLanguage(Locale.forLanguageTag("cmn"))<0)) {
                done(false); return@post
            }
            val chunks = prompt.chunked(1400)
            tts.setOnUtteranceProgressListener(object: UtteranceProgressListener() {
                override fun onStart(id:String) = Unit
                override fun onDone(id:String) { if(id==chunks.lastIndex.toString()) done(true) }
                @Deprecated("Android also calls the older error callback")
                override fun onError(id:String) { done(false) }
            })
            for ((index,chunk) in chunks.withIndex()) {
                if(tts.speak(chunk, if(index==0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD,
                        null,index.toString())==TextToSpeech.ERROR) { done(false); break }
            }
        } }
        engine = reader
        val observer = LifecycleEventObserver { _,event ->
            if (event==Lifecycle.Event.ON_STOP && active) {
                reader.stop(); currentFinished(false)
            }
        }
        lifecycle.addObserver(observer)
        onDispose { active=false; lifecycle.removeObserver(observer); reader.stop(); reader.shutdown() }
    }
}
