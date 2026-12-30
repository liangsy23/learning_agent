package dev.learning.agent

import android.app.Application
import android.net.Uri
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.util.UUID
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.concurrent.thread
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.*

/** No test account or device files are needed. Each Client has private preferences and scratch data. */
class StudyPrivacyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    private fun id() = UUID.randomUUID().toString()
    private val namespace = "study-privacy-" + id()
    private lateinit var app: Application
    private lateinit var root: File
    private lateinit var client: Client
    private lateinit var server: ServerSocket
    private val requests = ConcurrentLinkedQueue<String>()
    private val owner get() = client.workbookOwner
    private data class Answer(val status: Int, val type: String, val bytes: ByteArray)
    private fun json(value: String, status: Int = 200) = Answer(status, "application/json", value.toByteArray())
    @Volatile private var answer: (String) -> Answer = { json("{}", 404) }

    @Suppress("UNCHECKED_CAST")
    private fun <T> setState(key: String, value: T) {
        val field = Client::class.java.getDeclaredField(key + "\$delegate").apply { isAccessible = true }
        (field.get(client) as MutableState<T>).value = value
    }

    @Before fun start() {
        val real = screen.activity.application
        Assume.assumeTrue(real.packageName.endsWith(".alanqa13"))
        root = File(real.cacheDir, namespace).apply { check(mkdir()) }
        app = object : Application() {
            init { attachBaseContext(real) }
            override fun getSharedPreferences(name: String?, mode: Int) = real.getSharedPreferences(namespace, MODE_PRIVATE)
            override fun getFilesDir() = root
            override fun getCacheDir() = root
        }
        server = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true, name = "QA study fixture") {
            while (!server.isClosed) {
                val peer = try { server.accept() } catch (_: IOException) { break }
                peer.use { socket ->
                    try {
                        socket.soTimeout = 5000
                        val input = socket.getInputStream().bufferedReader()
                        val request = input.readLine()?.substringBefore(" HTTP/") ?: return@use
                        var length = 0
                        while (true) {
                            val line = input.readLine()?.takeIf { it.isNotEmpty() } ?: break
                            if (line.startsWith("Content-Length:", true)) length = line.substringAfter(':').trim().toInt()
                        }
                        repeat(length) { input.read() }
                        requests.add(request)
                        val response = answer(request)
                        val headers = "HTTP/1.1 ${response.status} QA\r\nConnection: close\r\n" +
                            "Content-Type: ${response.type}\r\nContent-Length: ${response.bytes.size}\r\n" +
                            "X-Workspace-Revision: ${"a".repeat(64)}\r\n\r\n"
                        socket.getOutputStream().apply { write(headers.toByteArray()); write(response.bytes); flush() }
                    } catch (_: IOException) { /* A reader may close the request on navigation. */ }
                }
            }
        }
        client = Client(app)
        screen.waitUntil(10000) { !client.restoring }
        client.origin = "http://127.0.0.1:${server.localPort}"
        account("first")
        setState("signedIn", true)
    }

    private fun account(value: String) {
        client.account = value
        Classes(app).prefs.edit().putString("identity", "${client.origin}|$value").apply()
    }

    @After fun clean() {
        if (::server.isInitialized) server.close()
        if (::root.isInitialized) {
            screen.activity.application.deleteSharedPreferences(namespace)
            root.deleteRecursively()
        }
    }

    @Test fun withdrawnPdfCannotReappearOfflineAndLocalNoteCanStillOpen() {
        val asset = id()
        val path = "GET /api/workspace/materials/$asset"
        val pdf = Answer(200, "application/pdf", "%PDF-1.4\nfixture".toByteArray())
        val deny = json("""{"detail":"已撤销课件访问权限"}""", 403)
        answer = { if (it == "$path/pdf") pdf else json("[]") }
        val file = runBlocking { client.ensurePdfFile(asset) }
        val stamp = File(file.parentFile, file.name + ".revision")
        check(file.readBytes().contentEquals(pdf.bytes) && stamp.exists())
        account("second")
        answer = { deny }
        val other = runCatching { runBlocking { client.ensurePdfFile(asset) } }.exceptionOrNull()
        check(other is ApiRequestRejected && other.status == 403 && file.isFile)
        account("first")
        for (code in listOf(403, 404, 410)) {
            answer = { json("{}", code) }
            val failure = runCatching { runBlocking { client.ensurePdfFile(asset, refresh = true) } }.exceptionOrNull()
            check(failure is ApiRequestRejected && failure.status == code && !file.exists() && !stamp.exists())
            answer = { pdf }
            runBlocking { client.ensurePdfFile(asset) }
        }
        val target = JSONObject().put("asset_id", asset).put("page", 3).put("name", "讲义.pdf")
        val drafts = WorkspaceDrafts()
        val key = "reading:$asset"
        drafts.notes[key] = WorkspaceDrafts.NoteDraft(WorkspaceDrafts.Note(), "自己的笔记", "自己的未提交文字", target)
        var returned = false
        answer = { if (it == "$path/highlights") json("[]") else deny }
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()) {
                CalmReader(client, target, drafts, { returned = true }, "课程", ask = {}, open = {}, studyAsk = { _, _ -> })
            } } }
        }
        screen.waitUntil(10000) { screen.onAllNodesWithText("已撤销课件访问权限").fetchSemanticsNodes().isNotEmpty() }
        check(requests.contains("$path/revision") && !file.exists() && !stamp.exists())
        server.close()
        val offline = runCatching { runBlocking { client.ensurePdfFile(asset) } }.exceptionOrNull()
        check(offline is IOException)
        screen.onNodeWithText("继续写笔记").performScrollTo().performClick()
        screen.onNodeWithText("自己的未提交文字").assertExists()
        screen.onNodeWithText("收起草稿").performClick()
        screen.onNodeWithText("返回课程").performClick()
        screen.runOnIdle { check(returned && drafts.notes[key]?.content == "自己的未提交文字") }
    }

    private val spring = id()
    private val fall = id()
    private fun lesson(course: String, term: String) = JSONObject().put("course_id", course).put("id", id())
        .put("course", "信号").put("term", term).put("starts", 10000L).put("ends", 15000L)

    @Test fun courseFiltersAndDeleteConfirmationIdentifyTheTerm() {
        setState("timetable", listOf(lesson(spring, "春季"), lesson(fall, "秋季")))
        setState("files", listOf(Asset(id(), "春季讲义.pdf", 100, spring, "信号", "春季"),
            Asset(id(), "秋季讲义.pdf", 101, fall, "信号", "秋季")))
        val schedule = mutableStateOf(false)
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()) {
                if (schedule.value) WeekSchedule(client, emptyList(), {}, {}) {}
                else CourseFiles(client, FileAssignment(spring), {}, {})
            } } }
        }
        screen.onNodeWithText("春季讲义.pdf").assertExists()
        screen.onNodeWithText("秋季讲义.pdf").assertDoesNotExist()
        screen.onNodeWithText("信号 · 春季").performClick()
        screen.onNodeWithText("信号 · 秋季").performClick()
        screen.onNodeWithText("秋季讲义.pdf").assertExists()
        screen.onNodeWithText("春季讲义.pdf").assertDoesNotExist()
        screen.runOnIdle { schedule.value = true }
        screen.onNodeWithContentDescription("课表选项").performClick()
        screen.onNodeWithText("管理课程").performClick()
        screen.onNodeWithText("批量导出原声 · 信号 · 春季").assertExists()
        screen.onNodeWithText("删除 · 信号 · 秋季").performScrollTo().performClick()
        screen.onNodeWithText("删除《信号 · 秋季》？").assertExists()
        screen.onNodeWithText("取消").performClick()
        screen.runOnIdle { check(requests.none { it.startsWith("DELETE") }) }
    }

    @Test fun archiveAndConfirmedPurgeRetainOriginalAndCourseDeletionRejectsPendingAudio() {
        val first = lesson(spring, "春季")
        val second = lesson(fall, "秋季")
        setState("timetable", listOf(first, second))
        val dir = Classes(app).directory(owner)
        val store = RecordingStore(dir)
        fun record(lesson: JSONObject, state: RecordingUploadState): LocalRecording {
            val id = id()
            store.save(LocalRecording(id, lesson.getString("id"), "信号", state,
                size = 32044L, createdAt = 1000L, marksMs = listOf(200L)))
            File(dir, "draft_$id.part").writeBytes(ByteArray(32044) { it.toByte() })
            Recorder.recover(dir)
            return store.items().single { it.id == id }
        }
        val row = record(first, RecordingUploadState.UPLOADED)
        val pending = record(second, RecordingUploadState.SAVED)
        val bytes = requireNotNull(row.localAudio).readBytes()
        val zip = ByteArrayOutputStream().apply {
            ZipOutputStream(this).use {
                it.putNextEntry(ZipEntry("${row.id}.wav"))
                it.write(bytes)
                it.closeEntry()
            }
        }.toByteArray()
        val recordings = "/api/classroom/recordings/${row.id}"
        val courses = "/api/classroom/courses"
        val archive = "POST $recordings/archive"
        val purge = "DELETE $recordings?confirm=${row.id}"
        val deletion = "DELETE $courses/$fall"
        answer = { when (it) {
            "GET $courses/$spring/audio.zip" -> Answer(200, "application/zip", zip)
            archive -> json("""{"archived":"${row.id}"}""")
            purge -> json("""{"deleted":"${row.id}"}""")
            deletion -> json("""{"deleted":"$fall"}""")
            else -> json("{}", 404)
        } }
        val dest = File(root, "course.zip")
        runBlocking {
            check(runCatching { client.exportCourseAudio(spring, Uri.fromFile(dest), "wrong-owner") }.isFailure)
            check(!dest.exists() && requests.isEmpty())
            client.exportCourseAudio(spring, Uri.fromFile(dest), owner)
            check(dest.readBytes().contentEquals(zip))
            val error = runCatching { client.deleteCoursePreservingAudio(fall, owner) }.exceptionOrNull()
            check(error is IllegalStateException && !requests.contains(deletion))
        }
        val cloud = mutableStateOf<JSONObject?>(JSONObject().put("size", row.size).put("received", row.size)
            .put("sha256", "a".repeat(64)).put("audio_available", true).put("status", "ready"))
        val player = RecordingPlayback()
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()) {
                RecordingActions(client, row, player, cloud.value, true) {
                    cloud.value = if (cloud.value?.optBoolean("archived") == true) null
                        else JSONObject(cloud.value.toString()).put("archived", true)
                }
            } } }
        }
        screen.onNodeWithText("永久删除云端原声").assertDoesNotExist()
        screen.onNodeWithText("归档原声").performScrollTo().performClick()
        screen.onNodeWithText("确认").performClick()
        screen.waitUntil(10000) { cloud.value?.optBoolean("archived") == true }
        check(requests.contains(archive) && !requests.contains(purge))
        check(RecordingStore(dir).items().single { it.id == row.id }.lessonId == null)
        screen.onNodeWithText("永久删除云端原声").performScrollTo().performClick()
        screen.onNodeWithText("永久删除").performClick()
        screen.waitUntil(10000) { cloud.value == null }
        screen.onNodeWithText("回听原声").assertExists()
        screen.onNodeWithText("释放本机副本").assertDoesNotExist()
        check(requests.count { it == purge } == 1)
        check(requireNotNull(RecordingStore(dir).original(row.id)).readBytes().contentEquals(bytes))
        check(RecordingStore(dir).items().single { it.id == row.id }.marksMs == listOf(200L))
        store.save(pending.copy(state = RecordingUploadState.UPLOADED))
        runBlocking { client.deleteCoursePreservingAudio(fall, owner) }
        check(requests.count { it == deletion } == 1)
        val detached = RecordingStore(dir).items().single { it.id == pending.id }
        check(detached.lessonId == null && requireNotNull(detached.localAudio).readBytes().contentEquals(bytes))
    }
}
