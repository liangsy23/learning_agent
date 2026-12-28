package dev.learning.agent
import okhttp3.RequestBody.Companion.asRequestBody
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID
import java.io.File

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

data class Asset(
    val id: String,
    val name: String,
    val size: Long,
    val courseId: String? = null,
    val course: String? = null,
    val term: String? = null,
    val lessonId: String? = null,
    val role: String = "courseware",
)

private val imageAssetExtensions = setOf("png", "jpg", "jpeg", "webp", "gif", "bmp")

internal fun Asset.isAttachment(): Boolean =
    role == "attachment" || name.substringAfterLast('.', "").lowercase() in imageAssetExtensions

internal enum class FileUploadState { QUEUED, UPLOADING, FAILED }

internal data class FileUpload(
    val id: String,
    val uri: Uri,
    val assignment: FileAssignment,
    val name: String = "新资料",
    val state: FileUploadState = FileUploadState.QUEUED,
    val error: String? = null,
)

private fun fileAsset(row: JSONObject): Asset {
    val name = row.getString("name")
    val ext = name.substringAfterLast('.', "").lowercase()
    val role = row.optionalText("role") ?: if (ext in imageAssetExtensions) "attachment" else "courseware"
    return Asset(
        id = row.getString("id"),
        name = name,
        size = row.getLong("size"),
        courseId = row.optionalText("course_id"),
        course = row.optionalText("course"),
        term = row.optionalText("term"),
        lessonId = row.optionalText("lesson_id"),
        role = role,
    )
}

private const val maxFileSize = 64L * 1024 * 1024

internal class SessionRejected : IOException("登录已失效，请重新登录")
private class SendRejected(message: String) : IOException(message)
internal class ApiRequestRejected(message: String, val status: Int) : IOException(message)

class Client(app: android.app.Application) : androidx.lifecycle.AndroidViewModel(app) {
    private val classes by lazy { Classes(app) }
    internal var restoring by mutableStateOf(true)
        private set
    private var entryAdvice: Job? = null
    var origin by mutableStateOf("https://learn.huangzhenghao.xyz")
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
    internal var fileUploads by mutableStateOf(emptyList<FileUpload>())
        private set
    private var attachmentDrafts by mutableStateOf(emptyMap<String, List<String>>())
    internal val chatAttachmentIds: List<String> get() = attachmentDrafts[conversationId].orEmpty()
    internal val canSendChatDraft: Boolean
        get() = if (chatWaiting) chatDraft.isNotBlank()
        else (chatDraft.isNotBlank() || chatAttachmentIds.isNotEmpty()) &&
            chatAttachmentIds.all { key -> files.any { it.id == key } }
    private var fileUploadJob: Job? = null
    private var filesRevision = 0

    var busy by mutableStateOf(false)
        private set

    var notice by mutableStateOf("")
        private set
    var selected: Asset? = null
    private var token = ""
    private val http by lazy { OkHttpClient.Builder().proxySelector(ServiceProxySelector()).followRedirects(false).build() }

    private val uploadHttp by lazy {
        http.newBuilder().writeTimeout(90, java.util.concurrent.TimeUnit.SECONDS)
            .readTimeout(90, java.util.concurrent.TimeUnit.SECONDS).build()
    }

    private val workspaceHttp by lazy {
        http.newBuilder().readTimeout(150, java.util.concurrent.TimeUnit.SECONDS).build()
    }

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

    private fun <T> execute(request: Request, transport: OkHttpClient = http, consume: (ResponseBody) -> T): T {
        return transport.newCall(request).execute().use { response ->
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
        annotationOnly: Boolean = false,
    ): Any? =
        withContext(Dispatchers.IO) {
            val params = page?.let { "page" to it.toString() }
            val body = payload?.toString()?.toRequestBody("application/json".toMediaType())
            val base = request("workspace/" + path, query = params)
            val req = base.newBuilder().apply {
                if (annotationOnly) url(base.url.newBuilder().addQueryParameter("annotation_only", "true").build())
            }.method(method, body).build()
            workspaceHttp.newCall(req).execute().use { response ->
                val data = response.body?.string().orEmpty()
                if (response.code == 401) throw SessionRejected()
                if (!response.isSuccessful)
                    throw ApiRequestRejected(
                        runCatching { JSONObject(data).getString("detail") }
                            .getOrDefault("请求失败（HTTP ${response.code}）"), response.code
                    )
                if (data.isBlank()) null else org.json.JSONTokener(data).nextValue()
            }
        }

    suspend fun apiCall(path: String, method: String = "GET", payload: JSONObject? = null,
                        query: Pair<String, String>? = null, extraQuery: Map<String, String> = emptyMap()): Any? =
        withContext(Dispatchers.IO) {
            val body = payload?.toString()?.toRequestBody("application/json".toMediaType())
            val base = request(path, query = query)
            val url = base.url.newBuilder().apply {
                extraQuery.forEach { (key, value) -> addQueryParameter(key, value) }
            }.build()
            val req = base.newBuilder().url(url).method(method, body).build()
            http.newCall(req).execute().use { response ->
                val data = response.body?.string().orEmpty()
                if (response.code == 401 && req.header("Authorization") != null) throw SessionRejected()
                if (!response.isSuccessful)
                    throw ApiRequestRejected(
                        runCatching { JSONObject(data).optString("detail") }
                            .getOrNull()
                            ?.takeIf { it.isNotBlank() }
                            ?: "请求失败（HTTP ${response.code}）", response.code
                    )
                if (data.isBlank()) null else org.json.JSONTokener(data).nextValue()
            }
        }

    internal suspend fun agentGet(path: String, parameters: Map<String, String> = emptyMap()): JSONArray = withContext(Dispatchers.IO) {
        val req = request("agent/$path")
        val url = req.url.newBuilder().apply { parameters.filterValues(String::isNotBlank).forEach { (key, value) -> addQueryParameter(key, value) } }.build()
        execute(req.newBuilder().url(url).build()) { JSONArray(it.string()) }
    }

    private val readingLock = Mutex()
    private var readingSequence = 0L
    fun saveReadingPosition(source: JSONObject, title: String, position: Int, complete: (Boolean) -> Unit = {}) {
        val sequence = ++readingSequence
        val session = token
        viewModelScope.launch {
            readingLock.withLock {
                if (session.isBlank() || session != token || sequence != readingSequence) return@withLock
                val saved = try {
                    apiCall("workspace/reading-state", "PUT", JSONObject().put("source", source)
                        .put("title", title.take(240)).put("position", position.coerceIn(0, 10_000_000)))
                    true
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { false }
                if (session == token && sequence == readingSequence) complete(saved)
            }
        }
    }

    suspend fun noteImage(key: String) = loadBitmap("files/${java.util.UUID.fromString(key)}/image")

    suspend fun scanPreview(run: String, index: Int) =
        loadBitmap("agent/runs/${java.util.UUID.fromString(run)}/pages/$index/preview")

    private suspend fun loadBitmap(path: String): android.graphics.Bitmap = withContext(Dispatchers.IO) {
        execute(request(path)) { body ->
            body.byteStream().use { stream -> android.graphics.BitmapFactory.decodeStream(stream) ?: throw IOException("图片无法读取") }
        }
    }

    internal fun noteImagePayloadBlocking(key: String): Pair<String, ByteArray> {
        val req = request("files/${java.util.UUID.fromString(key)}/image")
        workspaceHttp.newCall(req).execute().use { response ->
            if (response.code == 401) throw SessionRejected()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            val mime = response.header("Content-Type")?.substringBefore(';')?.trim()?.ifBlank { "image/png" } ?: "image/png"
            val bytes = response.body?.bytes() ?: byteArrayOf()
            return mime to bytes
        }
    }

    private val pdfDownloads = Array(8) { Mutex() }

    internal suspend fun ensurePdfFile(key: String, refresh: Boolean = false): java.io.File = withContext(Dispatchers.IO) {
        val cacheKey = java.security.MessageDigest.getInstance("SHA-256").digest((origin+"|"+account+"|"+key).toByteArray()).joinToString("") { "%02x".format(it) }
        val file = java.io.File(getApplication<android.app.Application>().cacheDir, "study-$cacheKey.pdf")
        val req = request("workspace/materials/" + UUID.fromString(key) + "/pdf")
        pdfDownloads[cacheKey.first().code % pdfDownloads.size].withLock {
            val stamp = File(file.parentFile, file.name + ".revision")
            if (!refresh && file.isFile && file.length() > 5L && stamp.isFile) {
                val valid = try {
                    val current = workspace("materials/$key/revision") as JSONObject
                    stamp.readText() == current.getString("revision")
                } catch (e: SessionRejected) { throw e }
                catch (e: ApiRequestRejected) {
                    if (e.status in listOf(403, 404, 410)) { stamp.delete(); file.delete(); throw e }
                    throw e
                } catch (_: IOException) { true } // Offline copy, verified again at send time.
                if (valid) return@withLock file
            }
            var revision: String? = null
            val staged = java.io.File.createTempFile("study-", ".part", file.parentFile)
            try {
                workspaceHttp.newCall(req).execute().use { r ->
                    if (r.code == 401) throw SessionRejected()
                    if (!r.isSuccessful) throw ApiRequestRejected("课件暂不可用（HTTP ${r.code}）", r.code)
                    revision = r.header("X-Workspace-Revision")
                    val body = r.body ?: throw IOException("课件内容为空")
                    val bytes = try {
                        staged.outputStream().use { out -> body.byteStream().copyTo(out) }
                    } catch (e: IOException) {
                        android.util.Log.w("AlanPdf", "Preview stream ${r.code}: ${staged.length()}/${body.contentLength()} bytes (${e.javaClass.simpleName})")
                        throw e
                    }
                    if (bytes < 5L || (body.contentLength() >= 0 && bytes != body.contentLength())) {
                        throw IOException("课件没有下载完整")
                    }
                }
                stamp.delete()
                if (!staged.renameTo(file)) throw IOException("课件缓存没有写入")
                revision?.takeIf { it.matches(Regex("[a-f0-9]{64}")) }?.let { stamp.writeText(it) }
                file
            } finally { staged.delete() }
        }
    }

    fun deleteFile(id: String) = viewModelScope.launch {
        if (filesBusy) return@launch
        filesBusy = true
        filesError = false
        filesNotice = ""
        try {
            apiCall("files/${java.util.UUID.fromString(id)}", "DELETE")
            files = files.filterNot { it.id == id }
            filesNotice = "已删除资料"
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            filesError = true
            filesNotice = if (e is ApiRequestRejected) e.message.orEmpty() else "删除失败，请重试。"
        } finally {
            filesBusy = false
        }
    }

    suspend fun originalPage(key: String, number: Int): android.graphics.Bitmap =
        withContext(Dispatchers.IO) {
            val file = ensurePdfFile(key)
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
        }

    private fun listFiles(req: Request): List<Asset> {
        val rows = execute(req) { JSONArray(it.string()) }
        return List(rows.length()) { i ->
            val item = rows.getJSONObject(i)
            fileAsset(item)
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
        activateSession(received)
    }

    internal var historyRevision by mutableStateOf(0)
    var messages by mutableStateOf(emptyList<ChatMessage>())
        private set

    private val studyAttempts = linkedMapOf<String, StudyAttempt>()

    internal fun studyAttempt(item: JSONObject): StudyAttempt {
        val id = item.getString("id")
        if (studyAttempts.size >= 80) {
            val old = studyAttempts.entries.firstOrNull { it.key != id && it.value.evictable }
            if (old != null) studyAttempts.remove(old.key)
        }
        return studyAttempts.getOrPut(id) { StudyAttempt(this, item) }
    }

    internal fun flushStudyEdits() = studyAttempts.values.forEach { it.flush() }

    var partial by mutableStateOf("")
        private set
    private var readingRun by mutableStateOf<Pair<String,List<JSONObject>>?>(null)
    val readingPages get() = readingRun?.takeIf { it.first == chatPreviewRunId }?.second.orEmpty()
    private var studyPhase by mutableStateOf<Pair<String, String>?>(null)
    val studyProgress: String? get() {
        val phase = studyPhase?.takeIf { it.first == chatPreviewRunId }?.second ?: return null
        return when {
            phase.startsWith("preparing_") -> "正在整理" + (studyNames[phase.removePrefix("preparing_")] ?: "学习材料") + "…"
            phase == "checking_questions" -> "正在核对题目和选项…"
            phase == "choosing_study" -> "正在查找依据，选择适合你的下一步…"
            phase == "reading_study" -> "正在读取刚上传的课件…"
            phase == "checking_worked" -> "正在复算例题，检查每一步的提示…"
            phase == "checking_study" -> "正在核对学习内容…"
            phase == "composing_quiz" -> "学习材料已整理好，正在据此出题…"
            phase == "reconnecting" -> "正在恢复连接，任务记录会保留…"
            else -> null
        }
    }
    private var reviewingRun by mutableStateOf<String?>(null)
    val checkingExplanation get() = reviewingRun != null && activeAgentRun?.optString("id") == reviewingRun

    var liveToolLabel by mutableStateOf("")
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
    var chatSearchOpen by mutableStateOf(false)
    var chatContext by mutableStateOf<JSONObject?>(null)
    var chatNotice by mutableStateOf("")
        private set
    var preferenceBusy by mutableStateOf(false)
        private set
    var preferenceNotice by mutableStateOf("")
        private set
    private var chatJob: Job? = null
    private var chatCall: Call? = null
    private var preferenceJob: Job? = null

    var advice by mutableStateOf(emptyList<JSONObject>())
        private set
    var adviceGoals by mutableStateOf(emptyList<JSONObject>())
        private set
    var adviceLoaded by mutableStateOf(false)
        private set

    val unreadAdviceCount: Int
        get() = advice.count { it.optString("state") == "published" }

    private fun inboxRows(): List<JSONObject> =
        execute(request("advice/inbox")) {
            val rows = JSONArray(it.string())
            List(rows.length()) { i -> rows.getJSONObject(i) }
        }

    private fun goalRows(): List<JSONObject> =
        runCatching {
            execute(request("advice/goals")) {
                val rows = JSONArray(it.string())
                List(rows.length()) { i -> rows.getJSONObject(i) }
            }
        }.getOrDefault(emptyList())

    var adviceSettings by mutableStateOf<JSONObject?>(null)
        private set

    fun loadAdvice() = runAction {
        advice = withContext(Dispatchers.IO) { inboxRows() }
        adviceGoals = withContext(Dispatchers.IO) { goalRows() }
        adviceLoaded = true
        adviceSettings =
            withContext(Dispatchers.IO) {
                execute(request("advice/settings")) { JSONObject(it.string()) }
            }
    }

    fun toggleGoalStep(goalId: String, stepIndex: Int) = runAction {
        val updated = apiCall(
            "advice/goals/$goalId",
            "PATCH",
            JSONObject().put("step_index", stepIndex),
        ) as? JSONObject
        if (updated != null) {
            adviceGoals = adviceGoals.map { if (it.optString("id") == goalId) updated else it }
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
        refreshReminders()
        classes.reminderJob()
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
        liveToolLabel = ""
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
                liveToolLabel = ""
            }
        }
    }

    private var chatLoadJob: Job? = null
    private var watchingRun: String? = null
    private var pendingTurn: JSONObject? = null
    private var pendingCommand: JSONObject? = null
    private var commandKind = ""
    private var commandRun = ""
    private var chatEpoch = 0
    var olderChatBefore by mutableLongStateOf(0L)
        private set
    var olderChatBusy by mutableStateOf(false)
        private set
    var conversationId by mutableStateOf("")
        private set
    var activeAgentRun by mutableStateOf<JSONObject?>(null)
        private set
    internal var mode by mutableStateOf(LearningMode.Auto)
        private set
    internal var teaching by mutableStateOf<TeachingSession?>(null)
        private set
    internal var researchRun by mutableStateOf<JSONObject?>(null)
        private set

    internal fun chooseMode(value: LearningMode, resume: TeachingSession? = null) {
        require(value != LearningMode.Exam)
        mode = value
        teaching = if (value.teaching) {
            resume?.takeIf { it.kind == value.method } ?: TeachingSession(requireNotNull(value.method))
        } else null
    }

    internal val methodError: String?
        get() {
            if (chatWaiting) return null
            val selection = chatContext?.optJSONObject("workspace")?.optJSONObject("selection")
            return mode.inputError(researchRun != null, selection != null &&
                selection.optionalText("text").isNullOrBlank(), quote != null)
        }

    private fun recordTeachingTurn(state: JSONObject?, text: String) {
        val current = teaching ?: return
        if (state?.optString("kind") != current.kind) return
        teaching = current.recorded(state.optString("session_id"), state.optInt("step"), text)
    }
    internal var quote by mutableStateOf<ChatMessage?>(null)
    internal var helpLevel by mutableStateOf("medium")
        private set
    internal var reasoningEffort by mutableStateOf("auto")
        private set

    private val userOptions get() = getApplication<android.app.Application>()
        .getSharedPreferences("learning-options", android.content.Context.MODE_PRIVATE)
    internal fun changeHelp(level: String = helpLevel, effort: String = reasoningEffort) {
        if (!signedIn || classes.identity.isEmpty()) return
        helpLevel = level
        reasoningEffort = effort
        val scope = classes.identity
        userOptions.edit().putString("$scope.help", level).putString("$scope.effort", effort).apply()
    }
    private val workspaceWindow = UUID.randomUUID().toString()
    private var focusSequence = 0L

    internal suspend fun snapshot(asset: String, page: Int, revision: String?, selection: JSONObject?): JSONObject {
        val target = JSONObject().put("kind", "material").put("id", asset).put("page", page)
        if (!revision.isNullOrEmpty()) target.put("revision", revision)
        val body = JSONObject().put("target", target).put("view_id", workspaceWindow)
            .put("focus_epoch", ++focusSequence).put("selection", selection)
        return workspace("context-snapshots", "POST", body) as JSONObject
    }

    internal suspend fun openSnapshot(ref: String): JSONObject {
        val value = workspace("context-snapshots/" + UUID.fromString(ref)) as JSONObject
        val target = value.getJSONObject("target")
        return JSONObject().put("asset_id", target.getString("id")).put("name", value.getString("title"))
            .put("page", target.getInt("page")).put("workspace", value)
    }
    var chatHistoryOpen by mutableStateOf(false)
    var chatKnowledgeOpen by mutableStateOf(false)
    var knowledgeIds by mutableStateOf(emptyList<String>())
    var knowledgeTitles by mutableStateOf(emptyList<String>())
    val chatWaiting: Boolean get() = activeAgentRun?.optString("state") == "waiting_input"
    val chatPreviewRunId: String? get() = activeAgentRun?.optString("id") ?: pendingTurn?.optString("id")
    val chatSubmitting: Boolean get() = agentSubmitting
    private var agentSubmitting by mutableStateOf(false)
    private fun terminalAgent(state: String) = state in listOf("completed", "failed", "cancelled", "interrupted")

    private var reminderRefresh: Job? = null
    private var reminderDirty = false
    private var lastReminderSignature = ""
    var reminderRevision by mutableIntStateOf(0)
        private set

    /** Never infer an alarm time from generated prose. Read the owner's current
     * plan even on tool completion before the tutor finishes replying. */
    fun refreshReminders() {
        if (!signedIn || classes.identity.isEmpty()) return
        reminderDirty = true
        if (reminderRefresh?.isActive == true) return
        reminderRefresh = viewModelScope.launch {
            try {
                while (reminderDirty) {
                    reminderDirty = false
                    val sync = ClassSync(classes)
                    val goals = withContext(Dispatchers.IO) { sync.syncReminderPlan() }
                    if (goals.any { it.optLong("notify_at") in 1..(System.currentTimeMillis() / 1000) && it.optString("delivery") != "posted" })
                        classes.reminderJob()
                    reminderRevision++
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                if (signedIn) classes.reminderJob()
            }
        }
    }

    private fun applyConversation(value: JSONObject) {
        if(conversationId!=value.getString("id")||!chatLoaded){
            val context=value.getJSONArray("messages").objects().lastOrNull{it.optString("role")=="user"}?.optJSONObject("data")?.optJSONObject("context")
            knowledgeIds=context?.optJSONArray("knowledge_ids")?.let{a->List(a.length()){a.optString(it)}}.orEmpty()
            knowledgeTitles=context?.optJSONArray("knowledge_titles")?.let{a->List(a.length()){a.optString(it)}}.orEmpty()
        }
        val incoming = value.getJSONArray("messages").objects().map(ChatMessage::from)
        val firstOrdinal = incoming.firstOrNull()?.ordinal ?: 0
        val older = if(conversationId==value.getString("id"))messages.filter { it.ordinal in 1 until firstOrdinal } else emptyList()
        conversationId = value.getString("id")
        if(older.isEmpty())olderChatBefore=value.optLong("before")
        messages = older + incoming
        val changes = incoming.flatMap { it.data.optJSONArray("reminders")?.objects().orEmpty() }
            .joinToString("|") { it.optString("goal_id") + ":" + it.optLong("notify_at") }
        if (changes.isNotEmpty() && changes != lastReminderSignature) {
            lastReminderSignature = changes
            refreshReminders()
        }
        researchRun = value.optJSONObject("research_run")
        if (teaching != null) incoming.filter { it.role == "user" }.forEach { message ->
            recordTeachingTurn(message.data.optJSONObject("context")?.optJSONObject("method_state"), message.text)
        }
        val nextRun = value.optJSONObject("active_run")
        if (nextRun == null || nextRun.optString("id") != activeAgentRun?.optString("id") ||
            nextRun.optString("state") == "waiting_input" || partial.isBlank()
        ) {
            partial = nextRun?.optString("answer").orEmpty()
        }
        if (nextRun?.optString("id") != readingRun?.first) readingRun = null
        activeAgentRun = nextRun
        chatLoaded = true
        chatRunning = false
        chatBusy = agentSubmitting || (activeAgentRun != null && !chatWaiting)
    }

    fun loadOlderChat() {
        if(olderChatBefore<=0||olderChatBusy)return
        olderChatBusy=true
        val key=conversationId
        val cursor=olderChatBefore
        viewModelScope.launch {
            try {
                val page=apiCall("agent/conversations/$key", query="before" to cursor.toString()) as JSONObject
                if(key==conversationId&&cursor==olderChatBefore){
                    messages=page.getJSONArray("messages").objects().map(ChatMessage::from)+messages
                    olderChatBefore=page.optLong("before")
                }
            } catch(e:CancellationException){throw e}
            catch(_:Exception){chatNotice="较早的消息暂时无法读取，请重试。"}
            finally {olderChatBusy=false}
        }
    }

    private suspend fun syncAgentConversation() {
        val epoch = chatEpoch
        val value = if (conversationId.isBlank()) apiCall("agent/current", "POST", JSONObject(), query="limit" to "60")
            else apiCall("agent/conversations/$conversationId", query="limit" to "60")
        if (epoch != chatEpoch || !signedIn) return
        applyConversation(value as JSONObject)
        activeAgentRun?.let { watchAgentRun(it.getString("id")) }
    }

    internal fun refreshPageRequests() {
        // A passive refresh must never resend a turn or a pending command.
        if (!chatBusy && !chatWaiting && !chatNeedsRefresh && chatNotice.isBlank() &&
            !agentSubmitting && pendingTurn == null && pendingCommand == null &&
            messages.takeLast(60).any { it.data.has("page_wait") }) loadChat()
    }

    // Poll the canonical conversation for background status without replaying a pending submission.
    internal fun refreshIdleChat() {
        if (!chatBusy && activeAgentRun == null && !chatNeedsRefresh && !agentSubmitting &&
            pendingTurn == null && pendingCommand == null) loadChat()
    }

    fun loadChat() {
        if (!signedIn || chatLoadJob?.isActive == true) return
        pendingCommand?.let { agentCommand(commandKind, it.optString("text"), it.optJSONArray("answers") ?: JSONArray()); return }
        chatLoadJob = viewModelScope.launch {
            try {
                chatNotice = ""
                if (pendingTurn != null) submitAgentTurn() else syncAgentConversation()
            } catch (e: CancellationException) { throw e }
            catch (e: SessionRejected) { clearSession(); notice = e.message.orEmpty() }
            catch (e: Exception) { chatNotice = e.localizedMessage ?: "连接中断，任务记录会保留" }
        }
    }

    private fun watchAgentRun(id: String) {
        if (watchingRun == id && chatJob?.isActive == true) return
        chatCall?.cancel(); chatJob?.cancel(); watchingRun = id
        val epoch = chatEpoch
        chatJob = viewModelScope.launch {
            var cursor = 0L
            try {
                while (signedIn && epoch == chatEpoch) {
                    try {
                        val url = request("agent/runs/$id/events").url.newBuilder()
                            .addQueryParameter("follow", "true").addQueryParameter("after", cursor.toString()).build()
                        val req = request("agent/runs/$id/events").newBuilder().url(url)
                            .header("Accept", "application/x-ndjson")
                            .header("Accept-Encoding", "identity")
                            .build()
                        val transport = http.newBuilder().readTimeout(30, java.util.concurrent.TimeUnit.SECONDS).build()
                        var ended = false
                        withContext(Dispatchers.IO) {
                            transport.newCall(req).also { chatCall = it }.execute().use { response ->
                                if (response.code == 401) throw SessionRejected()
                                if (!response.isSuccessful) throw IOException("无法读取任务进度（HTTP ${response.code}）")
                                val source = requireNotNull(response.body).source()
                                while (true) {
                                    val line = source.readUtf8Line() ?: break
                                    if (line.isBlank()) continue
                                    val event = JSONObject(line)
                                    cursor = maxOf(cursor, event.optLong("id", 0))
                                    val data = event.optJSONObject("data") ?: JSONObject()
                                    withContext(Dispatchers.Main) {
                                        if (epoch != chatEpoch) return@withContext
                                        when (event.optString("event")) {
                                            "answer" -> data.optString("text").takeIf { it.isNotBlank() }?.let { partial = it }
                                            "tool" -> if (data.optString("state") == "success" && data.optString("name") in
                                                setOf("learning_set_reminder", "learning_reschedule", "learning_rest")) refreshReminders()
                                            "study_start" -> readingRun = id to data.optJSONArray("pages")?.objects().orEmpty()
                                            "status" -> {
                                                val phase = data.optString("phase")
                                                reviewingRun = id.takeIf { phase == "checking_explanation" }
                                                studyPhase = id to phase
                                            }
                                            "waiting" -> {
                                                activeAgentRun = JSONObject(activeAgentRun?.toString() ?: "{}").put("id", id).put("state", "waiting_input").put("waiting", data)
                                                chatBusy = false; partial = ""
                                            }
                                            "command_ack" -> if (data.optBoolean("accepted") && data.optString("kind") == "reply") {
                                                activeAgentRun = JSONObject(activeAgentRun?.toString() ?: "{}").put("state", "running").put("waiting", JSONObject.NULL)
                                                chatBusy = true
                                            }
                                            "snapshot" -> {
                                                activeAgentRun = data
                                                if (terminalAgent(data.optString("state"))) {
                                                    ended = true
                                                    chatNotice = data.optString("error")
                                                } else chatBusy = !chatWaiting
                                            }
                                            "terminal" -> {
                                                ended = true
                                                reviewingRun = null
                                                chatNotice = data.optString("error")
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        if (ended) { syncAgentConversation(); return@launch }
                        throw IOException("回复流中断")
                    } catch (e: CancellationException) { throw e }
                    catch (e: SessionRejected) { throw e }
                    catch (_: Exception) {
                        if (epoch != chatEpoch) return@launch
                        chatNotice = "正在重新连接，任务记录会保留。"
                        val snapshot = runCatching { apiCall("agent/runs/$id") as JSONObject }.getOrNull()
                        if (snapshot != null && terminalAgent(snapshot.optString("state"))) {
                            syncAgentConversation(); chatNotice = snapshot.optString("error"); return@launch
                        }
                        kotlinx.coroutines.delay(1000)
                    }
                }
            } catch (e: CancellationException) { throw e }
            catch (e: SessionRejected) { clearSession(); notice = e.message.orEmpty() }
            finally { if (watchingRun == id) { watchingRun = null; chatCall = null } }
        }
    }

    suspend fun chooseConversation(id: String? = null) {
        check(!agentSubmitting && pendingTurn == null) { "请等待当前消息提交完成" }
        val chosen = id ?: (apiCall("agent/conversations", "POST", JSONObject().put("id", UUID.randomUUID().toString())) as JSONObject).getString("id")
        val result = apiCall("agent/current", "POST", JSONObject().put("id", chosen), query="limit" to "60") as JSONObject
        chatEpoch++; chatCall?.cancel(); chatJob?.cancel(); watchingRun = null
        chatNotice = ""; chatDraft = ""; chooseMode(LearningMode.Auto); researchRun = null; chatContext = null; quote = null; applyConversation(result)
        activeAgentRun?.let { watchAgentRun(it.getString("id")) }
    }

    private suspend fun submitAgentTurn() {
        val payload = pendingTurn ?: return
        agentSubmitting = true; chatBusy = true; chatNotice = ""
        try {
            val result = apiCall("agent/conversations/$conversationId/turns", "POST", payload) as JSONObject
            payload.optJSONArray("attachment_ids")?.let { sent ->
                val ids = List(sent.length()) { index -> sent.getString(index) }.toSet()
                attachmentDrafts = attachmentDrafts + (conversationId to chatAttachmentIds.filterNot { it in ids })
            }
            if (payload.optionalText("quoted_message_id") == quote?.id) quote = null
            if (payload.has("workspace_ref") && payload.optionalText("workspace_ref") == chatContext?.optionalText("workspace_ref")) {
                chatContext = null
            }
            recordTeachingTurn(payload.optJSONObject("method_state"), payload.optString("text"))
            pendingTurn = null; chatNeedsRefresh = false
            if (result.optBoolean("background_research")) {
                researchRun = result
                if (mode == LearningMode.Research) chooseMode(LearningMode.Auto)
            } else {
                activeAgentRun = result
                watchAgentRun(result.getString("id"))
            }
        } catch (e: Exception) {
            // The same causal ID is retained for a deliberate retry. We never
            // fabricate a completed response or issue a new execution identity.
            if (e is ApiRequestRejected) {
                pendingTurn = null; chatNeedsRefresh = false
                if (chatDraft.isBlank() && payload.has("help_level")) chatDraft = payload.optString("text")
                syncAgentConversation()
            } else chatNeedsRefresh = true
            throw e
        } finally {
            agentSubmitting = false; chatBusy = activeAgentRun != null && !chatWaiting
        }
    }

    internal suspend fun transcribeUtterance(file: java.io.File): String = withContext(Dispatchers.IO) {
        val body = file.asRequestBody("audio/pcm".toMediaType())
        execute(request("agent/voice-transcript", body), workspaceHttp) { response ->
            JSONObject(response.string()).getString("text")
        }
    }

    fun ask(extra: JSONObject? = null, utterance: String? = null) {
        if (!signedIn || !chatLoaded || chatBusy || agentSubmitting || chatNeedsRefresh) return
        val filesToSend = if (utterance == null && extra == null && !chatWaiting) {
            if (!canSendChatDraft || methodError != null) return
            chatAttachmentIds.mapNotNull { key -> files.firstOrNull { it.id == key } }
        } else emptyList()
        val text = (utterance ?: chatDraft).trim().ifBlank {
            if (filesToSend.isEmpty()) return
            "请帮我看一下这些附件。"
        }
        if (utterance == null && extra == null) chatDraft = ""
        if (chatWaiting && extra == null) { replyAgent(text); return }
        val payload = JSONObject().put("id", UUID.randomUUID().toString()).put("text", text)
            .put("engine", mode.engine).put("capability", mode.capability)
            .put("knowledge_ids", JSONArray(knowledgeIds))
        if (mode == LearningMode.Auto && extra == null)
            payload.put("config", JSONObject().put("auto_route", true))
        if (extra == null && utterance == null) {
            payload.put("help_level", helpLevel).put("reasoning_effort", reasoningEffort)
            mode.method?.let { payload.put("method", it) }
            teaching?.let { session ->
                payload.put("method_state", JSONObject().put("kind", session.kind)
                    .put("session_id", session.id).put("step", session.step + 1))
            }
            quote?.let { payload.put("quoted_message_id", it.id) }
        }
        chatContext?.takeIf { extra == null && utterance == null }?.let { context ->
            context.optionalText("workspace_ref")?.let { payload.put("workspace_ref", it) }
            val source = JSONObject()
            for (name in listOf("asset_id", "recording_id", "course_id", "page", "segment"))
                if (context.has(name) && !context.isNull(name)) source.put(name, context.get(name))
            if (source.length() > 0) payload.put("source", source)
            context.optString("note_id").takeIf { it.isNotBlank() }?.let { payload.put("note_id", it) }
        }
        extra?.keys()?.forEach { name -> payload.put(name, extra.get(name)) }
        val data = JSONObject()
        if (filesToSend.isNotEmpty()) {
            payload.put("attachment_ids", JSONArray(filesToSend.map { it.id }))
            data.put("files", JSONArray(filesToSend.map { file ->
                JSONObject().put("id", file.id).put("name", file.name).put("size", file.size)
            }))
        }
        pendingTurn = payload
        messages = messages + ChatMessage("user", text, runId = payload.getString("id"), data = data)
        chatBusy = true
        chatLoadJob = viewModelScope.launch {
            try { submitAgentTurn() }
            catch (e: CancellationException) { throw e }
            catch (e: SessionRejected) { clearSession(); notice = e.message.orEmpty() }
            catch (e: Exception) { chatNotice = e.localizedMessage ?: "提交结果待核对，请点击重试" }
        }
    }

    fun replyAgent(text: String, answers: JSONArray = JSONArray()) = agentCommand("reply", text, answers)
    fun stopChat() = agentCommand("cancel")
    private fun agentCommand(kind: String, text: String = "", answers: JSONArray = JSONArray()) {
        val id = activeAgentRun?.optString("id")?.takeIf { it.isNotBlank() } ?: return
        if (agentSubmitting) return
        val prior = pendingCommand
        val body = if (prior != null && commandRun == id && commandKind == kind && prior.optString("text") == text && prior.optJSONArray("answers")?.toString() == answers.toString()) prior
            else JSONObject().put("id", UUID.randomUUID().toString()).put("text", text).put("answers", answers)
        pendingCommand = body; commandKind = kind; commandRun = id
        agentSubmitting = true
        viewModelScope.launch {
            try {
                apiCall("agent/runs/$id/$kind", "POST", body); pendingCommand = null
                chatNotice = ""; syncAgentConversation()
            } catch (e: CancellationException) { throw e }
            catch (e: SessionRejected) { clearSession(); notice = e.message.orEmpty() }
            catch (e: Exception) { chatNotice = e.localizedMessage ?: "操作结果待核对，请重试" }
            finally { agentSubmitting = false; chatBusy = activeAgentRun != null && !chatWaiting }
        }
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

    fun playCitation(ref: Citation, onFailure: () -> Unit = { notice = "录音播放失败" }): android.media.MediaPlayer? {
        val player = android.media.MediaPlayer()
        return try {
            val req =
                request(
                    "classroom/recordings/" + java.util.UUID.fromString(ref.recording) + "/audio"
                )
            val key = classes.identity
            val local = if (key.isBlank()) null else RecordingStore(classes.directory(key)).original(ref.recording)
            if (local != null) player.setDataSource(local.absolutePath) else player.setDataSource(
                getApplication<android.app.Application>(),
                Uri.parse(req.url.toString()),
                mapOf("Authorization" to requireNotNull(req.header("Authorization"))),
            )
            player.setOnPreparedListener {
                if (ref.milliseconds <= 0L) it.start()
                else {
                    it.setOnSeekCompleteListener { ready -> ready.start() }
                    it.seekTo(ref.milliseconds, android.media.MediaPlayer.SEEK_CLOSEST)
                }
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

    fun syncClasses(retryInBackground: Boolean = false) {
        if (timetableBusy || !signedIn) return
        timetableBusy = true
        timetableNotice = ""
        timetableJob = viewModelScope.launch {
            try {
                updateTimetable(withContext(Dispatchers.IO) { classes.rows() })
                val rows = withContext(Dispatchers.IO) {
                    ClassSync(classes).sync()
                    classes.rows()
                }
                updateTimetable(rows)
                timetableLoaded = true
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val cached = withContext(Dispatchers.IO) {
                    if (retryInBackground && classes.identity.isNotEmpty()) classes.jobs()
                    classes.rows()
                }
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
        val revision = filesRevision
        val loaded = withContext(Dispatchers.IO) { listFiles(req) }
        files = if (filesRevision == revision) loaded else (files + loaded).distinctBy { it.id }
        filesLoaded = true
    }

    fun logout() = runAction {
        withContext(Dispatchers.IO) {
            execute(request("logout", ByteArray(0).toRequestBody())) { Unit }
        }
        clearSession()
    }

    private fun clearSession() {
        entryAdvice?.cancel()
        studyAttempts.values.forEach { it.dispose() }
        studyAttempts.clear()
        reminderRefresh?.cancel()
        reminderDirty = false
        lastReminderSignature = ""
        chatEpoch++; chatLoadJob?.cancel(); pendingTurn = null; pendingCommand = null
        conversationId = ""; readingRun = null; activeAgentRun = null; watchingRun = null; agentSubmitting = false
        chatBusy = false; chooseMode(LearningMode.Auto); researchRun = null; quote = null; chatHistoryOpen = false
        chatKnowledgeOpen=false;knowledgeIds=emptyList();knowledgeTitles=emptyList()
        chatJob?.cancel()
        chatCall?.cancel()
        preferenceJob?.cancel()
        timetableJob?.cancel()
        filesJob?.cancel()
        fileUploadJob?.cancel()
        fileUploads.forEach { stagedUpload(it.id).delete() }
        fileUploads = emptyList()
        attachmentDrafts = emptyMap()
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
        chatContext = null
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

    fun upload(resolver: ContentResolver, uri: Uri) = upload(resolver, listOf(uri), FileAssignment())

    internal fun upload(resolver: ContentResolver, uris: List<Uri>, assignment: FileAssignment) {
        if (!signedIn || uris.isEmpty()) return
        queueUploads(resolver, uris.distinct(), assignment)
    }

    internal fun attachToChat(resolver: ContentResolver, uris: List<Uri>) {
        if (!signedIn || !chatLoaded || conversationId.isBlank() || chatBusy || chatWaiting || chatNeedsRefresh) return
        val selected = uris.distinct()
        val available = 5 - chatAttachmentIds.size
        if (selected.size > available) chatNotice = "一条消息最多添加 5 个附件"
        if (available <= 0 || selected.isEmpty()) return
        val assignment = FileAssignment(chatContext?.optionalText("course_id"))
        val ids = queueUploads(resolver, selected.take(available), assignment)
        attachmentDrafts = attachmentDrafts + (conversationId to (chatAttachmentIds + ids))
    }

    internal fun removeChatAttachment(id: String) {
        attachmentDrafts = attachmentDrafts + (conversationId to chatAttachmentIds.filterNot { it == id })
        dismissFileUpload(id)
    }

    internal fun uploadStudyFile(resolver: ContentResolver, uri: Uri, courseId: String): String? {
        if (!signedIn || !canAskStudy || courseId.isBlank()) return null
        return queueUploads(resolver, listOf(uri), FileAssignment(courseId)).firstOrNull()
    }

    private fun queueUploads(resolver: ContentResolver, uris: List<Uri>, assignment: FileAssignment): List<String> {
        val queued = uris.map { FileUpload(UUID.randomUUID().toString(), it, assignment) }
        fileUploads = fileUploads + queued
        startFileUploads(resolver)
        return queued.map { it.id }
    }

    internal fun retryFile(resolver: ContentResolver, id: String) {
        val failed = fileUploads.find { it.id == id && it.state == FileUploadState.FAILED } ?: return
        updateFileUpload(failed.copy(state = FileUploadState.QUEUED, error = null))
        startFileUploads(resolver)
    }

    internal fun dismissFileUpload(id: String) {
        if (fileUploads.none { it.id == id && it.state == FileUploadState.FAILED }) return
        stagedUpload(id).delete()
        fileUploads = fileUploads.filterNot { it.id == id && it.state == FileUploadState.FAILED }
    }

    private fun updateFileUpload(task: FileUpload) {
        fileUploads = fileUploads.map { if (it.id == task.id) task else it }
    }

    private fun acceptAsset(file: Asset) {
        filesRevision++
        files = listOf(file) + files.filterNot { it.id == file.id }
    }

    private fun stagedUpload(id: String): File =
        File(getApplication<android.app.Application>().cacheDir, "learning-upload-$id.asset")

    private suspend fun stageUpload(resolver: ContentResolver, uri: Uri, file: File) = withContext(Dispatchers.IO) {
        if (file.isFile) return@withContext
        var ready = false
        try {
            val input = resolver.openInputStream(uri) ?: throw IOException("无法打开选中的文件")
            input.use { stream ->
                file.outputStream().use { output ->
                    val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                    var written = 0L
                    while (true) {
                        ensureActive()
                        val count = stream.read(buffer)
                        if (count < 0) break
                        written += count
                        if (written > maxFileSize) throw IOException("文件上限为 64 MiB")
                        output.write(buffer, 0, count)
                    }
                }
            }
            ready = true
        } finally {
            if (!ready) file.delete()
        }
    }

    private fun startFileUploads(resolver: ContentResolver) {
        if (fileUploadJob?.isActive == true || !signedIn) return
        fileUploadJob = viewModelScope.launch {
            while (signedIn) {
                val queued = fileUploads.firstOrNull { it.state == FileUploadState.QUEUED } ?: break
                var item = queued.copy(state = FileUploadState.UPLOADING)
                updateFileUpload(item)
                val staged = stagedUpload(item.id)
                try {
                    if (item.name == "新资料") {
                        val name = withContext(Dispatchers.IO) {
                            resolver.query(item.uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                                if (cursor.moveToFirst()) cursor.getString(0) else null
                            }
                        }
                        item = item.copy(name = name?.takeIf { it.isNotBlank() } ?: "upload.bin")
                        updateFileUpload(item)
                    }
                    stageUpload(resolver, item.uri, staged)
                    val endpoint = request("files")
                    val url = endpoint.url.newBuilder()
                        .addQueryParameter("name", item.name)
                        .addQueryParameter("upload_id", item.id)
                        .apply {
                            item.assignment.courseId?.let { addQueryParameter("course_id", it) }
                            if(item.assignment.courseId==null&&item.assignment.lessonId==null)addQueryParameter("suggest_course","true")
                            item.assignment.lessonId?.let { addQueryParameter("lesson_id", it) }
                        }.build()
                    val body = staged.asRequestBody("application/octet-stream".toMediaType())
                    val file = withContext(Dispatchers.IO) {
                        execute(endpoint.newBuilder().url(url).post(body).build(), uploadHttp) {
                            fileAsset(JSONObject(it.string()))
                        }
                    }
                    acceptAsset(file)
                    staged.delete()
                    fileUploads = fileUploads.filterNot { it.id == item.id }
                    filesLoaded = true
                    filesNotice = "已上传：${file.name}"+file.course?.let{" · "+it}.orEmpty()
                    filesError = false
                } catch (e: CancellationException) {
                    staged.delete()
                    throw e
                } catch (e: SessionRejected) {
                    clearSession()
                    notice = e.message.orEmpty()
                } catch (e: Exception) {
                    val message = when (e) {
                        is SecurityException, is java.io.FileNotFoundException -> "无法读取文件，请重新选择"
                        is java.net.SocketTimeoutException -> "上传超时，请检查网络后重试"
                        is java.net.ConnectException, is java.net.UnknownHostException -> "无法连接服务器，请检查网络后重试"
                        else -> e.localizedMessage ?: "上传失败，请重试"
                    }
                    updateFileUpload(item.copy(state = FileUploadState.FAILED, error = message))
                }
            }
        }
    }

    internal fun assignFile(id: String, assignment: FileAssignment) = runFiles {
        val data = JSONObject()
            .put("course_id", assignment.courseId ?: JSONObject.NULL)
            .put("lesson_id", assignment.lessonId ?: JSONObject.NULL)
            .toString().toRequestBody("application/json".toMediaType())
        val req = request("files/$id/assignment").newBuilder().patch(data).build()
        val updated = withContext(Dispatchers.IO) { execute(req) { fileAsset(JSONObject(it.string())) } }
        acceptAsset(updated)
        filesNotice = "资料归属已更新"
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

    internal val workbookOwner get() = if (signedIn) classes.identity else ""

    internal suspend fun workbookSources(): JSONObject {
        val assets = files.filterNot { it.isAttachment() }.filter {
            it.name.substringAfterLast('.', "").lowercase() in setOf("pdf", "ppt", "pptx", "md", "txt")
        }
        val lessons = timetable.associateBy { it.optString("id") }
        val local = recordingItems().associateBy { it.id }
        val remote = try {
            (apiCall("classroom/recordings") as JSONArray).objects().filter { it.optLong("received") == it.optLong("size") }
        } catch (e: CancellationException) { throw e }
        catch (_: IOException) { emptyList() }
        val recordings = JSONArray()
        for (item in remote) {
            val lesson = lessons[item.optString("lesson_id")]
            val row = local[item.getString("id")]
            val segments = item.optJSONArray("segments")?.objects().orEmpty()
            val points = JSONArray()
            segments.forEachIndexed { index, segment ->
                points.put(JSONObject().put("segment",index).put("start_ms",segment.optLong("start_ms"))
                    .put("text",segment.optString("text").take(80)))
            }
            recordings.put(JSONObject().put("recording_id",item.getString("id"))
                .put("name",lesson?.optionalText("course") ?: row?.course ?: "课堂录音")
                .put("course_id",lesson?.optionalText("course_id")).put("segments",points)
                .put("marks",JSONArray(row?.offsets.orEmpty())))
        }
        return JSONObject().put("files", JSONArray(assets.map { file -> JSONObject()
            .put("asset_id",file.id).put("name",file.name).put("course_id",file.courseId) }))
            .put("recordings",recordings)
    }

    internal suspend fun syncWorkbook(owner: String, op: String, params: JSONObject): Any {
        if (owner.isBlank() || owner != workbookOwner) throw SessionRejected()
        val list = op == "listBooks"
        val save = op == "saveBook"
        val path = if (list) "workbook/books" else {
            val id = params.getString("id")
            require(id.matches(Regex("[a-zA-Z0-9_-]{1,120}")))
            if (op == "listRequirements") "workbook/requirements/$id" else "workbook/books/$id"
        }
        val body = if (save) withContext(Dispatchers.Default) {
            params.toString().toRequestBody("application/json".toMediaType())
        } else null
        if (owner != workbookOwner) throw SessionRejected()
        val req = request(path).newBuilder().method(if (save) "PUT" else "GET", body).build()
        return withContext(Dispatchers.IO) {
            uploadHttp.newCall(req).execute().use { response ->
                when (response.code) {
                    401 -> throw SessionRejected()
                    409 -> throw ApiRequestRejected("revision_conflict", 409)
                }
                if (!response.isSuccessful) throw ApiRequestRejected("作业本暂时无法同步。", response.code)
                val result = response.body?.string().orEmpty()
                if (list || op == "listRequirements") JSONArray(result) else JSONObject(result)
            }
        }
    }

    internal suspend fun askWorkbook(owner: String, params: JSONObject): JSONObject {
        if (owner.isBlank() || owner != workbookOwner) throw SessionRejected()
        val mode = when {
            params.optBoolean("grade") -> "grade"
            params.optBoolean("recheck") -> "recheck"
            else -> "ask"
        }
        val value = JSONObject().put("mode", mode).put("prompt", params.getString("prompt").trim())
            .put("images", params.optJSONArray("images") ?: JSONArray())
            .put("sources", params.optJSONArray("sources") ?: JSONArray())
        if (params.has("book_id")) {
            val id = params.getString("book_id")
            require(mode == "ask" && id.matches(Regex("[A-Za-z0-9_-]{1,120}")) &&
                value.getJSONArray("images").length() == 0 && value.getJSONArray("sources").length() > 0)
            value.put("book_id", id)
        }
        val body = withContext(Dispatchers.Default) { value.toString().toRequestBody("application/json".toMediaType()) }
        if (owner != workbookOwner) throw SessionRejected()
        val req = request("workbook/ask", body)
        return withContext(Dispatchers.IO) {
            workspaceHttp.newCall(req).execute().use { response ->
                if (response.code == 401) throw SessionRejected()
                val json = response.body?.string().orEmpty()
                if (!response.isSuccessful) {
                    val message = runCatching { JSONObject(json).getString("detail") }.getOrNull()?.takeIf { it.length <= 200 }
                    throw ApiRequestRejected(message ?: "作业答疑暂时不可用，请稍后重试。", response.code)
                }
                JSONObject(json)
            }
        }
    }

    internal suspend fun restoreRecording(row: LocalRecording, hash: String) {
        val key = classes.identity
        require(key.isNotBlank() && signedIn && hash.matches(Regex("[0-9a-f]{64}")))
        val req = request("classroom/recordings/${UUID.fromString(row.id)}/audio")
        withContext(Dispatchers.IO) {
            val dir = classes.directory(key)
            check(dir.usableSpace > row.size + 8L * 1024 * 1024) { "本机空间不足，暂时无法下载。" }
            val temp = File.createTempFile("audio-", ".download", dir)
            try {
                val digest = java.security.MessageDigest.getInstance("SHA-256")
                execute(req, uploadHttp) { body ->
                    java.security.DigestInputStream(body.byteStream(), digest).use { input ->
                        temp.outputStream().use { output -> input.copyTo(output); output.fd.sync() }
                    }
                }
                check(temp.length() == row.size && digest.digest().joinToString("") { "%02x".format(it) } == hash) {
                    "下载内容与原声不符，请重新下载。"
                }
                if (key == classes.identity) RecordingStore(dir).restore(row, temp)
            } finally { temp.delete() }
        }
    }

    internal suspend fun recordingItems() = withContext(Dispatchers.IO) { classes.recordingItems() }

    internal suspend fun associateRecording(id: String, lessonId: String) =
        withContext(Dispatchers.IO) { classes.associateRecording(id, lessonId) }

    internal suspend fun deferRecordingPages(id: String) =
        withContext(Dispatchers.IO) { classes.deferPages(id) }

    internal fun retryRecordings() = classes.jobs()

    internal fun cachedLessons(): List<JSONObject> {
        val rows = classes.rows()
        return List(rows.length()) { rows.getJSONObject(it) }
    }

    private fun activateSession(received: String) {
        token = received
        val owner = classes.identity
        helpLevel = userOptions.getString("$owner.help", "medium") ?: "medium"
        reasoningEffort = userOptions.getString("$owner.effort", "auto") ?: "auto"
        signedIn = true
        // The foreground already refreshes the classroom. Starting a second
        // immediate JobService at the same time contends for the same sync lock.
        syncClasses(retryInBackground = true)
        entryAdvice = viewModelScope.launch(Dispatchers.IO) {
            try {
                ClassSync(classes).syncAdvice()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                ensureActive()
                if (classes.identity.isNotEmpty()) classes.reminderJob()
            }
        }
        loadFiles()
    }

    init {
        viewModelScope.launch {
            try {
                val remembered = withContext(Dispatchers.IO) {
                    classes.rememberedSession()?.also { classes.ensurePeriodic() }
                }
                remembered?.let {
                    origin = it.origin
                    account = it.account
                    activateSession(it.token)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                notice = "暂时无法恢复上次的登录，请重新登录。"
            } finally {
                restoring = false
            }
        }
    }
}

class MainActivity : ComponentActivity() {
    companion object { @Volatile internal var visible = false }
    private val client by viewModels<Client>()
    private var adviceTarget by mutableStateOf<String?>(null)

    private fun receiveAdvice(intent: android.content.Intent) {
        if (intent.action != ADVICE_CHANNEL) return
        adviceTarget = intent.data?.takeIf { it.scheme == "alan-reminder" }?.schemeSpecificPart.orEmpty()
    }

    override fun onStart() {
        super.onStart()
        visible = true
        client.refreshReminders()
    }
    override fun onStop() { visible = false; client.flushStudyEdits(); SpeechMicrophone.interrupt(); super.onStop() }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        receiveAdvice(intent)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) receiveAdvice(intent)
        androidx.core.view.WindowCompat.getInsetsController(window, window.decorView).isAppearanceLightStatusBars = true
        val client = this.client
        setContent { LearningApp(client, adviceTarget) { adviceTarget = null } }
    }
}
