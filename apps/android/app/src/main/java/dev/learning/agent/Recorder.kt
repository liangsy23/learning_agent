package dev.learning.agent

import android.Manifest
import android.app.*
import android.content.*
import android.content.pm.PackageManager
import android.media.*
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.widget.*
import java.io.*
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

internal enum class CapturePhase { IDLE, STARTING, RECORDING, STOPPING }

internal object RecordingSpace {
    private const val reserve = 4L*1024*1024
    fun canStart(bytes:Long) = bytes >= 2*reserve
    fun canContinue(bytes:Long) = bytes >= reserve
    fun warning(bytes:Long):String? = when {
        !canStart(bytes) -> "录音空间不足，请先导出原声并腾出空间。"
        bytes < 160L*1024*1024 -> "本机空间较少，约可录 " + (bytes-reserve)/1920000L + " 分钟，请先导出并腾出空间。"
        else -> null
    }
}

// Recheck pause after the blocking microphone read, before committing the buffer.
internal fun appendRecordingBuffer(out:OutputStream, data:ByteArray, count:Int, paused:Boolean):Int {
    if (paused) return 0
    check(count > 0)
    out.write(data,0,count)
    return count
}

internal data class CaptureState(
    val phase: CapturePhase = CapturePhase.IDLE,
    val startedAt: Long? = null,
    val course: String? = null,
    val notice: String? = null,
    val recordingId: String? = null,
    val markCount: Int = 0,
    val lastMarkMs: Long? = null,
    val automaticLesson: String? = null,
    val paused: Boolean = false,
    val elapsedMs: Long = 0L,
    // The same completion is visible across destinations, with one lifetime.
    val noticeUntil: Long = if (notice.isNullOrBlank()) 0L else SystemClock.elapsedRealtime() + 5000L,
)

// Only the non-exported activity behind the explicit “开始录音” action can request the microphone.
class ConfirmLesson : Activity() {
    private fun lesson() = Classes(this).lesson(intent.data?.schemeSpecificPart)?.takeIf { it.matchesIntent(intent) }
    private var handled = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        handled=state?.getBoolean("asking")?:false
    }

    override fun onSaveInstanceState(out:Bundle) {
        out.putBoolean("asking",handled)
        super.onSaveInstanceState(out)
    }

    override fun onPostResume() {
        super.onPostResume()
        if(handled)return
        handled=true
        val item=lesson()
        if(item==null||intent.action!=RECORD_CLASS){
            Toast.makeText(this,"这节课已变化，请查看最新课表。",Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)start()
        else requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO),42)
    }

    override fun onRequestPermissionsResult(code:Int,permissions:Array<String>,grants:IntArray) {
        super.onRequestPermissionsResult(code,permissions,grants)
        if(code==42 && grants.firstOrNull()==PackageManager.PERMISSION_GRANTED) start()
        else {
            Toast.makeText(this,"未授权麦克风，未开始录音。",Toast.LENGTH_LONG).show()
            lesson()?.let { startActivity(lessonAction(this,it,false)) }
            finish()
        }
    }

    private fun start(){
        val item=lesson()
        if(item==null) Toast.makeText(this,"上课安排有变，未开始录音。",Toast.LENGTH_LONG).show()
        else {
            try {
                if(Recorder.captureState.value.phase==CapturePhase.IDLE){
                    startForegroundService(Intent(this,Recorder::class.java).setData(intent.data)
                        .setAction(RECORD_CLASS).putExtra(LESSON_VERSION,item.classVersion()))
                }else Toast.makeText(this,"已有录音，未启动第二段。",Toast.LENGTH_SHORT).show()
            }catch(_:RuntimeException){
                Toast.makeText(this,"无法开始录音，请在课程中重试。",Toast.LENGTH_LONG).show()
            }
            startActivity(lessonAction(this,item,false))
        }
        finish()
    }
}

class Recorder : Service() {
    companion object {
        private const val MANUAL_START = "dev.learning.agent.START_CLASS_RECORDING"
        private const val AUTO_START = "dev.learning.agent.AUTO_CLASS_RECORDING"
        private const val STOP = "stop"
        val activeCourse = androidx.compose.runtime.mutableStateOf<String?>(null)
        private val capture = MutableStateFlow(CaptureState())
        internal val captureState = capture.asStateFlow()
        @Volatile private var current: File? = null
        @Volatile private var automaticEndMs = Long.MAX_VALUE

        fun automaticIntent(context: Context, lesson: String) =
            Intent(context, Recorder::class.java).setAction(AUTO_START).setData(android.net.Uri.fromParts("lesson", lesson, null))

        internal fun updateAutomaticWindow(lesson: org.json.JSONObject?) {
            val id = capture.value.automaticLesson ?: return
            val now = System.currentTimeMillis()
            automaticEndMs = if (lesson != null && lesson.optString("id") == id && !lesson.optBoolean("cancelled") &&
                lesson.optLong("starts") * 1000 <= now) lesson.getLong("ends") * 1000 else now
        }

        fun startIntent(context: Context) = Intent(context, Recorder::class.java).setAction(MANUAL_START)

        fun stopIntent(context: Context) = Intent(context, Recorder::class.java).setAction(STOP)

        internal fun togglePause() {
            capture.update { if (it.phase == CapturePhase.RECORDING) it.copy(paused = !it.paused) else it }
        }

        @Synchronized
        internal fun markDoubt(
            context: Context, expectedId: String? = null, asset: String? = null, page: Int? = null,
        ): Boolean {
            val state = capture.value
            val recId = state.recordingId ?: return false
            if (state.phase != CapturePhase.RECORDING || expectedId != null && recId != expectedId) return false
            val c = Classes(context)
            val key = c.identity.takeIf(String::isNotEmpty) ?: return false
            val directory = c.directory(key)
            val audio = current ?: return false
            if (audio.parentFile != directory || !audio.name.endsWith("_$recId.part")) return false
            // System uptime includes time waiting for AudioRecord. Anchor to audio
            // already written so stopping or recovering the file cannot strand a tap.
            val elapsed = recordedOffsetMs(audio.length())
            val total = runCatching {
                val tap = asset?.let { LessonTap.at(recId, elapsed, it, requireNotNull(page)) }
                RecordingStore(directory).addMark(recId, elapsed, tap)
            }.getOrDefault(0)
            if (total > state.markCount) {
                capture.update { if (it.recordingId == recId) it.copy(markCount = total, lastMarkMs = elapsed) else it }
                return true
            }
            return false
        }

        @Synchronized
        private fun open(dir: File, row: LocalRecording): File {
            return File(dir, "${row.lessonId ?: "draft"}_${row.id}.part").also { current = it }
        }

        @Synchronized
        private fun finishFile(f: File): Boolean {
            if (current == f) capture.update { it.copy(phase = CapturePhase.STOPPING) }
            val length = ((f.length() - 44) / 2) * 2
            if (length <= 0) {
                f.delete()
                return false
            }
            RandomAccessFile(f, "rw").use {
                val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
                header
                    .put("RIFF".toByteArray())
                    .putInt(length.toInt() + 36)
                    .put("WAVEfmt ".toByteArray())
                    .putInt(16)
                    .putShort(1)
                    .putShort(1)
                    .putInt(16000)
                    .putInt(32000)
                    .putShort(2)
                    .putShort(16)
                    .put("data".toByteArray())
                    .putInt(length.toInt())
                it.setLength(length + 44)
                it.write(header.array())
                it.fd.sync()
            }
            check(f.renameTo(File(f.parentFile, f.nameWithoutExtension + ".wav")))
            return true
        }

        @Synchronized
        fun recover(dir: File) {
            var recovered = false
            dir.listFiles { f -> f.extension == "part" && f != current }?.forEach {
                if (runCatching { finishFile(it) }.getOrDefault(false)) recovered = true
            }
            if (recovered) RecordingStore.updated()
        }
    }

    @Volatile private var running = false
    private val main = Handler(Looper.getMainLooper())

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            if (current == null) stopSelf(startId) else requestStop()
            return START_NOT_STICKY
        }
        if (running || current != null) return START_NOT_STICKY
        val c = Classes(this)
        val manual = intent?.action == MANUAL_START
        val automatic = intent?.action == AUTO_START
        val (identity, lesson) = synchronized(Classes::class.java) {
            c.identity to if (manual) c.activeLesson() else c.lesson(intent?.data?.schemeSpecificPart)?.takeIf{intent!=null && it.matchesIntent(intent)}
        }
        if (identity.isEmpty() || (!manual && lesson == null) || (automatic && !c.automaticRecording)) {
            capture.value = CaptureState(notice = "无法开始录音，请检查登录和课表")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        val course = lesson?.getString("course") ?: "临时课堂"
        SpeechMicrophone.interrupt()
        val row = LocalRecording(
            id = UUID.randomUUID().toString(),
            lessonId = lesson?.getString("id"),
            course = lesson?.getString("course"),
            state = if (lesson == null) RecordingUploadState.UNASSIGNED else RecordingUploadState.SAVED,
            createdAt = System.currentTimeMillis(),
        )
        val stop =
            PendingIntent.getService(
                this,
                1,
                stopIntent(this),
                PendingIntent.FLAG_IMMUTABLE,
            )
        automaticEndMs = if (automatic) lesson!!.getLong("ends") * 1000 else Long.MAX_VALUE
        capture.value = CaptureState(CapturePhase.STARTING, course = course, recordingId = row.id,
            automaticLesson = if (automatic) row.lessonId else null)
        val f = try {
            startForeground(
                4110,
                Notification.Builder(this, "record")
                    .setContentTitle("课堂录音 · $course")
                    .setSmallIcon(R.drawable.ic_alan_notification)
                    .setOngoing(true)
                    .setUsesChronometer(true)
                    .addAction(Notification.Action.Builder(null, "结束", stop).build())
                    .setContentIntent(
                        PendingIntent.getActivity(
                            this,
                            0,
                            Intent(this, MainActivity::class.java),
                            PendingIntent.FLAG_IMMUTABLE,
                        )
                    )
                    .build(),
            )
            val dir = c.directory(identity)
            if (!RecordingSpace.canStart(dir.usableSpace)) throw IOException("空间不足")
            RecordingStore(dir).save(row)
            open(dir, row)
        } catch (_: Exception) {
            capture.value = CaptureState(notice = "无法开始录音，请检查麦克风权限和储存空间")
            if (automatic && lesson != null) promptRecording(c, lesson)
            stopSelf(startId)
            return START_NOT_STICKY
        }
        if(lesson!=null)c.manager.cancel(lesson.getString("id"),1)
        running = true
        Thread {
                val recorded = runCatching { record(f) }
                val saved = runCatching { f.exists() && finishFile(f) }
                main.post {
                    current = null
                    activeCourse.value = null
                    val notice = when {
                        saved.isFailure -> "录音未能整理完成，已保留本机片段"
                        recorded.isFailure && saved.getOrNull() == true -> "录音中断，已保留录到的部分"
                        recorded.isFailure -> "录音失败，请检查麦克风和储存空间"
                        saved.getOrNull() == true && row.lessonId == null -> "录音已保存在本机，待关联课次"
                        saved.getOrNull() == true -> "录音已保存，等待上传"
                        else -> "录音太短，未保存"
                    }
                    capture.value = CaptureState(notice = notice)
                    if (automatic && recorded.isFailure && lesson != null && c.lesson(row.lessonId) != null) promptRecording(c, lesson)
                    RecordingStore.updated()
                    try {
                        if (saved.getOrNull() == true && row.lessonId != null && c.identity == identity) c.jobs()
                    } catch (_: RuntimeException) {
                        capture.value = CaptureState(notice = "录音已保存在本机，请稍后重试上传")
                    } finally {
                        stopSelf()
                    }
                }
            }
            .start()
        return START_NOT_STICKY
    }

    private fun requestStop() {
        running = false
        capture.update {
            if (it.phase == CapturePhase.IDLE) it else it.copy(phase = CapturePhase.STOPPING)
        }
    }

    private fun record(f: File) {
        // A one-time grant can be revoked between the activity and this service.
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            throw SecurityException("麦克风权限已失效，请重新授权")
        val size =
            maxOf(
                4096,
                AudioRecord.getMinBufferSize(
                    16000,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                ),
            )
        val mic =
            AudioRecord(
                MediaRecorder.AudioSource.MIC,
                16000,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                size * 2,
            )
        try {
            mic.startRecording()
            check(mic.recordingState == AudioRecord.RECORDSTATE_RECORDING)
            FileOutputStream(f).use { out ->
                out.write(ByteArray(44))
                val started = SystemClock.elapsedRealtime()
                main.post {
                    if (current == f && capture.value.phase == CapturePhase.STARTING) {
                        capture.value = capture.value.copy(phase = CapturePhase.RECORDING, startedAt = started)
                        activeCourse.value = capture.value.course
                    }
                }
                val buf = ByteArray(size)
                var total = 44L
                while (running && total + size <= 512L * 1024 * 1024) {
                    val until = automaticEndMs
                    val bytes = if (until == Long.MAX_VALUE) size else
                        minOf(size.toLong(), (until - System.currentTimeMillis()).coerceAtLeast(0) * 32).toInt()
                    if (bytes == 0) break
                    if (capture.value.paused) {
                        if (mic.recordingState == AudioRecord.RECORDSTATE_RECORDING) mic.stop()
                        Thread.sleep(60)
                        continue
                    }
                    if (mic.recordingState != AudioRecord.RECORDSTATE_RECORDING) mic.startRecording()
                    val count = mic.read(buf, 0, bytes)
                    val n = appendRecordingBuffer(out, buf, count, capture.value.paused)
                    if (n == 0) continue
                    if ((total shr 20) != ((total + n) shr 20) && !RecordingSpace.canContinue(f.usableSpace)) {
                        // Preserve enough space to close the WAV and commit its metadata.
                        throw IOException("空间不足")
                    }
                    total += n
                    val elapsed = recordedOffsetMs(total)
                    if (elapsed / 250 != capture.value.elapsedMs / 250) capture.update { it.copy(elapsedMs = elapsed) }
                }
            }
        } finally {
            mic.release()
        }
    }

    override fun onDestroy() {
        requestStop()
        super.onDestroy()
    }
}
