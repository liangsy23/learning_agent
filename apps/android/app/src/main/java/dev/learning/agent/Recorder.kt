package dev.learning.agent

import android.Manifest
import android.app.*
import android.content.*
import android.content.pm.PackageManager
import android.media.*
import android.os.Bundle
import android.widget.*
import java.io.*
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID

class ConfirmLesson : Activity() {
    private fun lesson() = Classes(this).lesson(intent.data?.schemeSpecificPart)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val row =
            lesson()
                ?: run {
                    finish()
                    return
                }
        val title = row.getString("course")
        val time =
            java.text.DateFormat.getDateTimeInstance()
                .format(java.util.Date(row.getLong("starts") * 1000))
        AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage("$time\n现在开始本次课堂录音？")
            .setNegativeButton("跳过") { _, _ -> finish() }
            .setPositiveButton("开始录音") { _, _ ->
                if (
                    checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
                        PackageManager.PERMISSION_GRANTED
                )
                    start()
                else requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 42)
            }
            .setOnCancelListener { finish() }
            .show()
    }

    override fun onRequestPermissionsResult(
        code: Int,
        permissions: Array<String>,
        grants: IntArray,
    ) {
        super.onRequestPermissionsResult(code, permissions, grants)
        if (code == 42 && grants.firstOrNull() == PackageManager.PERMISSION_GRANTED) start()
        else finish()
    }

    private fun start() {
        lesson()?.let {
            startForegroundService(Intent(this, Recorder::class.java).setData(intent.data))
        }
        finish()
    }
}

class Recorder : Service() {
    companion object {
        val activeCourse = androidx.compose.runtime.mutableStateOf<String?>(null)
        @Volatile private var current: File? = null

        @Synchronized
        private fun open(dir: File, lesson: String): File {
            return File(dir, "${lesson}_${UUID.randomUUID()}.part").also { current = it }
        }

        private fun finishFile(f: File) {
            val length = ((f.length() - 44) / 2) * 2
            if (length <= 0) {
                f.delete()
                return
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
        }

        @Synchronized
        fun recover(dir: File) {
            dir.listFiles { f -> f.extension == "part" && f != current }?.forEach(::finishFile)
        }
    }

    @Volatile private var running = false

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop") {
            running = false
            return START_NOT_STICKY
        }
        if (running || current != null) return START_NOT_STICKY
        val c = Classes(this)
        val row =
            c.lesson(intent?.data?.schemeSpecificPart)
                ?: run {
                    stopSelf()
                    return START_NOT_STICKY
                }
        val stop =
            PendingIntent.getService(
                this,
                1,
                Intent(this, Recorder::class.java).setAction("stop"),
                PendingIntent.FLAG_IMMUTABLE,
            )
        startForeground(
            4110,
            Notification.Builder(this, "record")
                .setContentTitle("正在录制 · " + row.getString("course"))
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setOngoing(true)
                .setUsesChronometer(true)
                .addAction(Notification.Action.Builder(null, "停止并保存", stop).build())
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
        val f = open(c.directory(c.identity), row.getString("id"))
        activeCourse.value = row.getString("course")
        running = true
        Thread {
                val result = runCatching { capture(f) }
                runCatching { if (f.exists()) finishFile(f) }
                current = null
                if (result.isFailure)
                    c.prefs.edit().putString("syncMsg", "录音中断，请检查麦克风或存储空间").apply()
                c.jobs()
                stopSelf()
            }
            .start()
        return START_NOT_STICKY
    }

    private fun capture(f: File) {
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
                val buf = ByteArray(size)
                var total = 44L
                while (running && total + size <= 512L * 1024 * 1024) {
                    val n = mic.read(buf, 0, size)
                    check(n > 0)
                    out.write(buf, 0, n)
                    total += n
                }
            }
        } finally {
            mic.release()
        }
    }

    override fun onDestroy() {
        running = false
        activeCourse.value = null
        super.onDestroy()
    }
}
