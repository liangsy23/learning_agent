package dev.learning.agent

import android.annotation.SuppressLint
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.webkit.WebViewClient
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.launch
import org.json.JSONObject

private const val schoolUrl = "https://webvpn.bupt.edu.cn/https-443/77726476706e69737468656265737421fae0469069327d406a468ca88d1b203b/jsxsd/framework/xsMain_bjyddx.jsp"

private class SchoolBridge(val receive: (String) -> Unit, val error: (String) -> Unit) {
    @JavascriptInterface fun receive(value: String) = receive.invoke(value)
    @JavascriptInterface fun error(value: String) = error.invoke(value)
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun SchoolImport(client: Client, close: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var view by remember { mutableStateOf<WebView?>(null) }
    var snapshot by remember { mutableStateOf<JSONObject?>(null) }
    var preview by remember { mutableStateOf<JSONObject?>(null) }
    var status by remember { mutableStateOf("在学校页面登录，进入教务首页后会自动读取课表。") }
    var busy by remember { mutableStateOf(false) }
    var collecting by remember { mutableStateOf(false) }
    val collector = remember { context.assets.open("school-collector.js").bufferedReader().use { it.readText() } }
    fun inspect(raw: String) {
        scope.launch {
            busy = true
            try {
                require(raw.length <= 8_000_000) { "课表数据过大" }
                val data = JSONObject(raw)
                preview = client.apiCall("classroom/school/preview", "POST", data) as JSONObject
                snapshot = data
                status = "请核对课程后确认导入。"
            } catch (e: Exception) { status = e.message ?: "课表读取失败，请重试" }
            finally { busy = false; collecting = false }
        }
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) scope.launch {
            try { val text = context.contentResolver.openInputStream(uri)!!.bufferedReader().use { it.readText() }; inspect(text) }
            catch (e: Exception) { status = "无法打开课表文件" }
        }
    }
    fun collect(web: WebView) {
        if (collecting || busy || preview != null) return
        if (Uri.parse(web.url ?: "").host != "webvpn.bupt.edu.cn") return
        collecting = true
        status = "正在读取各教学周，请稍候…"
        web.evaluateJavascript("$collector; learningCollectBupt().then(x=>LearningSchool.receive(JSON.stringify(x))).catch(e=>LearningSchool.error(e.message));", null)
    }
    DisposableEffect(Unit) { onDispose { view?.removeJavascriptInterface("LearningSchool"); view?.destroy() } }
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize().systemBarsPadding()) {
            Column(Modifier.fillMaxSize().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    TextButton(onClick = close) { Text("关闭") }
                    Text("导入北邮课表", style = MaterialTheme.typography.titleMedium)
                    TextButton(onClick = { filePicker.launch("application/json") }, enabled = !busy) { Text("选文件") }
                }
                Text(status, style = MaterialTheme.typography.bodySmall)
                if (busy || collecting) LinearProgressIndicator(Modifier.fillMaxWidth())
                val data = preview
                if (data != null) {
                    Button(onClick = { scope.launch {
                        busy = true
                        try {
                            val result = client.apiCall("classroom/school/import", "POST", snapshot) as JSONObject
                            status = "已导入 ${result.optInt("created")} 个课次，跳过 ${result.optInt("skipped")} 个已有课次"
                            preview = null; client.syncClasses()
                        } catch(e: Exception) { status = e.message ?: "导入失败" }
                        finally { busy = false }
                    } }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("确认导入") }
                    Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("${snapshot?.optString("term")} · ${data.optInt("count")} 个课次", style = MaterialTheme.typography.titleLarge)
                        if (!data.optBoolean("complete")) Text("此文件仅包含保存页面中可见课程的排课范围，其他课程可再次登录抓取补充。")
                        val names = data.getJSONArray("courses")
                        for (i in 0 until names.length()) Text(names.getString(i))
                        Text("时间按北京时间导入，重复导入会跳过已有课次。")
                    }

                } else {
                    TextButton(onClick = { view?.let { collect(it) } }, enabled = !busy && !collecting) { Text("已登录，重新读取课表") }
                    AndroidView(modifier = Modifier.weight(1f).fillMaxWidth(), factory = { ctx ->
                        WebView(ctx).apply {
                            view = this
                            settings.javaScriptEnabled = true
                            settings.domStorageEnabled = true
                            settings.allowFileAccess = false
                            settings.allowContentAccess = false
                            settings.setSupportMultipleWindows(false)
                            addJavascriptInterface(SchoolBridge(
                                receive = { raw -> post { if (Uri.parse(url ?: "").host == "webvpn.bupt.edu.cn") inspect(raw) } },
                                error = { error -> post { status = error.take(180); collecting = false } },
                            ), "LearningSchool")
                            webViewClient = object : WebViewClient() {
                                override fun onPageFinished(web: WebView, url: String) {
                                    if (url.contains("/jsxsd/framework/xsMain")) web.postDelayed({ collect(web) }, 2500)
                                }
                                override fun shouldOverrideUrlLoading(web: WebView, request: android.webkit.WebResourceRequest): Boolean {
                                    val uri = request.url
                                    return uri.scheme != "https" || !(uri.host == "bupt.edu.cn" || uri.host?.endsWith(".bupt.edu.cn") == true)
                                }
                            }
                            loadUrl(schoolUrl)
                        }
                    })

                }
            }
        }
    }
}
