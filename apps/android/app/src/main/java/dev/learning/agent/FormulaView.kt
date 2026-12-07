package dev.learning.agent

import android.annotation.SuppressLint
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject

private class MathWebView(context: android.content.Context) : WebView(context) {
    var rendererLoaded = false
    var released = false
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun FormulaView(tex: String, inline: Boolean = false, modifier: Modifier = Modifier) {
    val content by rememberUpdatedState(tex)
    val inlineMode by rememberUpdatedState(inline)
    var painted by remember { mutableStateOf(false) }
    var height by remember { mutableIntStateOf(if (inline) 28 else 76) }
    val render: (MathWebView) -> Unit = { view ->
        val target = content to inlineMode
        view.evaluateJavascript("alanRender(${JSONObject.quote(target.first)},${target.second})") { value ->
            // Navigation can release this view while JavaScript is still
            // measuring. A late callback must neither touch the destroyed
            // WebView nor update a newer formula's Compose state.
            if (view.released || view.tag != target) return@evaluateJavascript
            value.toDoubleOrNull()?.toInt()?.let { measured ->
                height = measured.coerceIn(if (target.second) 24 else 48, 1200)
                view.postVisualStateCallback(0, object : WebView.VisualStateCallback() {
                    override fun onComplete(requestId: Long) { if (!view.released && view.tag == target) painted = true }
                })
            }
        }
    }
    AndroidView(modifier = modifier.fillMaxWidth().height(height.dp).semantics { contentDescription = tex; stateDescription = if (painted) "公式已排版" else "公式正在排版" }, factory = { context ->
        MathWebView(context).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            settings.javaScriptEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.blockNetworkLoads = true
            if (context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                    val name = request.url.path.orEmpty().removePrefix("/math/")
                    if (request.url.host != "appassets.androidplatform.net" || !request.url.path.orEmpty().startsWith("/math/") || name.contains(".."))
                        return WebResourceResponse("text/plain", "UTF-8", java.io.ByteArrayInputStream(byteArrayOf()))
                    val mime = when { name.endsWith(".js") -> "text/javascript"; name.endsWith(".css") -> "text/css"; else -> "font/woff2" }
                    val stream = try { context.assets.open("math/$name") } catch (_: java.io.IOException) { java.io.ByteArrayInputStream(byteArrayOf()) }
                    return WebResourceResponse(mime, "UTF-8", stream)
                }
                override fun onPageFinished(view: WebView, url: String) {
                    val math = view as MathWebView
                    if (!math.released) {
                        math.rendererLoaded = true
                        render(math)
                    }
                }
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            }
        }
    }, update = { view ->
        if (view.tag != (tex to inline)) {
            painted = false
            view.tag = tex to inline
            if (view.rendererLoaded) render(view)
            else if (view.url == null) view.loadDataWithBaseURL("https://appassets.androidplatform.net/math/", """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="katex.min.css"><script src="katex.min.js"></script><script src="alan-render.js"></script><style>body{margin:0;padding:8px 0;color:#25272c;font:17px/1.65 sans-serif}#formula{overflow-x:auto;overflow-y:hidden;white-space:pre-wrap;overflow-wrap:anywhere}.katex-display{margin:0;padding:8px 0}code{font-family:monospace}</style></head><body><div id="formula"></div></body></html>""", "text/html", "UTF-8", null)
        }
    }, onRelease = {
        it.released = true
        it.rendererLoaded = false
        it.stopLoading()
        it.destroy()
    })
}
