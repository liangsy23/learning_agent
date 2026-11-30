package dev.learning.agent

import android.content.ContentResolver
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.*
import androidx.lifecycle.viewModelScope
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import okio.source
import org.json.JSONArray
import org.json.JSONObject

data class Asset(val id: String, val name: String, val size: Long)

private class SessionRejected : IOException("登录已失效，请重新登录")
private class SendRejected(message: String) : IOException(message)

class Client(app: android.app.Application) : androidx.lifecycle.AndroidViewModel(app) {
    private val classes = Classes(app)
    var origin by mutableStateOf("http://10.0.2.2:8010")
    var account by mutableStateOf("")
    var signedIn by mutableStateOf(false)
        private set

    var files by mutableStateOf(emptyList<Asset>())
        private set
    var filesLoaded by mutableStateOf(false)
        private set
    var filesBusy by mutableStateOf(false)
        private set
    var filesNotice by mutableStateOf("")
        private set
    var filesError by mutableStateOf(false)
        private set
    private var filesJob: Job? = null

    var busy by mutableStateOf(false)
        private set

    var notice by mutableStateOf("")
        private set
    var selected: Asset? = null
    private var token = ""
    private val http = OkHttpClient.Builder().followRedirects(false).build()

    private val workspaceHttp =
        http.newBuilder().readTimeout(150, java.util.concurrent.TimeUnit.SECONDS).build()

    private fun request(
        path: String,
        body: RequestBody? = null,
        query: Pair<String, String>? = null,
    ): Request {
        val base = origin.trim().toHttpUrl()
        require(
            base.username.isEmpty() &&
                base.password.isEmpty() &&
                base.encodedPath == "/" &&
                base.query == null &&
                base.fragment == null
        ) {
            "请输入服务根地址"
        }
        val url = base.newBuilder().addPathSegments("api/$path")
        query?.let { url.addQueryParameter(it.first, it.second) }
        val builder = Request.Builder().url(url.build()).header("X-Learning-Client", "1")
        if (token.isNotEmpty()) builder.header("Authorization", "Bearer $token")
        if (body != null) builder.post(body)
        return builder.build()
    }

    private fun <T> execute(request: Request, consume: (ResponseBody) -> T): T {
        return http.newCall(request).execute().use { response ->
            if (response.code == 401 && request.header("Authorization") != null) throw SessionRejected()
            val body = response.body ?: throw IOException("响应为空")
            if (!response.isSuccessful) {
                val detail = runCatching { JSONObject(body.string()).optString("detail") }.getOrNull()
                throw IOException(detail?.takeIf { it.isNotBlank() } ?: "请求失败（HTTP ${response.code}）")
            }
            consume(body)
        }
    }

    suspend fun workspace(
        path: String,
        method: String = "GET",
        payload: JSONObject? = null,
        page: Int? = null,
    ): Any? =
        withContext(Dispatchers.IO) {
            val params = page?.let { "page" to it.toString() }
            val body = payload?.toString()?.toRequestBody("application/json".toMediaType())
            val req =
                request("workspace/" + path, query = params)
                    .newBuilder()
                    .method(method, body)
                    .build()
            workspaceHttp.newCall(req).execute().use { response ->
                val data = response.body?.string().orEmpty()
                if (response.code == 401) throw SessionRejected()
                if (!response.isSuccessful)
                    throw IOException(
                        runCatching { JSONObject(data).getString("detail") }
                            .getOrDefault("请求失败（HTTP ${response.code}）")
                    )
                if (data.isBlank()) null else org.json.JSONTokener(data).nextValue()
            }
        }

    suspend fun originalPage(key: String, number: Int): android.graphics.Bitmap =
        withContext(Dispatchers.IO) {
            val file =
                java.io.File.createTempFile(
                    "study-",
                    ".pdf",
                    getApplication<android.app.Application>().cacheDir,
                )
            try {
                val req = request("workspace/materials/" + java.util.UUID.fromString(key) + "/pdf")
                workspaceHttp.newCall(req).execute().use { r ->
                    if (!r.isSuccessful) throw IOException("原页暂不可用（HTTP ${r.code}）")
                    file.outputStream().use { out -> r.body!!.byteStream().copyTo(out) }
                }
                android.os.ParcelFileDescriptor.open(
                        file,
                        android.os.ParcelFileDescriptor.MODE_READ_ONLY,
                    )
                    .use { fd ->
                        android.graphics.pdf.PdfRenderer(fd).use { pdf ->
                            pdf.openPage(number - 1).use { page ->
                                val scale = 1440f / maxOf(page.width, page.height)
                                val bitmap =
                                    android.graphics.Bitmap.createBitmap(
                                        maxOf(1, (page.width * scale).toInt()),
                                        maxOf(1, (page.height * scale).toInt()),
                                        android.graphics.Bitmap.Config.ARGB_8888,
                                    )
                                bitmap.eraseColor(android.graphics.Color.WHITE)
                                page.render(
                                    bitmap,
                                    null,
                                    null,
                                    android.graphics.pdf.PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY,
                                )
                                bitmap
                            }
                        }
                    }
            } finally {
                file.delete()
            }
        }

    private fun listFiles(req: Request): List<Asset> {
        val rows = execute(req) { JSONArray(it.string()) }
        return List(rows.length()) { i ->
            val item = rows.getJSONObject(i)
            Asset(item.getString("id"), item.getString("name"), item.getLong("size"))
        }
    }

    private fun runAction(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        notice = ""
        viewModelScope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SessionRejected) {
                clearSession()
                notice = e.message.orEmpty()
            } catch (e: Exception) {
                notice = e.localizedMessage ?: "连接失败"
            } finally {
                busy = false
            }
        }
    }

    fun login(password: String) = runAction {
        val data = JSONObject()
            .put("name", account)
            .put("password", password)
            .put("remember_session", true)
            .toString()
        val received =
            withContext(Dispatchers.IO) {
                execute(
                    request(
                        "login",
                        data.toRequestBody("application/json".toMediaType()),
                        "mobile" to "true",
                    )
                ) {
                    JSONObject(it.string()).getString("token")
                }
            }
        withContext(Dispatchers.IO) { classes.session(origin, account, received) }
        token = received
        signedIn = true
        loadFiles()
    }

    var messages by mutableStateOf(emptyList<ChatMessage>())
        private set

    var partial by mutableStateOf("")
        private set

    var preference by mutableStateOf("")
        private set

    var chatLoaded by mutableStateOf(false)
        private set
    var chatBusy by mutableStateOf(false)
        private set
    var chatRunning by mutableStateOf(false)
        private set
    var chatNeedsRefresh by mutableStateOf(false)
        private set
    var chatDraft by mutableStateOf("")
    var chatNotice by mutableStateOf("")
        private set
    var preferenceBusy by mutableStateOf(false)
        private set
    var preferenceNotice by mutableStateOf("")
        private set
    private var chatJob: Job? = null
    private var preferenceJob: Job? = null

    var advice by mutableStateOf(emptyList<JSONObject>())
        private set
    var adviceLoaded by mutableStateOf(false)
        private set

    private fun inboxRows(): List<JSONObject> =
        execute(request("advice/inbox")) {
            val rows = JSONArray(it.string())
            List(rows.length()) { i -> rows.getJSONObject(i) }
        }

    var adviceSettings by mutableStateOf<JSONObject?>(null)
        private set

    fun loadAdvice() = runAction {
        advice = withContext(Dispatchers.IO) { inboxRows() }
        adviceLoaded = true
        adviceSettings =
            withContext(Dispatchers.IO) {
                execute(request("advice/settings")) { JSONObject(it.string()) }
            }
    }

    suspend fun saveAdviceSettings(settings: JSONObject) {
        val body = settings.toString().toRequestBody("application/json".toMediaType())
        val req = request("advice/settings").newBuilder().put(body).build()
        adviceSettings = try {
            withContext(Dispatchers.IO) {
                execute(req) {
                    JSONObject(it.string())
                }
            }
        } catch (e: SessionRejected) {
            clearSession()
            notice = e.message.orEmpty()
            throw e
        }
        classes.jobs()
        notice = "提醒设置已保存"
    }

    fun adviceAction(row: JSONObject, action: String) = runAction {
        advice =
            withContext(Dispatchers.IO) {
                val body =
                    JSONObject()
                        .put("action", action)
                        .put("edition", row.getInt("edition"))
                        .toString()
                execute(
                    request(
                        "advice/" + row.getString("id") + "/action",
                        body.toRequestBody("application/json".toMediaType()),
                    )
                ) {
                    Unit
                }
                classes.manager.cancel(row.getString("id") + ":" + row.getInt("edition"), 4)
                inboxRows()
            }
    }

    private fun runChat(action: suspend () -> Unit) {
        if (chatBusy || !signedIn) return
        chatBusy = true
        chatNotice = ""
        chatJob = viewModelScope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SessionRejected) {
                clearSession()
                notice = e.message.orEmpty()
            } catch (e: Exception) {
                chatNotice = e.localizedMessage ?: "连接失败"
            } finally {
                chatBusy = false
                partial = ""
            }
        }
    }

    fun loadChat() = runChat {
        val req = request("assistant/history")
        val history =
            withContext(Dispatchers.IO) {
                execute(req) { JSONObject(it.string()) }
            }
        val rows = history.getJSONArray("messages")
        messages = List(rows.length()) { ChatMessage.from(rows.getJSONObject(it)) }
        chatLoaded = true
        chatRunning = history.optBoolean("running")
        chatNeedsRefresh = false
        if (chatRunning) chatNotice = "助手正在回答，请稍后刷新对话"
    }

    private fun runPreference(action: suspend () -> Unit) {
        if (preferenceBusy || !signedIn) return
        preferenceBusy = true
        preferenceNotice = ""
        preferenceJob = viewModelScope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SessionRejected) {
                clearSession()
                notice = e.message.orEmpty()
            } catch (e: Exception) {
                preferenceNotice = e.localizedMessage ?: "连接失败"
            } finally {
                preferenceBusy = false
            }
        }
    }

    fun loadPreference(onLoaded: (String) -> Unit) = runPreference {
        val req = request("assistant/preference")
        preference = withContext(Dispatchers.IO) {
            execute(req) { JSONObject(it.string()).getString("text") }
        }
        onLoaded(preference)
    }

    fun savePreference(text: String, onSaved: () -> Unit) = runPreference {
        val body =
            JSONObject()
                .put("text", text)
                .toString()
                .toRequestBody("application/json".toMediaType())
        val req = request("assistant/preference").newBuilder().put(body).build()
        withContext(Dispatchers.IO) {
            execute(req) { Unit }
        }
        preference = text
        onSaved()
    }

    fun ask() = runChat {
        val draftAtSend = chatDraft
        val text = draftAtSend.trim()
        if (text.isEmpty() || !chatLoaded || chatRunning || chatNeedsRefresh) return@runChat
        val body =
            JSONObject()
                .put("text", text)
                .toString()
                .toRequestBody("application/json".toMediaType())
        val stream =
            http.newBuilder().readTimeout(180, java.util.concurrent.TimeUnit.SECONDS).build()
        val query = request("assistant/chat", body)
        var awaitingReply = false
        try {
            withContext(Dispatchers.IO) {
                stream.newCall(query).execute().use { r ->
                    if (r.code == 401) throw SessionRejected()
                    if (r.code == 409) {
                        withContext(Dispatchers.Main) { chatRunning = true }
                        throw IOException("当前会话正在回答，请稍后刷新")
                    }
                    if (!r.isSuccessful) throw SendRejected("发送失败（HTTP ${r.code}）")
                    awaitingReply = true
                    withContext(Dispatchers.Main) {
                        messages = messages + ChatMessage("user", text)
                    }
                    val source = requireNotNull(r.body).source()
                    while (true) {
                        val line = source.readUtf8Line() ?: throw IOException("回复中断，请刷新对话")
                        val event = JSONObject(line)
                        when (event.getString("event")) {
                            "delta" ->
                                withContext(Dispatchers.Main) { partial += event.getString("text") }
                            "done" -> {
                                val answer = ChatMessage.from(event.getJSONObject("message"))
                                withContext(Dispatchers.Main) {
                                    messages = messages + answer
                                    if (chatDraft == draftAtSend) chatDraft = ""
                                }
                                break
                            }
                            "error" -> throw IOException(event.getString("text"))
                        }
                    }
                }
            }
        } catch (e: Exception) {
            if (awaitingReply || (e !is CancellationException && e !is SessionRejected && !chatRunning && e !is SendRejected)) {
                chatNeedsRefresh = true
            }
            throw e
        }
    }

    fun playCitation(ref: Citation, onFailure: () -> Unit = { notice = "录音播放失败" }): android.media.MediaPlayer? {
        val player = android.media.MediaPlayer()
        return try {
            val req =
                request(
                    "classroom/recordings/" + java.util.UUID.fromString(ref.recording) + "/audio"
                )
            player.setDataSource(
                getApplication<android.app.Application>(),
                Uri.parse(req.url.toString()),
                mapOf("Authorization" to requireNotNull(req.header("Authorization"))),
            )
            player.setOnPreparedListener {
                it.seekTo(ref.milliseconds, android.media.MediaPlayer.SEEK_CLOSEST)
                it.start()
            }
            player.setOnErrorListener { _, _, _ ->
                onFailure()
                true
            }
            player.prepareAsync()
            player
        } catch (e: Exception) {
            player.release()
            onFailure()
            null
        }
    }

    var timetable by mutableStateOf(emptyList<JSONObject>())
        private set
    var timetableLoaded by mutableStateOf(false)
        private set
    var timetableBusy by mutableStateOf(false)
        private set
    var timetableNotice by mutableStateOf("")
        private set
    private var timetableJob: Job? = null

    private fun updateTimetable(rows: JSONArray) {
        val now = System.currentTimeMillis() / 1000
        val (upcoming, past) =
            (0 until rows.length())
                .map { rows.getJSONObject(it) }
                .partition { it.getLong("ends") > now }
        timetable = upcoming + past.asReversed()
    }

    fun syncClasses() {
        if (timetableBusy || !signedIn) return
        updateTimetable(classes.rows())
        timetableBusy = true
        timetableNotice = ""
        timetableJob = viewModelScope.launch {
            try {
                val rows = withContext(Dispatchers.IO) {
                    ClassSync(classes).sync()
                    classes.rows()
                }
                updateTimetable(rows)
                timetableLoaded = true
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val cached = classes.rows()
                updateTimetable(cached)
                timetableNotice =
                    if (cached.length() > 0) "课表同步失败，正在显示本机课表" else "无法同步课表，请检查网络后重试"
            } finally {
                timetableBusy = false
            }
        }
    }

    private fun runFiles(action: suspend () -> Unit) {
        if (filesBusy || !signedIn) return
        filesBusy = true
        filesNotice = ""
        filesError = false
        filesJob = viewModelScope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SessionRejected) {
                clearSession()
                notice = e.message.orEmpty()
            } catch (e: Exception) {
                filesNotice = e.localizedMessage ?: "连接失败"
                filesError = true
            } finally {
                filesBusy = false
            }
        }
    }

    fun loadFiles() = runFiles {
        val req = request("files")
        files = withContext(Dispatchers.IO) { listFiles(req) }
        filesLoaded = true
    }

    fun logout() = runAction {
        withContext(Dispatchers.IO) {
            execute(request("logout", ByteArray(0).toRequestBody())) { Unit }
        }
        clearSession()
    }

    private fun clearSession() {
        chatJob?.cancel()
        preferenceJob?.cancel()
        timetableJob?.cancel()
        filesJob?.cancel()
        classes.logout()
        timetable = emptyList()
        timetableLoaded = false
        timetableNotice = ""
        advice = emptyList()
        adviceLoaded = false
        adviceSettings = null
        messages = emptyList()
        partial = ""
        preference = ""
        preferenceNotice = ""
        chatLoaded = false
        chatRunning = false
        chatNeedsRefresh = false
        chatDraft = ""
        chatNotice = ""
        token = ""
        files = emptyList()
        filesLoaded = false
        filesNotice = ""
        filesError = false
        selected = null
        signedIn = false
    }

    fun upload(resolver: ContentResolver, uri: Uri) = runFiles {
        filesNotice = "正在上传文件…"
        val endpoint = request("files")
        val uploaded = withContext(Dispatchers.IO) {
            var name = "upload.bin"
            resolver.query(
                uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameColumn = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeColumn = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameColumn >= 0) name = cursor.getString(nameColumn) ?: name
                    if (sizeColumn >= 0 && !cursor.isNull(sizeColumn) &&
                        cursor.getLong(sizeColumn) > 16L * 1024 * 1024
                    ) {
                        throw IOException("文件上限为 16 MiB")
                    }
                }
            }
            val body =
                object : RequestBody() {
                    override fun contentType() = "application/octet-stream".toMediaType()

                    override fun writeTo(sink: BufferedSink) {
                        val input = resolver.openInputStream(uri) ?: throw IOException("无法打开文件")
                        input.source().use { sink.writeAll(it) }
                    }
                }
            val url = endpoint.url.newBuilder().addQueryParameter("name", name).build()
            execute(endpoint.newBuilder().url(url).post(body).build()) {
                val row = JSONObject(it.string())
                Asset(row.getString("id"), row.getString("name"), row.getLong("size"))
            }
        }
        files = listOf(uploaded) + files.filter { it.id != uploaded.id }
        filesNotice = "${uploaded.name} 已上传"
    }

    fun save(resolver: ContentResolver, uri: Uri, asset: Asset) = runFiles {
        val req = request("files/${asset.id}")
        withContext(Dispatchers.IO) {
            execute(req) { data ->
                val out = resolver.openOutputStream(uri, "wt") ?: throw IOException("无法写入文件")
                out.use { data.byteStream().copyTo(it) }
            }
        }
        filesNotice = "文件已保存"
    }

    internal suspend fun recordingItems() = withContext(Dispatchers.IO) { classes.recordingItems() }

    internal suspend fun associateRecording(id: String, lessonId: String) =
        withContext(Dispatchers.IO) { classes.associateRecording(id, lessonId) }

    internal fun retryRecordings() = classes.jobs()

    internal fun cachedLessons(): List<JSONObject> {
        val rows = classes.rows()
        return List(rows.length()) { rows.getJSONObject(it) }
    }

    init {
        classes.rememberedSession()?.let {
            origin = it.origin
            account = it.account
            token = it.token
            signedIn = true
            classes.jobs()
            loadFiles()
        }
    }
}

class MainActivity : ComponentActivity() {
    private val client by viewModels<Client>()
    private var openAdvice by mutableStateOf(false)

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        if (intent.action == ADVICE_CHANNEL) openAdvice = true
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        openAdvice = intent.action == ADVICE_CHANNEL
        super.onCreate(savedInstanceState)
        val client = this.client
        setContent { LearningApp(client, openAdvice) { openAdvice = false } }
    }
}
