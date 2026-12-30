package dev.learning.agent

import android.annotation.SuppressLint
import android.util.LruCache
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.JavascriptInterface
import androidx.core.view.doOnNextLayout
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject

private class MathWebView(context: android.content.Context) : WebView(context) {
    var rendererLoaded = false
    var released = false
    var generation = 0L
    var lastMeasurement: Pair<Long, Int>? = null
    var measured: ((Long, Double, Boolean) -> Unit)? = null
    var widthChanged: (() -> Unit)? = null
    override fun onSizeChanged(w:Int,h:Int,oldw:Int,oldh:Int){
        super.onSizeChanged(w,h,oldw,oldh)
        if(w!=oldw && rendererLoaded && !released)widthChanged?.invoke()
    }
}

private class MathLayoutBridge(private val view:MathWebView){
    @JavascriptInterface fun measured(generation:Long,height:Double,multiline:Boolean){
        view.post{if(!view.released && generation==view.generation)view.measured?.invoke(generation,height,multiline)}
    }
}

private data class FormulaSize(val tex: String, val inline: Boolean, val width: Int, val fontScale: Float)
private val measuredHeights = LruCache<FormulaSize, Int>(192)

@Composable
internal fun FormulaView(tex: String, inline: Boolean = false, modifier: Modifier = Modifier) {
    BoxWithConstraints(modifier.fillMaxWidth()) {
        RenderFormula(FormulaSize(tex, inline, constraints.maxWidth, LocalDensity.current.fontScale))
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun RenderFormula(size: FormulaSize) {
    val (tex, inline) = size
    val content by rememberUpdatedState(tex)
    val inlineMode by rememberUpdatedState(inline)
    var painted by remember { mutableStateOf(false) }
    var height by remember(size) { mutableIntStateOf(measuredHeights.get(size) ?: if (inline) 28 else 76) }
    val render: (MathWebView) -> Unit = { view ->
        val target = content to inlineMode
        if(!view.released){
            painted=false
            view.generation++
            view.evaluateJavascript("alanRender(${JSONObject.quote(target.first)},${target.second},${view.generation})",null)
        }
    }
    AndroidView(modifier = Modifier.fillMaxWidth().height(height.dp).semantics { contentDescription = tex; stateDescription = if (painted) "公式已排版" else "公式正在排版" }, factory = { context ->
        MathWebView(context).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            // The outer conversation owns vertical scrolling. These local
            // measured views must not flash an inner scrollbar while resizing.
            isVerticalScrollBarEnabled = false
            overScrollMode = android.view.View.OVER_SCROLL_NEVER
            settings.javaScriptEnabled = true
            settings.useWideViewPort=false
            settings.loadWithOverviewMode=false
            settings.textZoom=(100*size.fontScale).toInt()
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.blockNetworkLoads = true
            addJavascriptInterface(MathLayoutBridge(this),"AlanMath")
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
        val target=tex to inline
        view.widthChanged={if(!view.released)render(view)}
        if(view.settings.textZoom!=(100*size.fontScale).toInt())view.settings.textZoom=(100*size.fontScale).toInt()
        view.measured={generation,measurement,multiline->
            if(!view.released && view.tag==target && measurement.isFinite()){
                val wanted=measurement.toInt().coerceIn(if(inline)24 else 48,1200)
                // Wrapped inline paragraphs lose accelerated tiles in the
                // Compose scroll canvas. Single lines and display equations
                // keep their normal rendering and text scale.
                val layer=if(inline && multiline)android.view.View.LAYER_TYPE_SOFTWARE else android.view.View.LAYER_TYPE_NONE
                val layerChanged=view.layerType!=layer
                if(layerChanged)view.setLayerType(layer,null)
                if(view.lastMeasurement!=(generation to wanted) || layerChanged){
                    view.lastMeasurement=generation to wanted
                    val changed=height!=wanted
                    painted=false
                    height=wanted
                    if (size.width == view.width && size.width > 0) measuredHeights.put(size, wanted)
                    val ready={
                        if(!view.released && view.tag==target && view.generation==generation){
                            view.invalidate()
                            view.postVisualStateCallback(generation,object:WebView.VisualStateCallback(){
                                override fun onComplete(requestId:Long){if(!view.released && view.tag==target && view.generation==generation)painted=true}
                            })
                        }
                    }
                    if(changed)view.doOnNextLayout{ready()} else view.postOnAnimation{ready()}
                }
            }
        }
        if (view.tag != (tex to inline)) {
            painted = false
            view.tag = tex to inline
            if (view.rendererLoaded) render(view)
            else if (view.url == null) view.loadDataWithBaseURL("https://appassets.androidplatform.net/math/", """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="katex.min.css"><script src="katex.min.js"></script><script src="alan-render.js"></script><style>body{margin:0;padding:0;color:#25272c;font:17px/1.65 sans-serif;-webkit-text-size-adjust:none}.katex{font-size:1.06em}.katex-display>.katex{width:auto;min-width:0;white-space:normal}.katex-display .katex-html>.base{margin-block:.12em}#formula{overflow-x:auto;overflow-y:hidden;white-space:pre-wrap;overflow-wrap:anywhere}.katex-display{margin:0;padding:8px 0}code{font-family:monospace}</style></head><body><div id="formula"></div></body></html>""", "text/html", "UTF-8", null)
        }
    }, onRelease = {
        it.released = true
        it.rendererLoaded = false
        it.measured=null
        it.widthChanged=null
        it.removeJavascriptInterface("AlanMath")
        it.stopLoading()
        it.destroy()
    })
}
