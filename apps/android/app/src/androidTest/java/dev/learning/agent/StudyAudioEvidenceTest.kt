package dev.learning.agent

import android.app.Application
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.app.job.JobWorkItem
import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.util.Log
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.collectAsState
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlinx.coroutines.flow.MutableStateFlow
import okio.buffer
import okio.source
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume
import org.junit.Rule
import org.junit.Test

/** Synthetic PCM and simulated service state only. No AudioRecord or device-wide jobs. */
class StudyAudioEvidenceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private fun id() = UUID.randomUUID().toString()
    private val namespace = "qa-audio-" + id()
    private val recording = id()
    private val course = id()
    private val lesson = id()
    private val other = id()
    private val lessons = JSONArray().apply {
        for ((index, key) in listOf(lesson, other, id()).withIndex()) {
            put(JSONObject().put("id", key).put("course_id", if (index == 0) course else id())
                .put("course", listOf("合成信号课", "另一门课", "已取消课程")[index]).put("cancelled", index == 2)
                .put("starts", 86400L * (index + 1)).put("ends", 86400L * (index + 1) + 3600L))
        }
    }

    // Classes.associateRecording should enqueue a retry. Retain it here and drive only this fixture's ClassSync.
    private class Jobs : JobScheduler() {
        val pending = ConcurrentHashMap<Int, JobInfo>()
        override fun schedule(job: JobInfo): Int { pending[job.id] = job; return RESULT_SUCCESS }
        override fun enqueue(job: JobInfo, work: JobWorkItem): Int = error("Unexpected enqueue")
        override fun cancel(jobId: Int) { pending.remove(jobId) }
        override fun cancelAll() = pending.clear()
        override fun getAllPendingJobs() = pending.values.toMutableList()
        override fun getPendingJob(jobId: Int): JobInfo? = pending[jobId]
    }

    private val uploads = AtomicInteger()
    private val archives = AtomicInteger()
    @Volatile private var uploaded: ByteArray? = null

    private fun serve(server: ServerSocket) = thread(isDaemon = true, name = "QA archive") {
        var item = JSONObject()
        val target = "recordings/$recording"
        while (!server.isClosed) {
            val socket = try { server.accept() } catch (_: IOException) { break }
            socket.use { peer ->
                peer.soTimeout = 10000
                val input = peer.getInputStream().source().buffer()
                val path = input.readUtf8LineStrict().substringBefore(" HTTP/").replace("/api/classroom/", "")
                var length = 0L
                while (true) {
                    val header = input.readUtf8LineStrict()
                    if (header.isBlank()) break
                    if (header.startsWith("Content-Length:", true)) length = header.substringAfter(':').trim().toLong()
                }
                val payload = input.readByteArray(length)
                val response = when (path) {
                    "GET lessons" -> lessons
                    "GET recordings" -> if (uploaded == null) JSONArray() else JSONArray().put(item)
                    "PUT $target" -> {
                        uploads.incrementAndGet()
                        item = JSONObject(String(payload, Charsets.UTF_8)).put("id", recording)
                        check(item.getString("lesson_id") == lesson)
                        check(item.getJSONArray("marks_ms").getLong(0) == 10000L)
                        JSONObject().put("received", 0)
                    }
                    "PUT $target/chunk?offset=0" -> {
                        val digest = MessageDigest.getInstance("SHA-256").digest(payload).joinToString("") { "%02x".format(it) }
                        check(item.getString("sha256") == digest && item.getInt("size") == payload.size)
                        uploaded = payload
                        item.put("received", payload.size).put("status", "ready").put("audio_available", true)
                    }
                    "POST $target/archive" -> {
                        check(uploaded != null)
                        archives.incrementAndGet()
                        item.put("archived", true).put("lesson_id", JSONObject.NULL).put("archived_course", "合成信号课")
                        JSONObject().put("archived", recording)
                    }
                    else -> error("Unexpected request to isolated recording service")
                }.toString().toByteArray()
                peer.getOutputStream().apply {
                    write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${response.size}\r\n" +
                        "Connection: close\r\n\r\n").toByteArray())
                    write(response)
                    flush()
                }
            }
        }
    }

    private fun shown(text: String, part: Boolean = false) {
        screen.waitUntil(12000) { screen.onAllNodesWithText(text, substring = part).fetchSemanticsNodes().isNotEmpty() }
    }

    private fun playFrom(label: String, expected: String) {
        screen.onNodeWithText(label).performScrollTo().performClick()
        shown(expected)
        screen.onNodeWithText("暂停").performScrollTo().performClick()
        screen.onNodeWithText("播放").assertExists()
    }

    private fun feed(store: RecordingStore, dir: File, flow: MutableStateFlow<CaptureState>): ByteArray {
        val file = File(dir, "draft_$recording.part")
        // 100 ms packets for 16 kHz mono PCM16. The rejected packet has a distinct sentinel pattern.
        fun block(value: Int) = ByteArray(3200) { i -> if (i % 4 == 0) value.toByte() else 0 }
        val first = block(1)
        val second = block(2)
        val sentinel = block(99)
        file.outputStream().use { out ->
            out.write(ByteArray(44))
            fun pump(count: Int, bytes: ByteArray, paused: Boolean) {
                val start = SystemClock.elapsedRealtime()
                val before = file.length()
                repeat(count) { index ->
                    val delay = start + (index + 1) * 100L - SystemClock.elapsedRealtime()
                    if (delay > 0) SystemClock.sleep(delay)
                    val state = flow.value
                    check(state.paused == paused && state.phase == CapturePhase.RECORDING)
                    val n = appendRecordingBuffer(out, bytes, bytes.size, state.paused)
                    check(n == if (paused) 0 else bytes.size)
                    val offset = recordedOffsetMs(file.length())
                    if (paused) check(file.length() == before && offset == 10000L && state.elapsedMs == offset)
                    else flow.value = state.copy(elapsedMs = offset)
                }
                val elapsed = SystemClock.elapsedRealtime() - start
                check(elapsed >= count * 100L)
                Log.i("StudyAudioQA", "paused=$paused elapsedMs=$elapsed packets=$count bytes=$before->${file.length()}")
            }
            pump(100, first, false)
            check(file.length() == 320044L)
            screen.onNodeWithText("暂停").performClick()
            screen.onNodeWithText("继续").assertExists()
            pump(50, sentinel, true)
            check(store.addMark(recording, recordedOffsetMs(file.length())) == 1)
            screen.onNodeWithText("继续").performClick()
            screen.onNodeWithText("暂停").assertExists()
            pump(100, second, false)
            check(file.length() == 640044L && flow.value.elapsedMs == 20000L)
        }
        flow.value = flow.value.copy(phase = CapturePhase.STOPPING)
        screen.onNodeWithText("保存中").assertExists()
        Recorder.recover(dir)
        val wav = requireNotNull(store.original(recording)).readBytes()
        val header = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        check(wav.size == 640044 && header.getInt(4) == 640036 && header.getInt(40) == 640000)
        check(header.getInt(24) == 16000 && header.getShort(22).toInt() == 1 && header.getShort(34).toInt() == 16)
        repeat(200) { i ->
            val start = 44 + i * 3200
            check(wav.copyOfRange(start, start + 3200).contentEquals(if (i < 100) first else second))
        }
        return wav
    }

    @Suppress("UNCHECKED_CAST")
    @Test fun timedPauseOfflineAssignmentUploadArchiveAndReplay() {
        val real = screen.activity.application
        Assume.assumeTrue(real.packageName.endsWith(".alanqa13") && Build.VERSION.SDK_INT == 35 &&
            (Build.PRODUCT.contains("sdk") || Build.HARDWARE in setOf("goldfish", "ranchu")))
        val flow = Recorder::class.java.getDeclaredField("capture").apply { isAccessible = true }
            .get(null) as MutableStateFlow<CaptureState>
        val prior = flow.value
        check(prior.phase == CapturePhase.IDLE && prior.recordingId == null)
        val root = File(real.cacheDir, namespace).apply { check(mkdir()) }
        val jobs = Jobs()
        val app = object : Application() {
            init { attachBaseContext(real) }
            override fun getSystemService(name: String): Any? =
                if (name == Context.JOB_SCHEDULER_SERVICE) jobs else super.getSystemService(name)
            override fun getSharedPreferences(name: String?, mode: Int) = real.getSharedPreferences(namespace, MODE_PRIVATE)
            override fun getFilesDir() = root
            override fun getCacheDir() = root
        }
        val server = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
        try {
            check(app.getSystemService(JobScheduler::class.java) === jobs)
            val client = Client(app)
            screen.waitUntil(15000) { !client.restoring }
            val origin = "http://127.0.0.1:${server.localPort}"
            client.origin = "http://127.0.0.1:1"
            client.account = namespace
            val classes = Classes(app)
            classes.prefs.edit().putString("identity", "$origin|$namespace").putString("origin", origin).apply()
            (Client::class.java.getDeclaredField("signedIn\$delegate").apply { isAccessible = true }
                .get(client) as MutableState<Boolean>).value = true
            classes.replace(lessons)
            val dir = classes.directory(client.workbookOwner)
            val store = RecordingStore(dir)
            store.save(LocalRecording(recording, null, null, RecordingUploadState.UNASSIGNED,
                createdAt = System.currentTimeMillis()))
            // The old filter excludes the new recording. It must clear without re-opening the drawer.
            val older = (1..2).map { LocalRecording(id(), id(), "历史课$it", RecordingUploadState.SAVED, createdAt = it.toLong()) }
            flow.value = CaptureState(phase = CapturePhase.RECORDING, recordingId = recording)
            screen.runOnUiThread {
                screen.activity.setContent { MaterialTheme {
                    val capture = Recorder.captureState.collectAsState().value
                    val saved = if (capture.phase == CapturePhase.IDLE) rememberRecordingItems(client) else emptyList()
                    RecordingDetails(client, capture, saved + older) {}
                } }
            }
            shown("云端状态暂不可用", true)
            screen.onNode(hasSetTextAction()).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetText) {
                check(it(androidx.compose.ui.text.AnnotatedString("无匹配的筛选")))
            }
            screen.onNodeWithText("历史课1").assertDoesNotExist()
            val original = feed(store, dir, flow)
            flow.value = CaptureState(notice = "录音已保存在本机，待关联课次")
            shown("回听原声")
            screen.onNodeWithText("无匹配的筛选").assertDoesNotExist()
            screen.onNodeWithText("回听原声").assertIsDisplayed()
            playFrom("回听原声", "00:01 / 00:20")

            serve(server)
            screen.runOnIdle { client.origin = origin }
            screen.onNodeWithText("关联课次").performScrollTo().performClick()
            screen.onNodeWithText("已取消课程 · ", substring = true).assertDoesNotExist()
            screen.onNodeWithText("合成信号课 · ", substring = true).performClick()
            screen.waitUntil(10000) { jobs.pending.containsKey(4102) }
            val associated = store.items().single()
            check(associated.id == recording && associated.lessonId == lesson && associated.course == "合成信号课")
            check(associated.marksMs == listOf(10000L) && associated.state == RecordingUploadState.SAVED)
            check(!store.associate(recording, other, "另一门课"))
            ClassSync(classes).sync()
            check(requireNotNull(uploaded).contentEquals(original))
            shown("归档原声")
            screen.onNodeWithText("归档原声").performScrollTo().performClick()
            screen.onNodeWithText("解除课程关联？").assertExists()
            screen.onNodeWithText("确认").performClick()
            shown("永久删除云端原声")
            check(archives.get() == 1)
            val archived = RecordingStore(dir).items().single()
            check(archived.lessonId == null && archived.id == recording && archived.marksMs == listOf(10000L))
            check(archived.state == RecordingUploadState.UPLOADED && archived.course == "合成信号课")
            check(!store.associate(recording, other, "另一门课")) { "Stale assignment rebound archived audio" }
            check(RecordingStore(dir).items().single() == archived)
            ClassSync(classes).sync()
            check(uploads.get() == 1 && archives.get() == 1)
            server.close()

            // Destroy the previous player and lose all remote state. Reopen solely from the persisted local record.
            screen.runOnUiThread { screen.activity.setContent {} }
            screen.waitForIdle()
            screen.runOnUiThread {
                screen.activity.setContent { MaterialTheme {
                    RecordingDetails(client, CaptureState(), rememberRecordingItems(client)) {}
                } }
            }
            shown("云端状态暂不可用", true)
            shown("听 00:10")
            screen.onNodeWithText("关联课次").assertDoesNotExist()
            playFrom("听 00:10", "00:11 / 00:20")
            check(requireNotNull(RecordingStore(dir).original(recording)).readBytes().contentEquals(original))
            Log.i("StudyAudioQA", "20s WAV intact after assignment, one upload and one archive; offline mark playback passed")
        } finally {
            server.close()
            screen.runOnUiThread { screen.activity.setContent {} }
            flow.value = prior
            real.deleteSharedPreferences(namespace)
            root.deleteRecursively()
        }
    }
}
