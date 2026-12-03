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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun FormulaView(tex: String) {
    var height by remember(tex) { mutableIntStateOf(76) }
    AndroidView(modifier = Modifier.fillMaxWidth().height(height.dp), factory = { context ->
        WebView(context).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            settings.javaScriptEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.blockNetworkLoads = true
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
                    view.evaluateJavascript("katex.render(${JSONObject.quote(tex)},document.getElementById('formula'),{displayMode:true,throwOnError:false,trust:false});Math.ceil(document.body.scrollHeight)") { value ->
                        value.toDoubleOrNull()?.toInt()?.let { height = it.coerceIn(48, 400) }
                    }
                }
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            }
        }
    }, update = { view ->
        if (view.tag != tex) {
            view.tag = tex
            view.loadDataWithBaseURL("https://appassets.androidplatform.net/math/", """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="katex.min.css"><script src="katex.min.js"></script><style>body{margin:0;padding:8px 0;color:#1e2a24;font-size:17px}#formula{overflow-x:auto;overflow-y:hidden}.katex-display{margin:0;padding:8px 0}</style></head><body><div id="formula"></div></body></html>""", "text/html", "UTF-8", null)
        }
    }, onRelease = { it.destroy() })
}
