package dev.learning.agent

import android.content.ContentResolver
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewModelScope
import java.io.IOException
import kotlinx.coroutines.Dispatchers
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

class Client(app: android.app.Application) : androidx.lifecycle.AndroidViewModel(app) {
    private val classes = Classes(app)
    var origin by mutableStateOf("http://10.0.2.2:8010")
    var account by mutableStateOf("")
    var signedIn by mutableStateOf(false)
        private set

    var files by mutableStateOf(emptyList<Asset>())
        private set

    var busy by mutableStateOf(false)
        private set

    var notice by mutableStateOf("")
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
            if (response.code == 401 && token.isNotEmpty()) throw SessionRejected()
            val body = response.body ?: throw IOException("响应为空")
            if (!response.isSuccessful) throw IOException("请求失败（HTTP ${response.code}）")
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

    private fun listFiles(): List<Asset> {
        val rows = execute(request("files")) { JSONArray(it.string()) }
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
        files = withContext(Dispatchers.IO) { listFiles() }
    }

    var messages by mutableStateOf(emptyList<ChatMessage>())
        private set

    var partial by mutableStateOf("")
        private set

    var preference by mutableStateOf("")
        private set

    var chatLoaded by mutableStateOf(false)
        private set

    var advice by mutableStateOf(emptyList<JSONObject>())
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
        adviceSettings =
            withContext(Dispatchers.IO) {
                execute(request("advice/settings")) { JSONObject(it.string()) }
            }
    }

    fun saveAdviceSettings(settings: JSONObject) = runAction {
        val body = settings.toString().toRequestBody("application/json".toMediaType())
        adviceSettings =
            withContext(Dispatchers.IO) {
                execute(request("advice/settings").newBuilder().put(body).build()) {
                    JSONObject(it.string())
                }
            }
        advice = withContext(Dispatchers.IO) { inboxRows() }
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

    fun loadChat() = runAction {
        val history =
            withContext(Dispatchers.IO) {
                execute(request("assistant/history")) { JSONObject(it.string()) }
            }
        val rows = history.getJSONArray("messages")
        messages = List(rows.length()) { ChatMessage.from(rows.getJSONObject(it)) }
        preference =
            withContext(Dispatchers.IO) {
                execute(request("assistant/preference")) {
                    JSONObject(it.string()).getString("text")
                }
            }
        chatLoaded = true
        if (history.optBoolean("running")) notice = "助手正在回答，可稍后刷新对话"
    }

    fun savePreference(text: String) = runAction {
        val body =
            JSONObject()
                .put("text", text)
                .toString()
                .toRequestBody("application/json".toMediaType())
        withContext(Dispatchers.IO) {
            execute(request("assistant/preference").newBuilder().put(body).build()) { Unit }
        }
        preference = text
        notice = "学习偏好已保存"
    }

    fun ask(text: String) = runAction {
        val body =
            JSONObject()
                .put("text", text)
                .toString()
                .toRequestBody("application/json".toMediaType())
        val stream =
            http.newBuilder().readTimeout(180, java.util.concurrent.TimeUnit.SECONDS).build()
        val query = request("assistant/chat", body)
        try {
            withContext(Dispatchers.IO) {
                stream.newCall(query).execute().use { r ->
                    if (!r.isSuccessful)
                        throw IOException(
                            if (r.code == 409) "当前会话正在回答，请稍后刷新" else "请求失败（HTTP ${r.code}）"
                        )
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
                                withContext(Dispatchers.Main) { messages = messages + answer }
                                break
                            }
                            "error" -> throw IOException(event.getString("text"))
                        }
                    }
                }
            }
        } finally {
            partial = ""
        }
    }

    fun playCitation(ref: Citation): android.media.MediaPlayer? {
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
                notice = "录音播放失败"
                true
            }
            player.prepareAsync()
            player
        } catch (e: Exception) {
            player.release()
            notice = "录音播放失败"
            null
        }
    }

    var timetable by mutableStateOf(emptyList<JSONObject>())
        private set

    fun syncClasses() = runAction {
        val failure =
            withContext(Dispatchers.IO) {
                runCatching { ClassSync(classes).sync() }.exceptionOrNull()
            }
        val rows = classes.rows()
        val now = System.currentTimeMillis() / 1000
        val (upcoming, past) =
            (0 until rows.length())
                .map { rows.getJSONObject(it) }
                .partition { it.getLong("ends") > now }
        timetable = upcoming + past.asReversed()
        notice = if (failure == null) "课堂同步完成" else "同步失败，显示已缓存的课表"
    }

    fun refresh() = runAction {
        classes.jobs()
        files = withContext(Dispatchers.IO) { listFiles() }
    }

    fun logout() = runAction {
        withContext(Dispatchers.IO) {
            execute(request("logout", ByteArray(0).toRequestBody())) { Unit }
        }
        clearSession()
    }

    private fun clearSession() {
        classes.logout()
        timetable = emptyList()
        advice = emptyList()
        adviceSettings = null
        messages = emptyList()
        partial = ""
        preference = ""
        chatLoaded = false
        token = ""
        files = emptyList()
        selected = null
        signedIn = false
    }

    fun upload(resolver: ContentResolver, uri: Uri) = runAction {
        files =
            withContext(Dispatchers.IO) {
                val name =
                    resolver
                        .query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                        ?.use { if (it.moveToFirst()) it.getString(0) else null } ?: "upload.bin"
                val body =
                    object : RequestBody() {
                        override fun contentType() = "application/octet-stream".toMediaType()

                        override fun writeTo(sink: BufferedSink) {
                            val input = resolver.openInputStream(uri) ?: throw IOException("无法打开文件")
                            input.source().use { sink.writeAll(it) }
                        }
                    }
                execute(request("files", body, "name" to name)) { Unit }
                listFiles()
            }
    }

    fun save(resolver: ContentResolver, uri: Uri, asset: Asset) = runAction {
        withContext(Dispatchers.IO) {
            execute(request("files/${asset.id}")) { data ->
                val out = resolver.openOutputStream(uri, "wt") ?: throw IOException("无法写入文件")
                out.use { data.byteStream().copyTo(it) }
            }
        }
        notice = "文件已保存"
    }

    init {
        classes.rememberedSession()?.let {
            origin = it.origin
            account = it.account
            token = it.token
            signedIn = true
            refresh()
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
        setContent {
            MaterialTheme {
                var password by remember { mutableStateOf("") }
                var workspaceSource by remember { mutableStateOf<JSONObject?>(null) }
                var showTimetable by remember { mutableStateOf(false) }
                var showChat by remember { mutableStateOf(false) }
                var showAdvice by remember { mutableStateOf(false) }
                LaunchedEffect(openAdvice, client.signedIn, client.busy) {
                    if (openAdvice && client.signedIn && !client.busy) {
                        openAdvice = false
                        workspaceSource = null
                        showTimetable = false
                        showChat = false
                        showAdvice = true
                        client.loadAdvice()
                    }
                }
                val open =
                    rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri
                        ->
                        if (uri != null) client.upload(contentResolver, uri)
                    }
                val save =
                    rememberLauncherForActivityResult(
                        ActivityResultContracts.CreateDocument("application/octet-stream")
                    ) { uri ->
                        client.selected?.let {
                            if (uri != null) client.save(contentResolver, uri, it)
                        }
                    }
                Column(
                    Modifier.fillMaxSize().safeDrawingPadding().padding(24.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text("学习空间", style = MaterialTheme.typography.headlineLarge)
                    Recorder.activeCourse.value?.let { course ->
                        Button(
                            onClick = {
                                startService(
                                    android.content
                                        .Intent(this@MainActivity, Recorder::class.java)
                                        .setAction("stop")
                                )
                            }
                        ) {
                            Text("停止并保存 · " + course)
                        }
                    }
                    if (workspaceSource != null && client.signedIn) {
                        StudentWorkspace(client, workspaceSource!!) { workspaceSource = null }
                    } else if (showAdvice && client.signedIn) {
                        AdviceInbox(
                            client,
                            back = { showAdvice = false },
                            openWorkspace = { workspaceSource = it },
                            download = { asset ->
                                client.selected = asset
                                save.launch(asset.name)
                            },
                        )
                    } else if (showChat && client.signedIn) {
                        StudyChat(
                            client,
                            back = { showChat = false },
                            download = { asset ->
                                client.selected = asset
                                save.launch(asset.name)
                            },
                        )
                    } else if (showTimetable && client.signedIn) {
                        androidx.activity.compose.BackHandler { showTimetable = false }
                        Row {
                            TextButton(onClick = { showTimetable = false }) { Text("返回") }
                            TextButton(onClick = { client.syncClasses() }, enabled = !client.busy) {
                                Text("刷新课表")
                            }
                        }
                        Text("我的课表", style = MaterialTheme.typography.titleLarge)
                        if (client.busy) LinearProgressIndicator()
                        if (client.notice.isNotEmpty()) Text(client.notice)
                        if (client.timetable.isEmpty() && !client.busy) Text("暂无已同步的课次")
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(client.timetable, key = { it.getString("id") }) { lesson ->
                                val date =
                                    java.text.DateFormat.getDateTimeInstance(
                                        java.text.DateFormat.SHORT,
                                        java.text.DateFormat.SHORT,
                                    )
                                val starts =
                                    date.format(java.util.Date(lesson.getLong("starts") * 1000))
                                val ends =
                                    date.format(java.util.Date(lesson.getLong("ends") * 1000))
                                val details = buildList {
                                    add(lesson.getString("term"))
                                    if (!lesson.isNull("teaching_week")) {
                                        val pattern =
                                            when (lesson.optString("week_pattern")) {
                                                "odd" -> "单周"
                                                "even" -> "双周"
                                                else -> "每周"
                                            }
                                        add("第 ${lesson.getInt("teaching_week")} 教学周（$pattern）")
                                    }
                                    lesson
                                        .optString("teacher")
                                        .takeIf { it.isNotBlank() }
                                        ?.let { add("教师 $it") }
                                    lesson
                                        .optString("location")
                                        .takeIf { it.isNotBlank() }
                                        ?.let { add("地点 $it") }
                                    if (lesson.getBoolean("cancelled")) add("已取消")
                                }
                                Column {
                                    Text(
                                        lesson.getString("course"),
                                        style = MaterialTheme.typography.titleMedium,
                                    )
                                    Text("$starts — $ends")
                                    Text(details.joinToString(" · "))
                                }
                            }
                        }
                    } else if (!client.signedIn) {
                        OutlinedTextField(
                            client.origin,
                            { client.origin = it },
                            label = { Text("服务地址") },
                            singleLine = true,
                            enabled = !client.busy,
                        )
                        OutlinedTextField(
                            client.account,
                            { client.account = it },
                            label = { Text("账号") },
                            singleLine = true,
                            enabled = !client.busy,
                        )
                        OutlinedTextField(
                            password,
                            { password = it },
                            label = { Text("密码") },
                            singleLine = true,
                            visualTransformation = PasswordVisualTransformation(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        )
                        Button(
                            onClick = {
                                client.login(password)
                                password = ""
                            },
                            enabled = !client.busy,
                        ) {
                            Text("登录")
                        }
                    } else {
                        val notifications =
                            rememberLauncherForActivityResult(
                                ActivityResultContracts.RequestPermission()
                            ) { allowed ->
                                if (!allowed) client.notice = "课堂提醒需要通知权限，可在系统设置中开启"
                            }
                        LaunchedEffect(Unit) {
                            if (android.os.Build.VERSION.SDK_INT >= 33)
                                notifications.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                        }
                        if (
                            android.os.Build.VERSION.SDK_INT >= 31 &&
                                !getSystemService(android.app.AlarmManager::class.java)
                                    .canScheduleExactAlarms()
                        ) {
                            TextButton(
                                onClick = {
                                    startActivity(
                                        android.content.Intent(
                                            android.provider.Settings
                                                .ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                                            Uri.parse("package:" + packageName),
                                        )
                                    )
                                }
                            ) {
                                Text("允许准时提醒")
                            }
                        }
                        TextButton(
                            onClick = { workspaceSource = JSONObject() },
                            enabled = !client.busy,
                        ) {
                            Text("学习工作空间")
                        }
                        Row {
                            TextButton(
                                onClick = {
                                    showAdvice = true
                                    client.loadAdvice()
                                },
                                enabled = !client.busy,
                            ) {
                                Text("学习建议")
                            }
                            TextButton(
                                onClick = {
                                    showChat = true
                                    client.loadChat()
                                },
                                enabled = !client.busy,
                            ) {
                                Text("学习助手")
                            }
                        }
                        TextButton(
                            onClick = {
                                showTimetable = true
                                client.syncClasses()
                            },
                            enabled = !client.busy,
                        ) {
                            Text("同步并查看课表")
                        }
                        Text(
                            "我的文件 · ${client.account}",
                            style = MaterialTheme.typography.titleLarge,
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(
                                onClick = { open.launch(arrayOf("*/*")) },
                                enabled = !client.busy,
                            ) {
                                Text("上传文件")
                            }
                            TextButton(onClick = { client.refresh() }, enabled = !client.busy) {
                                Text("刷新")
                            }
                            TextButton(onClick = { client.logout() }, enabled = !client.busy) {
                                Text("退出")
                            }
                        }
                        if (client.files.isEmpty() && !client.busy) Text("还没有文件")
                    }
                    if (workspaceSource == null && !showChat && !showAdvice && !showTimetable) {
                        if (client.busy) LinearProgressIndicator()
                        if (client.notice.isNotEmpty()) Text(client.notice)
                        LazyColumn {
                            items(client.files, key = { it.id }) { asset ->
                                TextButton(
                                    enabled = !client.busy,
                                    onClick = {
                                        client.selected = asset
                                        save.launch(asset.name)
                                    },
                                ) {
                                    Text("${asset.name} · ${asset.size} B")
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
