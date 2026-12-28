package dev.learning.agent

import android.annotation.SuppressLint
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONArray
import org.json.JSONObject

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun AgentVisualization(value: JSONObject) {
    val type = value.optString("render_type")
    val payload = value.optJSONObject("payload")?.opt("data")
    val title = value.optJSONObject("presentation")?.optString("title").orEmpty().ifBlank { "交互式学习图" }
    if (type !in listOf("html", "svg") || payload !is String) { Text("这项成果的预览格式尚未接入。"); return }
    var open by remember { mutableStateOf(false) }
    var painted by remember(payload) { mutableStateOf(false) }
    TextButton(onClick = { open = true }) { Text("打开交互图：$title") }
    if (!open) return
    Dialog(onDismissRequest = { open = false }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
      Surface(Modifier.fillMaxSize()) { Column(Modifier.fillMaxSize().padding(agentDialogPadding())) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
          Text(title, modifier = Modifier.weight(1f).padding(vertical = 12.dp))
          TextButton(onClick = { open = false }) { Text("关闭") }
        }
    val document = if (type == "svg") "<!doctype html><html><head><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><style>body{margin:0}svg{max-width:100%;height:auto}</style></head><body>$payload</body></html>" else payload
    AndroidView(modifier = Modifier.fillMaxWidth().weight(1f).semantics { contentDescription = title;stateDescription = if (painted) "可视化已载入" else "可视化正在载入" },factory = { context ->
        WebView(context).apply {
            if (context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
            settings.javaScriptEnabled = true
            settings.allowFileAccess = false;settings.allowContentAccess = false;settings.blockNetworkLoads = true
            setBackgroundColor(android.graphics.Color.WHITE)
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = WebResourceResponse("text/plain", "UTF-8", java.io.ByteArrayInputStream(byteArrayOf()))
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                override fun onPageFinished(view: WebView, url: String) { view.postVisualStateCallback(0,object : WebView.VisualStateCallback() { override fun onComplete(requestId: Long) { painted = true } }) }
            }
        }
    }, update = { view -> if (view.tag != document) { view.tag = document;painted = false;view.loadDataWithBaseURL("https://alan-visual.invalid/", document, "text/html", "UTF-8", null) } },onRelease = { it.destroy() })
      } }
    }
}

@Composable
internal fun AgentResearchOutline(client: Client, message: ChatMessage, outline: JSONObject) {
    val original = outline.optJSONArray("sub_topics")?.objects().orEmpty()
    val titles = remember(message.id) { mutableStateListOf(*original.map { it.optString("title") }.toTypedArray()) }
    var editing by remember { mutableStateOf(false) }
    val disabled = client.chatBusy || client.chatWaiting || client.chatSubmitting || client.chatNeedsRefresh ||
        client.researchRun != null
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("研究范围", style = MaterialTheme.typography.titleMedium)
        original.forEachIndexed { i, item ->
            if (editing) OutlinedTextField(titles[i], { titles[i] = it },label = { Text("方向 ${i+1}") },modifier = Modifier.fillMaxWidth())
            else Text("${i+1}. ${titles[i]}")
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val confirmed = JSONArray()
                original.forEachIndexed { i, item -> confirmed.put(JSONObject().put("title", titles[i]).put("overview", item.optString("overview"))) }
                val config = JSONObject(outline.optJSONObject("research_config")?.toString() ?: "{}").put("confirmed_outline", confirmed)
                config.put("background_research", true)
                client.ask(JSONObject().put("engine", "deeptutor").put("capability", "deep_research")
                    .put("knowledge_ids", JSONArray()).put("research_from", message.id).put("config", config),
                    utterance = "按这个范围开始研究")
            }, enabled = !disabled && titles.isNotEmpty() && titles.none(String::isBlank)) { Text("后台开始研究") }
            TextButton(onClick = { editing = !editing }, enabled = !disabled) { Text(if (editing) "收起编辑" else "调整范围") }
        }
    }
}
