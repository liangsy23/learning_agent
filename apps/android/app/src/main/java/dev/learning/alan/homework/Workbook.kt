package dev.learning.alan.homework

import android.content.Context
import android.net.Uri
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import dev.learning.agent.ApiRequestRejected
import dev.learning.agent.Client
import dev.learning.agent.SessionRejected
import dev.learning.agent.objects
import dev.learning.agent.optionalText
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject

// Keep the editor alive when temporarily reading a source or checking another tab.
// A new signed-in session gets its own origin, IndexedDB and private material directory.
@Composable
internal fun Workbook(client: Client, visible: Boolean, openSource: (JSONObject) -> Unit, jump: JSONObject? = null, openExam:()->Unit={}, onWriting:(Boolean)->Unit={}, onExit: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val owner = client.workbookOwner
    if (owner.isBlank()) return
    val editor = remember(owner) { WorkbookHost(context, client, owner, scope) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument(), editor::picked)
    val photoDir = File(context.cacheDir,"study-photos")
    fun photoUri(file: File) = androidx.core.content.FileProvider.getUriForFile(context, context.packageName+".studyphotos", file)
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        editor.picked(editor.photo?.takeIf { ok && it.length()>0 }?.let(::photoUri))
    }
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/pdf"), editor::saved)
    var wave by remember(owner){mutableStateOf<JSONObject?>(null)}
    var dictate by remember(owner){mutableStateOf("")}
    if (visible && dictate.isNotEmpty()) dev.learning.agent.SpeechPractice(client, {dictate=""}, dictation=true, submitLabel="放入草稿") { text->
        editor.putDictation(dictate,text)
        dictate=""
    }
    SideEffect { editor.dictate={dictate=it} }
    wave?.let{ dev.learning.agent.WaveDialog(it,client){wave=null} }
    SideEffect { editor.openSource = openSource; editor.openExam=openExam; editor.onWriting=onWriting; editor.wave={wave=it} }
    LaunchedEffect(jump,visible){if(visible&&jump!=null)editor.jump(jump)}
    DisposableEffect(editor) {
        editor.pick = { pick.launch(arrayOf("application/pdf", "image/*", "application/vnd.ms-powerpoint",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/octet-stream")) }
        editor.camera = {
            photoDir.mkdirs()
            val file = File.createTempFile("workbook-", ".jpg", photoDir)
            editor.photo = file
            camera.launch(photoUri(file))
        }
        editor.export = { save.launch(it) }
        onDispose { editor.close() }
    }
    if (visible) {
        BackHandler { editor.back(onExit) }
        AndroidView(factory = { editor.open() }, modifier = Modifier.fillMaxSize())
    }
}

private class WorkbookHost(
    private val context: Context,
    private val client: Client,
    private val owner: String,
    private val scope: CoroutineScope,
) {
    private val key = MessageDigest.getInstance("SHA-256").digest(owner.toByteArray())
        .joinToString("") { "%02x".format(it) }
    private val host = "w-${key.take(48)}.appassets.androidplatform.net"
    private val entry = "https://$host/assets/index.html?embedded=1&client=android&scope=$key"
    private val materials = Materials(context, File(context.filesDir, "workbooks/$key/materials"))
    private var web: WebView? = null
    private var picking: String? = null
    private var saving: Triple<String, File, String>? = null
    private var preparing = false
    lateinit var onWriting:(Boolean)->Unit
    lateinit var openExam: ()->Unit
    lateinit var dictate: (String)->Unit
    fun putDictation(id:String,text:String){
        val script="window.bookDictated?.("+JSONObject.quote(id)+","+JSONObject.quote(text)+")"
        web?.evaluateJavascript(script,null)
    }
    lateinit var wave: (JSONObject)->Unit
    private var pendingJump:JSONObject?=null
    private var lastJump:JSONObject?=null
    private var loaded=false
    fun jump(value:JSONObject){
        if(lastJump===value)return
        if(!loaded){pendingJump=value;return}
        web?.evaluateJavascript("Assignment.open(JSON.parse("+JSONObject.quote(value.toString())+")).catch(fail)",null)
        lastJump=value
    }
    lateinit var openSource: (JSONObject) -> Unit
    lateinit var pick: () -> Unit
    lateinit var camera: () -> Unit
    var photo: File? = null
    lateinit var export: (String) -> Unit

    fun open(): WebView = web?.apply {
        // The WebView survives a visit to the course editor.
        evaluateJavascript("window.Assignment?.refreshCourses()", null)
    } ?: WebView(context).apply {
        web = this
        tag = "alan-workbook"
        settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowContentAccess = false
            allowFileAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            setGeolocationEnabled(false)
            textZoom = 100
        }
        overScrollMode = View.OVER_SCROLL_NEVER
        webViewClient = PackagedContent()
        addJavascriptInterface(Bridge(), "AlanNative")
        loadUrl(entry)
    }

    private inner class PackagedContent : WebViewClient() {
        override fun onPageFinished(view:WebView,url:String) {
            if(url==entry){loaded=true;pendingJump?.let{jump(it)};pendingJump=null}
        }
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
            fun denied() = WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", null, ByteArrayInputStream(byteArrayOf()))
            val url = request.url
            val path = url.path ?: return denied()
            if (request.method != "GET" || url.scheme != "https" || url.authority != host ||
                ".." in path || '\\' in path || '\u0000' in path ||
                (request.isForMainFrame && url.toString() != entry)) return denied()
            return try {
                val (type, stream) = when {
                    path.startsWith("/assets/") -> {
                        val mime = when (path.substringAfterLast('.')) {
                            "html" -> "text/html"
                            "js" -> "application/javascript"
                            "css" -> "text/css"
                            "woff2" -> "font/woff2"
                            "woff" -> "font/woff"
                            "ttf" -> "font/ttf"
                            else -> return denied()
                        }
                        mime to context.assets.open("workbook/" + path.removePrefix("/assets/"))
                    }
                    path.startsWith("/materials/") -> "application/octet-stream" to materials.openSlides(path.removePrefix("/materials/"))
                    path.startsWith("/pages/") -> "image/jpeg" to materials.openPreview(path.removePrefix("/pages/"))
                    else -> return denied()
                }
                val headers = mapOf(
                    "X-Content-Type-Options" to "nosniff",
                    "Cache-Control" to "no-store",
                    "Content-Security-Policy" to ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; " +
                        "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' blob: data:; " +
                        "frame-src 'none'; base-uri 'none'; form-action 'none'"),
                )
                val charset = if (type.startsWith("text/") || type == "application/javascript") "UTF-8" else null
                WebResourceResponse(type, charset, 200, "OK", headers, stream)
            } catch (_: Exception) { denied() }
        }
    }

    private suspend fun bookCourses(): JSONArray {
        val catalogue = try {
            (client.apiCall("classroom/courses") as JSONArray).objects()
        } catch (e: SessionRejected) {
            throw e
        } catch (_: IOException) {
            // The timetable and the editor's own course cache still work offline.
            emptyList()
        }
        val names = linkedMapOf<String, String>()
        for (row in catalogue) {
            val id = row.optionalText("id") ?: continue
            names[id] = row.optionalText("name") ?: continue
        }
        for (row in client.timetable) {
            val id = row.optionalText("course_id") ?: continue
            names.putIfAbsent(id, row.optionalText("course") ?: continue)
        }
        return JSONArray(names.map { (id, name) -> JSONObject().put("id", id).put("name", name) })
    }

    private inner class Bridge {
        private val main = android.os.Handler(android.os.Looper.getMainLooper())

        // A view transition is not a data request. Preserve the order of rapid
        // shelf / editor changes even while the JSON worker is busy syncing.
        @JavascriptInterface
        fun workspaceView(active: Boolean) {
            main.post { if (available()) onWriting(active) }
        }

        @JavascriptInterface
        fun call(raw: String) {
            val id = REQUEST_ID.find(raw.take(240))?.groupValues?.get(1) ?: return
            run(id) {
                if (raw.length > 14 * 1024 * 1024) throw Problem("内容过大，请减少页数或缩小选区。")
                val message = withContext(Dispatchers.Default) { JSONObject(raw) }
                val params = message.optJSONObject("params") ?: JSONObject()
                when (message.getString("method")) {
                    "settings", "config" -> JSONObject().put("enabled", true).put("connected", true).put("embedded", true)
                    "dictate" -> { dictate(params.getString("id")); JSONObject() }
                    "ask" -> client.askWorkbook(owner, params)
                    "openExam" -> { openExam(); JSONObject() }
                    "bookOpened" -> {
                        client.apiCall("workspace/continuations/book/opened","POST",JSONObject().put("id",params.getString("id")))
                        JSONObject()
                    }
                    "wave" -> { wave(params); JSONObject() }
                    "cancelAsk" -> { client.cancelWorkbook(owner, params.getString("job")); JSONObject() }
                    "bookCourses" -> bookCourses()
                    "availableSources" -> client.workbookSources()
                    "openSource" -> {
                        val source = JSONObject()
                        if (params.has("note_id")) {
                            source.put("note_id",java.util.UUID.fromString(params.getString("note_id")).toString())
                        } else if (params.has("asset_id")) {
                            val asset = java.util.UUID.fromString(params.getString("asset_id")).toString()
                            val file = client.files.firstOrNull { it.id == asset }
                                ?: throw Problem("这份资料当前不可用，请刷新课程资料。")
                            source.put("asset_id", asset).put("name", file.name).put("course_id", file.courseId)
                                .put("page", params.optInt("page", 1).coerceAtLeast(1))
                            params.optJSONObject("selection")?.let{
                                if(it.optString("kind")=="text" && it.optString("text").isNotBlank())
                                    source.put("book_excerpt",it.optString("text").take(2000))
                                if ((it.optJSONArray("rects")?.length() ?: 0)>0)
                                    source.put("workspace",JSONObject().put("selection",it).put("target",JSONObject().put("page",source.getInt("page"))))
                            }
                        } else {
                            source.put("recording_id", java.util.UUID.fromString(params.getString("recording_id")).toString())
                                .put("start_ms", params.optLong("start_ms", 0L).coerceAtLeast(0L))
                            if (params.has("segment")) source.put("segment", params.getInt("segment"))
                        }
                        openSource(source)
                        JSONObject()
                    }
                    "listBooks", "readBook", "saveBook", "listRequirements" -> client.syncWorkbook(owner, message.getString("method"), params)
                    "page" -> withContext(Dispatchers.IO) {
                        materials.page(params.getString("id"), params.optInt("page", 1), params.optInt("width", 1600))
                    }
                    "binary" -> materials.binary(params.getString("id"))
                    "pick" -> {
                        checkFree()
                        picking = id
                        try { if (params.optBoolean("camera")) camera() else pick() } catch (e: Exception) { picking = null; throw e }
                        null
                    }
                    "exportPdf" -> {
                        checkFree()
                        preparing = true
                        var file: File? = null
                        try {
                            val name = NotebookPdf.safeName(params.optString("name", "我的作业"))
                            withContext(Dispatchers.IO) { file = NotebookPdf.prepare(context.cacheDir, params.getJSONArray("pages")) }
                            if (available()) {
                                saving = Triple(id, requireNotNull(file), name)
                                try { export(name); file = null } catch (e: Exception) { saving = null; throw e }
                            }
                        } finally { preparing = false; file?.delete() }
                        null
                    }
                    else -> throw Problem("当前版本不支持此操作。")
                }
            }
        }
    }

    private fun checkFree() {
        if (picking != null || saving != null || preparing) throw Problem("请先完成正在进行的文件操作。")
    }

    private fun available() = web != null && client.signedIn && owner == client.workbookOwner

    private fun run(id: String, action: suspend () -> Any?) {
        // WebView callbacks and launchers belong to the UI thread, including
        // continuations resumed after material reads or JSON serialization.
        scope.launch(Dispatchers.Main.immediate) {
            if (!available()) return@launch
            val payload = try {
                val value = action() ?: return@launch
                withContext(Dispatchers.Default) { "true,$value" }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                val reason = when (e) {
                    is SessionRejected -> "登录已过期，请在阿蓝设置中重新登录。"
                    is ApiRequestRejected -> e.message
                    is Problem -> e.message
                    is OutOfMemoryError -> "内存不足，请减少页数或缩小选区。"
                    is java.net.SocketTimeoutException -> "服务响应超时，未自动重试。"
                    is java.net.UnknownHostException, is java.net.ConnectException -> "暂时无法连接阿蓝，作业仍保存在本机。"
                    is Exception -> "未能完成操作，请检查网络、文件和可用空间。"
                    else -> throw e
                }
                "false," + JSONObject.quote(reason)
            }
            if (available()) {
                val script = "window.alanResult && window.alanResult('$id',$payload)"
                web?.evaluateJavascript(script.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"), null)
            }
        }
    }

    fun picked(uri: Uri?) {
        val id = picking ?: return
        picking = null
        val file = photo
        photo = null
        run(id) {
            try {
                if (uri?.scheme != "content") throw Problem("已取消导入")
                withContext(Dispatchers.IO) { materials.pick(uri) }
            } finally { file?.delete() }
        }
    }

    fun saved(uri: Uri?) {
        val (id, file, name) = saving ?: return
        saving = null
        if (!available()) { file.delete(); return }
        run(id) {
            try {
                if (uri?.scheme != "content") throw Problem("已取消导出")
                withContext(Dispatchers.IO) { materials.savePdf(file, uri, name) }
            } finally { file.delete() }
        }
    }

    fun back(onExit: () -> Unit) {
        val view = web ?: return onExit()
        view.evaluateJavascript("Boolean(window.alanBack && window.alanBack())") {
            if (it != "true" && available()) onExit()
        }
    }

    fun close() {
        saving?.second?.delete()
        web?.removeJavascriptInterface("AlanNative")
        web?.destroy()
        web = null
    }

    companion object {
        private val REQUEST_ID = Regex("""\"id\"\s*:\s*\"([A-Za-z0-9_-]{1,160})\"""")
    }
}
