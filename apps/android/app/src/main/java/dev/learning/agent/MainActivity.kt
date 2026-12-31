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

// Main-thread control of a single transfer. Cancelling a coroutine alone
// does not interrupt OkHttp's blocking execute().
internal class UploadTransfer(val id: String) {
    var job: Job? = null
    var call: Call? = null
    fun cancel() {
        job?.cancel()
        call?.cancel()
    }
}

internal data class FileUpload(
    val id: String,
    val uri: Uri,
    val assignment: FileAssignment,
    val name: String = "新资料",
    val state: FileUploadState = FileUploadState.QUEUED,
    val error: String? = null,
) {
    fun forRetry(): FileUpload {
        check(state == FileUploadState.FAILED)
        return copy(state = FileUploadState.QUEUED, error = null)
    }
}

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

private val privateChatDetails = Regex("""traceback|bearer\s|https?://|(?:provider|session|run|agent|request)[_ -]?id|provider_error|reasoning_content|<think|<analysis|[\w.]+Error:|[{}]""", RegexOption.IGNORE_CASE)
internal fun displayChatNotice(value:String):String = when {
    value.isBlank() -> ""
    value.length > 300 || value.none { it in '\u3400'..'\u9fff' } || privateChatDetails.containsMatchIn(value) ->
        "请求未完成，请检查网络或稍后重试。"
    else -> value
}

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
    internal val chatAttachmentIds: List<String> get() = attachmentDrafts[draftKey].orEmpty()
    internal val canSendChatDraft: Boolean
        get() = if (chatWaiting) chatDraft.isNotBlank()
        else (chatDraft.isNotBlank() || chatAttachmentIds.isNotEmpty()) &&
            chatAttachmentIds.all { key -> files.any { it.id == key } && fileUploads.none { it.id == key } }
    private var fileUploadJob: Job? = null
    private var activeUpload: UploadTransfer? = null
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

    private fun <T> execute(request: Request, transport: OkHttpClient = http, consume: (ResponseBody) -> T): T =
        executeCall(transport.newCall(request), consume)

    private fun <T> executeCall(call: Call, consume: (ResponseBody) -> T): T {
        return call.execute().use { response ->
            if (response.code == 401 && call.request().header("Authorization") != null) throw SessionRejected()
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

    internal suspend fun interactiveDocument(key: String): String = withContext(Dispatchers.IO) {
        execute(request("agent/files/${UUID.fromString(key)}/interactive"), workspaceHttp) { it.string() }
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

    private fun cachedPdf(key: String): File {
        val cacheKey = java.security.MessageDigest.getInstance("SHA-256").digest((origin+"|"+account+"|"+key).toByteArray()).joinToString("") { "%02x".format(it) }
        return File(getApplication<android.app.Application>().cacheDir, "study-$cacheKey.pdf")
    }

    private fun invalidatePdf(file: File) {
        File(file.parentFile, file.name + ".revision").delete()
        file.delete()
    }

    internal suspend fun ensurePdfFile(key: String, refresh: Boolean = false): java.io.File = withContext(Dispatchers.IO) {
        val file = cachedPdf(key)
        val session = token
        val req = request("workspace/materials/" + UUID.fromString(key) + "/pdf")
        pdfDownloads[file.name.hashCode().mod(pdfDownloads.size)].withLock {
            if (session != token || cachedPdf(key) != file) throw SessionRejected()
            val stamp = File(file.parentFile, file.name + ".revision")
            if (!refresh && file.isFile && file.length() > 5L && stamp.isFile) {
                val valid = try {
                    val current = workspace("materials/$key/revision") as JSONObject
                    stamp.readText() == current.getString("revision")
                } catch (e: SessionRejected) { invalidatePdf(file); throw e }
                catch (e: ApiRequestRejected) {
                    if (e.status in listOf(403, 404, 410)) invalidatePdf(file)
                    throw e
                } catch (_: IOException) { true } // Offline copy, verified again at send time.
                if (session != token || cachedPdf(key) != file) throw SessionRejected()
                if (valid) return@withLock file
                // A known stale revision must never become an offline fallback.
                invalidatePdf(file)
            }
            var revision: String? = null
            val staged = java.io.File.createTempFile("study-", ".part", file.parentFile)
            try {
                workspaceHttp.newCall(req).execute().use { r ->
                    if (r.code in listOf(401, 403, 404, 410)) invalidatePdf(file)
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
                if (session != token || cachedPdf(key) != file) throw SessionRejected()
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
            val cached = cachedPdf(id)
            apiCall("files/${java.util.UUID.fromString(id)}", "DELETE")
            withContext(Dispatchers.IO) {
                pdfDownloads[cached.name.hashCode().mod(pdfDownloads.size)].withLock { invalidatePdf(cached) }
            }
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
    private val scopedDrafts = mutableStateMapOf<String,String>()
    private val draftKey: String get() {
        val c = chatContext
        val target = when {
            c==null -> "chat"
            c.has("exam_ref") -> c.getJSONObject("exam_ref").let { "exam:"+it.optString("paper")+":"+it.optString("question") }
            c.has("recording_id") -> "recording:"+c.optString("recording_id")+":"+c.optString("segment")
            c.has("note_id") -> "note:"+c.optString("note_id")
            c.has("asset_id") -> "paper:"+c.optString("asset_id")
            else -> "chat"
        }
        return "$conversationId/$target"
    }
    private var pendingDraftKey = ""
    var chatDraft:String
        get() = scopedDrafts[draftKey].orEmpty()
        set(value) { if(value.isEmpty())scopedDrafts.remove(draftKey) else scopedDrafts[draftKey]=value }
    var chatSearchOpen by mutableStateOf(false)
    private var activeChatContext by mutableStateOf<JSONObject?>(null)
    var chatContext:JSONObject?
        get() = activeChatContext
        set(value) {
            val previous=draftKey
            activeChatContext=value
            if(previous!=draftKey){ quote=null; lineTrial=null;diagramReading=null }
        }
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
    private var pendingPaper: JSONObject? = null
    internal val paperOwner get()=classes.identity
    private var pendingDraft: String? = null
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
    internal var researchScope by mutableStateOf("course")
    internal var wave by mutableStateOf<WaveTrial?>(null)
    internal var teaching by mutableStateOf<TeachingSession?>(null)
        private set
    internal var researchRun by mutableStateOf<JSONObject?>(null)
        private set

    internal fun chooseMode(value: LearningMode, resume: TeachingSession? = null) {
        if(value in listOf(LearningMode.Exam,LearningMode.Research)&&chatContext?.has("exam_ref")==true)chatContext=null
        if(value != mode){lineTrial = null;diagramReading=null}
        mode = value
        if(value!=LearningMode.Visual)wave=null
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
    internal val diagramViews = linkedMapOf<String,String>()
    internal var diagramReading by mutableStateOf<String?>(null)
    private var submittedDiagram:String?=null
    internal var lineTrial by mutableStateOf<JSONObject?>(null)
    internal var lastConsumedRef by mutableStateOf("")
    internal fun extendDraft(text:String):Boolean {
        val revised=if(chatDraft.isBlank())text else chatDraft.trimEnd()+"\n"+text
        if(revised.length>16000){chatNotice="草稿已满，请先缩短内容。";return false}
        chatDraft=revised
        return true
    }
    internal var quote by mutableStateOf<ChatMessage?>(null)
    internal var helpLevel by mutableStateOf("auto")
        private set
    internal var supportsHigh by mutableStateOf(true)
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
    internal var pendingWorkspaceAction by mutableStateOf<JSONObject?>(null)
        private set
    private val workspaceActions = linkedSetOf<String>()
    private var openingAction: JSONObject? = null
    internal fun leaveChatView() { focusSequence++ }
    private fun receiveWorkspaceAction(run:String, action:JSONObject) {
        val key = action.optString("action_id")
        if (key.isBlank() || run!=action.optString("run_id") || workspaceWindow!=action.optString("view_id") ||
            !workspaceActions.add(key)) return
        if (workspaceActions.size>256) workspaceActions.remove(workspaceActions.first())
        if (!action.optBoolean("explicit") || action.optLong("expected_focus_epoch")!=focusSequence ||
            openingAction!=null || pendingWorkspaceAction!=null || !MainActivity.visible) {
            acknowledgeWorkspace(action,"deferred")
            return
        }
        pendingWorkspaceAction=action
        viewModelScope.launch {
            kotlinx.coroutines.delay(15000)
            if (pendingWorkspaceAction===action) acknowledgeWorkspace(action,"deferred")
            if (openingAction===action) acknowledgeWorkspace(action,"failed")
        }
    }
    internal fun startWorkspace(action: JSONObject):Boolean {
        if (pendingWorkspaceAction!==action || action.optLong("expected_focus_epoch")!=focusSequence ||
            !MainActivity.visible) return false
        pendingWorkspaceAction=null
        openingAction=action
        return true
    }
    internal fun actionReady(source:JSONObject, page:Int=0, revision:String?=null) {
        val action=openingAction ?: return
        if (source.optString("_action")!=action.optString("action_id"))return
        val target=action.getJSONObject("target")
        if(target.optString("kind")=="material" && (page!=target.optInt("page") ||
            revision!=target.optionalText("revision"))) return
        acknowledgeWorkspace(action, if(MainActivity.visible)"applied" else "deferred")
    }
    internal fun acknowledgeWorkspace(action:JSONObject,status:String) {
        if(pendingWorkspaceAction===action)pendingWorkspaceAction=null
        if(openingAction===action)openingAction=null
        val body=JSONObject().put("status",status).put("view_id",workspaceWindow)
        action.optJSONObject("target")?.optionalText("revision")?.let{body.put("revision",it)}
        val run=UUID.fromString(action.getString("run_id"))
        val key=UUID.fromString(action.getString("action_id"))
        viewModelScope.launch {
            try{ apiCall("agent/runs/$run/workspace-actions/$key/ack","POST",body) }
            catch(e:CancellationException){throw e}
            catch(_:Exception){chatNotice="定位回执暂未同步。"}
        }
    }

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
        if(conversationId!=value.getString("id")) {lineTrial=null;diagramReading=null}
        if(conversationId!=value.getString("id")||!chatLoaded){
            val context=value.getJSONArray("messages").objects().lastOrNull{it.optString("role")=="user"}?.optJSONObject("data")?.optJSONObject("context")
            knowledgeIds=context?.optJSONArray("knowledge_ids")?.let{a->List(a.length()){a.optString(it)}}.orEmpty()
            knowledgeTitles=context?.optJSONArray("knowledge_titles")?.let{a->List(a.length()){a.optString(it)}}.orEmpty()
        }
        supportsHigh = value.optBoolean("supports_high",true)
        val incoming = value.getJSONArray("messages").objects().map(ChatMessage::from)
        val firstOrdinal = incoming.firstOrNull()?.ordinal ?: 0
        val older = if(conversationId==value.getString("id"))messages.filter { it.ordinal in 1 until firstOrdinal } else emptyList()
        conversationId = value.getString("id")
        if(older.isEmpty())olderChatBefore=value.optLong("before")
        messages = older + incoming
        val lessonSignature=incoming.mapNotNull { it.data.optJSONObject("lesson_change") }
            .filter { it.has("id") }.joinToString("|") { it.optString("id")+":"+it.optString("state") }
        if(lessonSignature.isNotBlank() && lessonSignature!=lastLessonSignature){
            lastLessonSignature=lessonSignature
            refreshLessonPlan()
        }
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

    private var readVersion = 0L
    private suspend fun syncAgentConversation() {
        val version = ++readVersion
        val epoch = chatEpoch
        val value = if (conversationId.isBlank()) apiCall("agent/current", "POST", JSONObject(), query="limit" to "60")
            else apiCall("agent/conversations/$conversationId", query="limit" to "60")
        if (epoch != chatEpoch || version != readVersion || !signedIn || pendingTurn != null) return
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
                                    val sequence = event.optLong("id",0)
                                    if(sequence>0 && sequence<=cursor)continue
                                    cursor = maxOf(cursor,sequence)
                                    val data = event.optJSONObject("data") ?: JSONObject()
                                    withContext(Dispatchers.Main) {
                                        if (epoch != chatEpoch) return@withContext
                                        when (event.optString("event")) {
                                            "workspace_action" -> receiveWorkspaceAction(id,data)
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
                        if (ended) {
                            val error = chatNotice
                            syncAgentConversation()
                            showTurnError(id, error)
                            return@launch
                        }
                        throw IOException("回复流中断")
                    } catch (e: CancellationException) { throw e }
                    catch (e: SessionRejected) { throw e }
                    catch (_: Exception) {
                        if (epoch != chatEpoch) return@launch
                        chatNotice = "正在重新连接，任务记录会保留。"
                        val snapshot = runCatching { apiCall("agent/runs/$id") as JSONObject }.getOrNull()
                        if (snapshot != null && terminalAgent(snapshot.optString("state"))) {
                            snapshot.optJSONObject("workspace_action")?.let { receiveWorkspaceAction(id,it) }
                            syncAgentConversation(); showTurnError(id, snapshot.optString("error")); return@launch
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
        chatNotice = ""; rejectedDraft = null; chooseMode(LearningMode.Auto); researchRun = null; chatContext = null; quote = null; applyConversation(result)
        activeAgentRun?.let { watchAgentRun(it.getString("id")) }
    }

    internal fun retryQuestion(message: ChatMessage) {
        if (!signedIn || chatBusy || chatWaiting || chatNeedsRefresh || agentSubmitting ||
            pendingTurn != null || pendingCommand != null || !message.data.optBoolean("can_retry") ||
            message.runId.isBlank() || messages.lastOrNull()?.id != message.id) return
        pendingDraft = null
        pendingPaper = null
        readVersion++
        pendingTurn = JSONObject().put("_retry", message.runId)
        chatBusy = true
        chatLoadJob = viewModelScope.launch {
            try { submitAgentTurn() }
            catch (e: CancellationException) { throw e }
            catch (e: SessionRejected) { clearSession(); notice = e.message.orEmpty() }
            catch (e: Exception) { chatNotice = e.localizedMessage ?: "未能确认重试结果，请再试一次。" }
        }
    }

    private fun showTurnError(runId: String, error: String) {
        // A failed message already has its own status and recovery action.
        chatNotice = if (messages.any { it.runId == runId && it.data.has("failure_reason") }) "" else error
    }

    private suspend fun submitAgentTurn() {
        val payload = pendingTurn ?: return
        agentSubmitting = true; chatBusy = true; chatNotice = ""
        try {
            // Capture immutable evidence only on explicit send, before submitting
            // the turn. A retry keeps the same evidence and the same turn id.
            val captured=pendingPaper
            if(captured!=null && !payload.has("workspace_ref")){
                val paper=captured.getJSONObject("workspace")
                val snapshot=snapshot(captured.getString("asset_id"),captured.getInt("page"),
                    paper.optionalText("revision"),paper.optJSONObject("selection"))
                payload.put("workspace_ref",snapshot.getString("workspace_ref"))
            }
            val retry = payload.optionalText("_retry")
            val result = if (retry == null) apiCall("agent/conversations/$conversationId/turns", "POST", payload) as JSONObject
                else apiCall("agent/runs/$retry/retry", "POST", JSONObject()) as JSONObject
            if (retry != null) messages = messages.map { item ->
                if (item.runId != retry) item else item.copy(runId = result.getString("id"),
                    data = JSONObject(item.data.toString()).apply {
                        remove("can_retry"); remove("failure_reason"); remove("can_restore")
                    })
            }
            if(captured!=null){
                lastConsumedRef=captured.optString("_box")
                if(chatContext===captured)chatContext=null
                pendingPaper=null
            }
            if (pendingDraft != null) payload.optJSONArray("attachment_ids")?.let { sent ->
                val ids = List(sent.length()) { index -> sent.getString(index) }.toSet()
                attachmentDrafts = attachmentDrafts + (pendingDraftKey to attachmentDrafts[pendingDraftKey].orEmpty().filterNot { it in ids })
            }
            if(submittedDiagram==diagramReading)diagramReading=null
            submittedDiagram=null
            if (pendingDraft != null && pendingDraft == scopedDrafts[pendingDraftKey]) scopedDrafts.remove(pendingDraftKey)
            if (payload.optString("capability")=="visualize" && mode==LearningMode.Visual) chooseMode(LearningMode.Auto)
            if (pendingDraft != null && payload.optionalText("quoted_message_id") == quote?.id) quote = null
            if (pendingDraft != null && payload.has("line_state") && payload.optJSONObject("line_state") === lineTrial) lineTrial=null
            if (pendingDraft != null && payload.has("exam_ref") && payload.optJSONObject("exam_ref")===chatContext?.optJSONObject("exam_ref"))chatContext=null
            if (pendingDraft != null && payload.has("workspace_ref") && payload.optionalText("workspace_ref") == chatContext?.optionalText("workspace_ref")) {
                lastConsumedRef=payload.optString("workspace_ref")
                chatContext = null
            }
            pendingDraft = null
            // applyConversation advances the session from the accepted message.
            // An explicit instruction can supersede the locally selected method.
            pendingTurn = null; pendingPaper=null; chatNeedsRefresh = false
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
            if (e is ApiRequestRejected && e.status !in listOf(502,504)) {
                pendingTurn = null; pendingPaper=null; chatNeedsRefresh = false
                pendingDraft?.takeIf { it.isNotBlank() && it != chatDraft }?.let { rejectedDraft = it }
                pendingDraft = null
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

    internal fun explainSelection(context: JSONObject) {
        if (!canAskStudy) return
        val ref = context.optionalText("workspace_ref") ?: return
        val extra = JSONObject().put("engine","qwenpaw").put("capability","chat")
            .put("knowledge_ids",JSONArray()).put("workspace_ref",ref)
            .put("view_id",workspaceWindow).put("focus_epoch",focusSequence)
            .put("config",JSONObject().put("auto_route",false))
            .put("reasoning_effort",reasoningEffort)
        if (helpLevel != "auto") extra.put("help_level",helpLevel)
        ask(extra, "请帮我讲解这里的内容。")
    }

    internal var rejectedDraft by mutableStateOf<String?>(null)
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
        if (chatWaiting && extra == null) { pendingDraft = chatDraft.takeIf { utterance == null }; replyAgent(text); return }
        pendingDraftKey = draftKey
        pendingDraft = chatDraft.takeIf { utterance == null && extra == null }
        if(mode==LearningMode.Visual&&wave!=null&&extra==null&&utterance==null&&Regex("改成|改为|调整为|调到|调为|设为").containsMatchIn(text)){
            val next=wave?.adjust(text)
            if(next==null){chatNotice="参数缺失或超出范围，试算没有变化。";return}
            wave=next
        }
        submittedDiagram=diagramReading?.takeIf{pendingDraft!=null && lineTrial==null && mode==LearningMode.Auto && chatContext==null}
        val question=submittedDiagram?.let{"$text\n\n图中参数：$it"}?:text
        if(question.length>16000){chatNotice="请缩短问题或移除图中参数";return}
        val payload = JSONObject().put("id", UUID.randomUUID().toString()).put("text", question)
            .put("engine", mode.engine).put("capability", mode.capability)
            .put("knowledge_ids", JSONArray(knowledgeIds))
        if (mode == LearningMode.Auto && extra == null)
            payload.put("config", JSONObject().put("auto_route", true))
        if (extra == null && utterance == null) {
            payload.put("view_id",workspaceWindow).put("focus_epoch",focusSequence)
            if (helpLevel != "auto") payload.put("help_level", helpLevel)
            payload.put("reasoning_effort", reasoningEffort)
            mode.method?.let { payload.put("method", it) }
            if(mode==LearningMode.Research){
                payload.put("config",JSONObject().put("research_scope",researchScope))
                    .put("reasoning_effort","high")
            }
            if(mode==LearningMode.Visual)wave?.let{
                payload.put("method_state",it.json()).put("engine","qwenpaw").put("capability","chat")
            }
            teaching?.let { session ->
                payload.put("method_state", JSONObject().put("kind", session.kind)
                    .put("session_id", session.id).put("step", session.step + 1))
            }
            if(mode!=LearningMode.Exam && mode!=LearningMode.Research && chatContext?.has("exam_ref")!=true && chatContext?.has("recording_id")!=true &&
                chatContext?.optJSONObject("workspace")?.optJSONObject("selection")==null)
                lineTrial?.let { payload.put("line_state",it) }
            quote?.let { payload.put("quoted_message_id", it.id) }
        }
        chatContext?.takeIf { extra == null && utterance == null }?.let { context ->
            context.optJSONObject("exam_ref")?.let { payload.put("exam_ref", it) }
            context.optionalText("workspace_ref")?.let { payload.put("workspace_ref", it) }
            val source = JSONObject()
            for (name in listOf("asset_id", "recording_id", "course_id", "page", "segment", "link_id"))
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
        pendingPaper=chatContext?.takeIf { it.optBoolean("_paper") && extra==null && utterance==null }
        readVersion++
        pendingTurn = payload
        messages = messages + ChatMessage("user", question, runId = payload.getString("id"), data = data)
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
                if (kind == "reply" && pendingDraft == chatDraft) chatDraft = ""
                pendingDraft = null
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

    fun playCitation(ref: Citation, onPlaying: () -> Unit = {}, onFailure: () -> Unit = { notice = "录音播放失败" }): android.media.MediaPlayer? {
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
                if (ref.milliseconds <= 0L) {it.start();onPlaying()}
                else {
                    it.setOnSeekCompleteListener { ready -> ready.start();onPlaying() }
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
    private var lessonPlanJob: Job? = null
    private var lastLessonSignature=""
    internal var weekTarget by mutableStateOf<JSONObject?>(null)
    internal var courseLesson by mutableStateOf("")
    internal var lessonSyncFailed by mutableStateOf(false)
        private set
    internal val studyZone:java.time.ZoneId
        get()=runCatching{java.time.ZoneId.of(adviceSettings?.getString("timezone"))}.getOrNull()
            ?:timetable.firstOrNull()?.studyZone()?:java.time.ZoneId.of("Asia/Shanghai")

    internal fun refreshLessonPlan(){
        if(!signedIn)return
        lessonPlanJob?.cancel()
        val identity=classes.identity
        lessonPlanJob=viewModelScope.launch {
            try {
                val rows=withContext(Dispatchers.IO) {
                    ClassSync(classes).refreshLessons()
                    classes.rows()
                }
                if(identity==classes.identity){
                    updateTimetable(rows)
                    timetableLoaded=true
                    lessonSyncFailed=false
                }
            }catch(e:CancellationException){throw e}
            catch(_:Exception){
                if(identity==classes.identity){
                    lessonSyncFailed=true
                    if(identity.isNotBlank())classes.jobs()
                }
            }
        }
    }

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
        pendingWorkspaceAction=null;openingAction=null;workspaceActions.clear();focusSequence++
        entryAdvice?.cancel()
        studyAttempts.values.forEach { it.dispose() }
        studyAttempts.clear()
        reminderRefresh?.cancel()
        reminderDirty = false
        lastReminderSignature = ""
        chatEpoch++; chatLoadJob?.cancel(); pendingTurn = null; pendingPaper=null; pendingCommand = null; pendingDraft = null; rejectedDraft = null
        lineTrial=null;lastConsumedRef=""
        conversationId = ""; readingRun = null; activeAgentRun = null; watchingRun = null; agentSubmitting = false
        chatBusy = false; chooseMode(LearningMode.Auto); researchRun = null; quote = null; chatHistoryOpen = false
        chatKnowledgeOpen=false;knowledgeIds=emptyList();knowledgeTitles=emptyList()
        chatJob?.cancel()
        chatCall?.cancel()
        preferenceJob?.cancel()
        timetableJob?.cancel()
        lessonPlanJob?.cancel()
        lessonSyncFailed=false;lastLessonSignature="";weekTarget=null;courseLesson=""
        filesJob?.cancel()
        activeUpload?.cancel()
        fileUploadJob?.cancel()
        fileUploads.forEach { stagedUpload(it.id).delete() }
        fileUploads = emptyList()
        diagramViews.clear();diagramReading=null
        scopedDrafts.clear()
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
        if (selected.size > available) {
            val skipped = selected.drop(available.coerceAtLeast(0))
            chatNotice = "每条最多 5 件。未添加最后 ${skipped.size} 件，请分次发送。"
            val cid = conversationId
            viewModelScope.launch {
                val names = withContext(Dispatchers.IO) { skipped.joinToString("、") { uri ->
                    runCatching { resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                        if (it.moveToFirst()) it.getString(0) else null
                    } }.getOrNull() ?: uri.lastPathSegment ?: "未命名文件"
                } }
                if (cid == conversationId && chatNotice.startsWith("每条最多")) chatNotice = "每条最多 5 件。未添加 $names。请分次发送。"
            }
        }
        if (available <= 0 || selected.isEmpty()) return
        val assignment = FileAssignment(chatContext?.optionalText("course_id"))
        val ids = queueUploads(resolver, selected.take(available), assignment)
        attachmentDrafts = attachmentDrafts + (draftKey to (chatAttachmentIds + ids))
    }

    internal fun restoreQuestion(message:ChatMessage) {
        if (chatBusy || chatSubmitting || chatWaiting || chatNeedsRefresh) return
        if(chatDraft.isNotBlank() || chatAttachmentIds.isNotEmpty() || quote!=null){
            chatNotice="请先处理当前草稿，再取回这条问题。";return
        }
        if (chatContext!=null) {
            chatNotice="已保留当前关联。请先移除关联，再取回原问题。";return
        }
        val original=message.data.optJSONObject("context")
        fun values(field:String)=original?.optJSONArray(field)?.let { items ->
            List(items.length()) { items.getString(it) }
        }.orEmpty()
        val collections=values("knowledge_ids")
        if (knowledgeIds.isNotEmpty() && knowledgeIds!=collections) {
            chatNotice="已保留当前学习资料。请先移除学习资料，再取回原问题。";return
        }
        chatNotice=""
        chatDraft=message.text
        knowledgeIds=collections
        knowledgeTitles=values("knowledge_titles")
        // A recovery restores the draft, without changing the account defaults.
        helpLevel=original?.optionalText("help_level")?.takeIf { it in setOf("light","medium","deep") } ?: "auto"
        reasoningEffort=if (original?.optString("reasoning_effort")=="high") "high" else "auto"
        val method=original?.optionalText("method")
        val restored=LearningMode.entries.firstOrNull { it.method!=null && it.method==method } ?: LearningMode.Auto
        val state=original?.optJSONObject("method_state")
        val resume=state?.takeIf { restored.teaching && it.optString("kind")==method }?.let {
            val session=it.getString("session_id")
            val initial=TeachingSession(requireNotNull(method),session)
            messages.fold(initial) { current,entry ->
                val record=entry.data.optJSONObject("context")?.optJSONObject("method_state")
                if (entry.role=="user" && record?.optString("session_id")==session)
                    current.recorded(session,record.optInt("step"),entry.text)
                else current
            }.recorded(session,it.optInt("step"),message.text)
        }
        chooseMode(restored,resume)
        if (restored==LearningMode.Research)
            researchScope=if (original?.optString("research_scope")=="web") "web" else "course"
        if (restored==LearningMode.Visual) wave=state?.let { WaveTrial.read(it) }
        if(original!=null && !original.optBoolean("workspace_unavailable")){
            val src=JSONObject(original.optJSONObject("source")?.toString()?:"{}")
            listOf("note_id","workspace","workspace_ref").forEach { key->if(!original.isNull(key))src.put(key,original.get(key)) }
            if(src.length()>0)chatContext=src
            original.optionalText("quoted_message_id")?.let { quotedId ->
                quote=messages.firstOrNull { it.id==quotedId } ?: ChatMessage("assistant","引用消息",id=quotedId)
            }
        } else if (original?.optBoolean("workspace_unavailable")==true) {
            chatNotice="引用的原件已不可用，取回的问题不含该关联。"
        }
        val ids=message.data.optJSONArray("files")?.objects()?.map{it.getString("id")}.orEmpty()
        attachmentDrafts=attachmentDrafts+(draftKey to ids)
        if(ids.any { key -> files.none { it.id==key } } && !filesBusy) loadFiles()
    }

    internal fun attachExisting(id: String) {
        if (!signedIn || !chatLoaded || chatBusy || chatWaiting || chatNeedsRefresh || conversationId.isBlank()) return
        if (files.none { it.id == id } || id in chatAttachmentIds) return
        if (chatAttachmentIds.size >= 5) { chatNotice = "每条最多 5 件，请先移除一件或分次发送。"; return }
        attachmentDrafts = attachmentDrafts + (draftKey to chatAttachmentIds + id)
    }

    internal fun cancelChatUpload(id: String) {
        if (id !in chatAttachmentIds) return
        val item = fileUploads.firstOrNull { it.id == id && it.state != FileUploadState.FAILED } ?: return
        activeUpload?.takeIf { it.id == id }?.cancel()
        updateFileUpload(item.copy(state = FileUploadState.FAILED, error = "已取消上传"))
    }

    internal fun removeChatAttachment(id: String) {
        cancelChatUpload(id)
        attachmentDrafts = attachmentDrafts + (draftKey to chatAttachmentIds.filterNot { it == id })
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
        updateFileUpload(failed.forRetry())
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
                val transfer = UploadTransfer(queued.id)
                activeUpload = transfer
                try {
                    val job = launch(start = kotlinx.coroutines.CoroutineStart.UNDISPATCHED) {
                        uploadOne(resolver, queued, transfer)
                    }
                    transfer.job = job
                    // Wait for staging cleanup before advancing or retrying the same ID.
                    job.join()
                } finally {
                    if (activeUpload === transfer) activeUpload = null
                }
            }
        }
    }

    private suspend fun uploadOne(resolver: ContentResolver, queued: FileUpload, transfer: UploadTransfer) {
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
            val call = uploadHttp.newCall(endpoint.newBuilder().url(url).post(body).build())
            transfer.call = call
            val file = withContext(Dispatchers.IO) {
                executeCall(call) {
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
            if (transfer.job?.isCancelled == true) {
                staged.delete()
                return
            }
            val message = when (e) {
                is SecurityException, is java.io.FileNotFoundException -> "无法读取文件，请重新选择"
                is java.net.SocketTimeoutException -> "上传超时，请检查网络后重试"
                is java.net.ConnectException, is java.net.UnknownHostException -> "无法连接服务器，请检查网络后重试"
                else -> e.localizedMessage ?: "上传失败，请重试"
            }
            updateFileUpload(item.copy(state = FileUploadState.FAILED, error = message))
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
                .put("marks",item.optJSONArray("marks_ms") ?: JSONArray(row?.offsets.orEmpty())))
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
        val req = request(path).newBuilder().method(if (!save) "GET" else if (params.has("edits")) "PATCH" else "PUT", body).build()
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

    private val workbookCalls = java.util.concurrent.ConcurrentHashMap<String, okhttp3.Call>()
    internal fun cancelWorkbook(owner: String, job: String) {
        if (owner.isNotBlank() && owner == workbookOwner) workbookCalls.remove("$owner:$job")?.cancel()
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
        params.optJSONObject("focus")?.let { value.put("focus", it) }
        if (params.has("book_id")) {
            val id = params.getString("book_id")
            require(mode == "ask" && id.matches(Regex("[A-Za-z0-9_-]{1,120}")) &&
                value.getJSONArray("images").length() == 0 && value.getJSONArray("sources").length() > 0)
            value.put("book_id", id)
        }
        val body = withContext(Dispatchers.Default) { value.toString().toRequestBody("application/json".toMediaType()) }
        if (owner != workbookOwner) throw SessionRejected()
        val req = request("workbook/ask", body)
        val call = workspaceHttp.newCall(req)
        val key = params.optString("job").takeIf { it.isNotBlank() }?.let { "$owner:$it" }
        if (key != null) workbookCalls[key] = call
        return withContext(Dispatchers.IO) {
            try { call.execute().use { response ->
                if (response.code == 401) throw SessionRejected()
                val json = response.body?.string().orEmpty()
                if (!response.isSuccessful) {
                    val message = runCatching { JSONObject(json).getString("detail") }.getOrNull()?.takeIf { it.length <= 200 }
                    throw ApiRequestRejected(message ?: "作业答疑暂时不可用，请稍后重试。", response.code)
                }
                JSONObject(json)
            } } finally { if (key != null) workbookCalls.remove(key) }
        }
    }

    internal suspend fun exportCourseAudio(courseId: String, uri: android.net.Uri, owner: String) {
        if (owner.isBlank() || owner != workbookOwner) throw SessionRejected()
        val req = request("classroom/courses/" + UUID.fromString(courseId) + "/audio.zip")
        withContext(Dispatchers.IO) {
            execute(req, uploadHttp) { body ->
                check(owner == workbookOwner && body.contentType()?.subtype == "zip")
                val out = getApplication<android.app.Application>().contentResolver.openOutputStream(uri, "wt") ?: error("无法写入文件")
                out.use { dest -> body.byteStream().use { input ->
                    val block = ByteArray(65536)
                    var written = 0L
                    while (true) {
                        val n = input.read(block)
                        if (n < 0) break
                        if (owner != workbookOwner) throw SessionRejected()
                        dest.write(block, 0, n)
                        written += n
                    }
                    check(written > 0 && (body.contentLength() < 0 || body.contentLength() == written))
                } }
            }
        }
    }

    internal suspend fun deleteCoursePreservingAudio(courseId: String, owner: String) {
        if (owner.isBlank() || owner != workbookOwner) throw SessionRejected()
        val lessons = timetable.filter { it.optString("course_id") == courseId }.map { it.getString("id") }.toSet()
        check(lessons.isNotEmpty()) { "课表已变更，请刷新后再试。" }
        withContext(Dispatchers.IO) {
            val store = RecordingStore(classes.directory(owner))
            val uploaded = store.uploadedForDeletion(lessons, Recorder.captureState.value.recordingId)
            if (owner != workbookOwner) throw SessionRejected()
            val result = apiCall("classroom/courses/${UUID.fromString(courseId)}", "DELETE") as JSONObject
            check(result.getString("deleted") == courseId)
            uploaded.forEach { store.detachArchived(it) }
        }
    }

    internal suspend fun archiveRecording(row: LocalRecording) {
        val owner = workbookOwner
        require(owner.isNotBlank() && row.state == RecordingUploadState.UPLOADED)
        val result = apiCall("classroom/recordings/${UUID.fromString(row.id)}/archive", "POST", JSONObject()) as JSONObject
        check(result.getString("archived") == row.id)
        withContext(Dispatchers.IO) {
            RecordingStore(classes.directory(owner)).detachArchived(row.id)
        }
    }

    internal suspend fun purgeArchivedRecording(row: LocalRecording) {
        val key = classes.identity
        require(key.isNotBlank() && signedIn)
        val result = apiCall("classroom/recordings/" + UUID.fromString(row.id), "DELETE", query = "confirm" to row.id) as JSONObject
        check(result.getString("deleted") == row.id)
        withContext(Dispatchers.IO) {
            RecordingStore(classes.directory(key)).detachArchived(row.id, purged = true)
        }
    }

    internal suspend fun releaseRecording(row: LocalRecording) {
        val key = classes.identity
        require(key.isNotBlank() && signedIn && row.state == RecordingUploadState.UPLOADED)
        val checked = apiCall("classroom/recordings/" + UUID.fromString(row.id) + "/verify") as JSONObject
        withContext(Dispatchers.IO) {
            check(key == classes.identity && row.size == checked.getLong("size"))
            RecordingStore(classes.directory(key)).releaseLocal(row, checked.getString("sha256"))
        }
    }

    internal suspend fun updateTimeMark(row: LocalRecording, ms: Long, remove: Boolean) {
        val key = classes.identity
        require(key.isNotBlank() && signedIn)
        if (row.state == RecordingUploadState.UPLOADED) {
            val path = "classroom/recordings/" + UUID.fromString(row.id) + "/marks"
            if (remove) apiCall("$path/$ms", "DELETE")
            else apiCall(path, "POST", JSONObject().put("offset_ms", ms))
        }
        withContext(Dispatchers.IO) {
            check(key == classes.identity)
            RecordingStore(classes.directory(key)).updateTimeMark(row, ms, remove)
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
        helpLevel = userOptions.getString("$owner.help", "auto") ?: "auto"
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
        if(intent.action==OPEN_CLASS) {
            val id=intent.data?.takeIf{it.scheme=="lesson"}?.schemeSpecificPart
            val row=Classes(this).lesson(id)
            if(row!=null && row.matchesIntent(intent)){
                adviceTarget="lesson:"+row.getString("id")
                Classes(this).manager.cancel(id,1)
            }else android.widget.Toast.makeText(this,"课次有变或已结束，请核对课表。",android.widget.Toast.LENGTH_SHORT).show()
            return
        }
        if (intent.action != ADVICE_CHANNEL) return
        adviceTarget = intent.data?.takeIf { it.scheme == "alan-reminder" }?.schemeSpecificPart.orEmpty()
    }

    override fun onStart() {
        super.onStart()
        visible = true
        client.refreshReminders()
        client.refreshLessonPlan()
    }
    override fun onStop() { visible = false; client.flushStudyEdits(); SpeechMicrophone.interrupt(); super.onStop() }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        // A quick round trip through another window must invalidate older navigation.
        if (!hasFocus && !isDestroyed) client.leaveChatView()
    }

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
