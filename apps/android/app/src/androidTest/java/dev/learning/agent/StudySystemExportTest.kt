package dev.learning.agent

import android.app.Activity
import android.app.Application
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.view.accessibility.AccessibilityNodeInfo
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.activity.compose.setContent
import androidx.activity.result.ActivityResultRegistry
import androidx.activity.result.ActivityResultRegistryOwner
import androidx.activity.result.contract.ActivityResultContract
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.core.app.ActivityOptionsCompat
import androidx.test.platform.app.InstrumentationRegistry
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import kotlin.concurrent.thread
import kotlinx.coroutines.runBlocking
import okio.buffer
import okio.source
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume
import org.junit.Rule
import org.junit.Test

/** API 35 AOSP emulator only. Real Android file picker and provider, device-local test HTTP server. */
class StudySystemExportTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val inst get() = InstrumentationRegistry.getInstrumentation()
    private val name = "alanqa-" + UUID.randomUUID()
    private val course = UUID.randomUUID().toString()
    private val lessons = (1..2).map {
        JSONObject().put("id", UUID.randomUUID().toString()).put("course_id", course)
            .put("course", "导出验证").put("term", "春季").put("cancelled", false)
            .put("starts", it * 86400L).put("ends", it * 86400L + 3600L)
    }
    private val uploaded = ConcurrentHashMap<String, ByteArray>()
    private val metadata = ConcurrentHashMap<String, JSONObject>()

    private fun sha(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data)
        .joinToString("") { "%02x".format(it) }

    // Accept the same metadata and binary chunk requests made by ClassSync. Only uploaded bytes go into the ZIP.
    private fun serve(server: ServerSocket) = thread(isDaemon = true, name = "QA recording exports") {
        while (!server.isClosed) {
            val peer = try { server.accept() } catch (_: IOException) { break }
            peer.use { socket ->
                socket.soTimeout = 10000
                val input = socket.getInputStream().source().buffer()
                val path = input.readUtf8LineStrict().substringBefore(" HTTP/").replace("/api/classroom/", "")
                var length = 0L
                while (true) {
                    val header = input.readUtf8LineStrict()
                    if (header.isBlank()) break
                    if (header.startsWith("Content-Length:", true)) length = header.substringAfter(':').trim().toLong()
                }
                val body = input.readByteArray(length)
                val id = path.substringAfter("recordings/").substringBefore("/")
                var type = "application/json"
                val result = when {
                    path == "GET lessons" -> JSONArray(lessons).toString().toByteArray()
                    path == "PUT recordings/$id" -> {
                        val item = JSONObject(String(body, Charsets.UTF_8)).put("id", id)
                        check(lessons.any { it.getString("id") == item.getString("lesson_id") })
                        metadata[id] = item
                        """{"received":0}""".toByteArray()
                    }
                    path == "PUT recordings/$id/chunk?offset=0" -> {
                        val item = metadata.getValue(id)
                        check(item.getLong("size") == body.size.toLong() && item.getString("sha256") == sha(body))
                        uploaded[id] = body
                        item.put("received", body.size).put("status", "failed").put("audio_available", true)
                        item.toString().toByteArray()
                    }
                    path == "GET recordings" -> JSONArray(metadata.values.toList()).toString().toByteArray()
                    path == "GET courses/$course/audio.zip" -> {
                        type = "application/zip"
                        ByteArrayOutputStream().apply {
                            ZipOutputStream(this).use { zip ->
                                for ((key, wav) in uploaded) {
                                    zip.putNextEntry(ZipEntry("$key.wav"))
                                    zip.write(wav)
                                    zip.closeEntry()
                                }
                            }
                        }.toByteArray()
                    }
                    else -> error("Unexpected request to synthetic audio service")
                }
                socket.getOutputStream().apply {
                    write(("HTTP/1.1 200 OK\r\nContent-Type: $type\r\nContent-Length: ${result.size}\r\n" +
                        "Connection: close\r\n\r\n").toByteArray())
                    write(result)
                    flush()
                }
            }
        }
    }

    // Forward the app contract's original Intent to the real launcher, then pass the unmodified system result back.
    // Remembering the returned URI lets the test read and remove only the two documents it creates.
    private inner class Picker(private val activity: MainActivity) : ActivityResultRegistry(), ActivityResultRegistryOwner {
        override val activityResultRegistry: ActivityResultRegistry get() = this
        val results = ConcurrentHashMap<String, Uri>()
        private var pendingCode = 0
        private var extension = ""
        val launcher = activity.activityResultRegistry.register(name, ActivityResultContracts.StartActivityForResult()) {
            check(it.resultCode == Activity.RESULT_OK) { "DocumentsUI did not create a document" }
            results[extension] = requireNotNull(it.data?.data)
            check(dispatchResult(pendingCode, it.resultCode, it.data))
        }
        override fun <I, O> onLaunch(requestCode: Int, contract: ActivityResultContract<I, O>, input: I, options: ActivityOptionsCompat?) {
            val intent = contract.createIntent(activity, input)
            check(intent.action == Intent.ACTION_CREATE_DOCUMENT)
            extension = when (intent.type) {
                "audio/wav" -> "wav"
                "application/zip" -> "zip"
                else -> error("Unexpected export type")
            }
            check(intent.getStringExtra(Intent.EXTRA_TITLE)?.endsWith(".$extension") == true)
            pendingCode = requestCode
            launcher.launch(intent, options)
        }
    }

    private fun find(node: AccessibilityNodeInfo?, match: (AccessibilityNodeInfo) -> Boolean): AccessibilityNodeInfo? {
        if (node == null) return null
        if (match(node)) return node
        for (i in 0 until node.childCount) find(node.getChild(i), match)?.let { return it }
        return null
    }

    private fun pickerNode(label: String, match: (AccessibilityNodeInfo) -> Boolean): AccessibilityNodeInfo {
        val until = SystemClock.elapsedRealtime() + 15000
        while (SystemClock.elapsedRealtime() < until) {
            val root = inst.uiAutomation.rootInActiveWindow
            if (root?.packageName?.toString() in setOf("com.android.documentsui", "com.google.android.documentsui")) {
                find(root, match)?.let { return it }
            }
            SystemClock.sleep(120)
        }
        error("DocumentsUI did not display $label")
    }

    private fun save(ext: String) {
        val title = "$name.$ext"
        val editor = pickerNode("filename") { it.isEditable && it.isEnabled && it.isVisibleToUser }
        check(editor.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, title)
        }))
        pickerNode("unique filename") { it.isEditable && it.text?.toString() == title }
        val save = pickerNode("Save") {
            it.isVisibleToUser && it.isEnabled && it.isClickable &&
                (it.text?.toString()?.trim()?.lowercase() in setOf("save", "保存") ||
                    it.viewIdResourceName?.endsWith(":id/button1") == true)
        }
        check(save.performAction(AccessibilityNodeInfo.ACTION_CLICK))
    }

    @Suppress("UNCHECKED_CAST")
    private fun <T> fixture(client: Client, key: String, value: T) {
        val state = Client::class.java.getDeclaredField(key + "\$delegate").apply { isAccessible = true }
        (state.get(client) as MutableState<T>).value = value
    }

    @Test fun realPickerRoundTripForUploadedRecordingsAndOfflineOriginal() {
        val real = screen.activity.application
        Assume.assumeTrue(real.packageName.endsWith(".alanqa13") && Build.VERSION.SDK_INT == 35 &&
            (Build.FINGERPRINT.contains("generic") || Build.PRODUCT.contains("sdk") ||
                Build.HARDWARE in setOf("ranchu", "goldfish")))
        val root = File(real.cacheDir, name).apply { check(mkdir()) }
        val app = object : Application() {
            init { attachBaseContext(real) }
            override fun getSharedPreferences(key: String?, mode: Int) = real.getSharedPreferences(name, MODE_PRIVATE)
            override fun getFilesDir() = root
            override fun getCacheDir() = root
        }
        val resolver = real.contentResolver
        val picker = screen.runOnIdle { Picker(screen.activity) }
        val player = RecordingPlayback()
        val server = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
        fun ownedDocument(ext: String): Uri {
            val uri = picker.results.getValue(ext)
            check(uri.scheme == "content" && DocumentsContract.isDocumentUri(real, uri))
            val display = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                check(it.moveToFirst())
                it.getString(0)
            }
            check(display != null && display.startsWith(name) && display.endsWith(".$ext"))
            return uri
        }
        fun read(ext: String): ByteArray {
            val uri = ownedDocument(ext)
            return requireNotNull(resolver.openInputStream(uri)).use { it.readBytes() }.also {
                android.util.Log.i("StudyExportQA", "$ext via ${uri.authority}: ${it.size} bytes SHA-256 ${sha(it)}")
            }
        }
        try {
            serve(server)
            val client = Client(app)
            screen.waitUntil(15000) { !client.restoring }
            client.origin = "http://127.0.0.1:${server.localPort}"
            client.account = name
            val classes = Classes(app)
            classes.prefs.edit().putString("identity", "${client.origin}|$name").putString("origin", client.origin).apply()
            fixture(client, "signedIn", true)
            val dir = classes.directory(client.workbookOwner)
            val store = RecordingStore(dir)
            val originals = lessons.mapIndexed { i, lesson ->
                val id = UUID.randomUUID().toString()
                store.save(LocalRecording(id, lesson.getString("id"), "导出验证", RecordingUploadState.SAVED,
                    createdAt = lesson.getLong("starts") * 1000))
                // Two distinguishable, nearly silent three-second PCM samples, sealed by the real recorder code.
                File(dir, "draft_$id.part").writeBytes(ByteArray(96044) { k ->
                    if (k % 4 == 0) (i + 1).toByte() else 0
                })
                Recorder.recover(dir)
                id to requireNotNull(store.original(id)).readBytes()
            }.toMap()
            ClassSync(classes).sync()
            val rows = store.items()
            check(rows.size == 2 && rows.all { it.state == RecordingUploadState.UPLOADED && it.uploadedAt != null })
            check(uploaded.keys == originals.keys && originals.all { (id, bytes) -> uploaded.getValue(id).contentEquals(bytes) })
            val remote = runBlocking { client.apiCall("classroom/recordings") as JSONArray }.objects()
                .single { it.getString("id") == rows.first().id }
            fixture(client, "timetable", client.cachedLessons())
            val schedule = mutableStateOf(true)
            screen.runOnUiThread {
                screen.activity.setContent {
                    CompositionLocalProvider(LocalActivityResultRegistryOwner provides picker) {
                        MaterialTheme { Column(Modifier.systemBarsPadding()) {
                            if (schedule.value) WeekSchedule(client, rows, {}, {}) {}
                            else RecordingActions(client, rows.first(), player, remote, true) {}
                        } }
                    }
                }
            }
            screen.onNodeWithContentDescription("课表选项").performClick()
            screen.onNodeWithText("管理课程").performClick()
            screen.onNodeWithText("批量导出原声 · 导出验证 · 春季").performScrollTo().performClick()
            save("zip")
            screen.waitUntil(15000) { picker.results.containsKey("zip") }
            screen.waitUntil(15000) {
                screen.onAllNodesWithText("已导出全部云端原声。").fetchSemanticsNodes().isNotEmpty()
            }
            val remaining = originals.toMutableMap()
            ZipInputStream(read("zip").inputStream()).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    check(entry.name.endsWith(".wav"))
                    val expected = requireNotNull(remaining.remove(entry.name.removeSuffix(".wav")))
                    check(zip.readBytes().contentEquals(expected))
                    zip.closeEntry()
                }
            }
            check(remaining.isEmpty())
            server.close()
            screen.runOnIdle { schedule.value = false }
            screen.onNodeWithText("语音转写失败", substring = true).assertExists()
            screen.onNodeWithText("回听原声").performScrollTo().performClick()
            screen.waitUntil(10000) { player.playing || player.notice.isNotEmpty() }
            screen.runOnIdle { check(player.playing && player.duration in 2950L..3050L); player.pause() }
            screen.onNodeWithText("导出 WAV").performScrollTo().performClick()
            save("wav")
            screen.waitUntil(15000) { picker.results.containsKey("wav") }
            screen.waitUntil(15000) { player.notice.isNotEmpty() }
            check(player.notice.startsWith("已导出 WAV")) { player.notice }
            val file = read("wav")
            val id = rows.first().id
            check(file.contentEquals(originals.getValue(id)) && file.contentEquals(uploaded.getValue(id)))
            check(sha(file) == remote.getString("sha256") && file.size.toLong() == remote.getLong("size"))
            check(originals.all { (key, bytes) -> requireNotNull(store.original(key)).readBytes().contentEquals(bytes) })
        } finally {
            server.close()
            screen.runOnUiThread { player.close(); picker.launcher.unregister() }
            try {
                for (ext in picker.results.keys) check(DocumentsContract.deleteDocument(resolver, ownedDocument(ext)))
            } finally {
                real.deleteSharedPreferences(name)
                root.deleteRecursively()
            }
        }
    }
}
