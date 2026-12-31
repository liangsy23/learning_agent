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

private fun readDiagram(client:Client,key:String,view:WebView) {
    view.evaluateJavascript("window.alanView && window.alanView.read()") { raw ->
        if(raw==null || raw.length>2400 || !client.signedIn || !key.startsWith(client.conversationId+"/"))return@evaluateJavascript
        runCatching {
            val snapshot=JSONObject(raw)
            if(snapshot.optInt("version")<1)return@runCatching
            val values=snapshot.getJSONArray("values")
            val summary=(0 until minOf(values.length(),12)).mapNotNull { n ->
                val row=values.optJSONArray(n)?:return@mapNotNull null
                val name=row.optString(0)
                val shown=row.optString(2)
                if(!name.matches(Regex("[a-zA-Z0-9\\u3400-\\u9fffα-ωΩλ]{1,14}")) ||
                    !shown.matches(Regex("[-+\\d. ]{1,12}[a-zA-ZΩ°%]{0,6}")))null
                else "$name $shown"
            }.joinToString(" · ")
            if(summary.isBlank() || client.diagramViews[key]==raw)return@runCatching
            if(client.diagramViews.size>=32)client.diagramViews.remove(client.diagramViews.keys.first())
            client.diagramViews[key]=raw
            client.diagramReading=summary
            client.lineTrial=null
        }
    }
}

@SuppressLint("SetJavaScriptEnabled","ClickableViewAccessibility")
@Composable
internal fun AgentVisualization(client:Client,key:String,value: JSONObject) {
    val type = value.optString("render_type")
    val payload = value.optJSONObject("payload")?.opt("data")
    val title = value.optJSONObject("presentation")?.optString("title").orEmpty().ifBlank { "交互式学习图" }
    if (type !in listOf("html", "svg") || payload !is String) { Text("这项成果的预览格式尚未接入。"); return }
    val context=androidx.compose.ui.platform.LocalContext.current
    val document=remember(key,payload) {
        val script=context.assets.open("diagram.js").bufferedReader().use{it.readText()}
        """<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; base-uri 'none'; form-action 'none'"><meta name="viewport" content="width=device-width,initial-scale=1">$payload<script>$script</script>"""
    }
    var expanded by remember(key){mutableStateOf(false)}
    var web by remember(key){mutableStateOf<WebView?>(null)}
    fun resize(next:Boolean) {
        val current=web
        if(current==null){expanded=next;return}
        // Finish reading a slider even when the user closes immediately.
        readDiagram(client,key,current)
        current.evaluateJavascript("true"){expanded=next}
    }
    @Composable fun diagram(modifier:Modifier) {
        var painted by remember(key){mutableStateOf(false)}
        AndroidView(modifier=modifier.semantics{
            contentDescription=title
            stateDescription=if(painted)"可视化已载入" else "可视化正在载入"
        },factory={ctx->
            WebView(ctx).apply {
                web=this
                settings.javaScriptEnabled=true
                settings.domStorageEnabled=false
                settings.allowContentAccess=false;settings.allowFileAccess=false;settings.blockNetworkLoads=true
                settings.javaScriptCanOpenWindowsAutomatically=false
                settings.setSupportMultipleWindows(true)
                settings.builtInZoomControls=expanded;settings.displayZoomControls=false
                val probe=Runnable{ if(isAttachedToWindow)readDiagram(client,key,this) }
                var previousY=0f
                setOnTouchListener { v,event ->
                    when(event.actionMasked){
                        android.view.MotionEvent.ACTION_DOWN -> {
                            previousY=event.y
                            v.parent?.requestDisallowInterceptTouchEvent(true)
                        }
                        android.view.MotionEvent.ACTION_MOVE -> {
                            val delta=previousY-event.y
                            if(kotlin.math.abs(delta)>6 && !v.canScrollVertically(if(delta>0)1 else -1))
                                v.parent?.requestDisallowInterceptTouchEvent(false)
                            previousY=event.y
                        }
                        android.view.MotionEvent.ACTION_UP,android.view.MotionEvent.ACTION_CANCEL -> {
                            v.parent?.requestDisallowInterceptTouchEvent(false)
                            v.removeCallbacks(probe);v.postDelayed(probe,80)
                        }
                    }
                    false
                }
                webViewClient=object:WebViewClient(){
                    override fun shouldInterceptRequest(view:WebView,request:WebResourceRequest)=WebResourceResponse("text/plain","UTF-8",java.io.ByteArrayInputStream(byteArrayOf()))
                    override fun shouldOverrideUrlLoading(view:WebView,request:WebResourceRequest)=true
                    override fun onPageFinished(view:WebView,url:String){
                        val cached=client.diagramViews[key]
                        if(cached!=null)view.evaluateJavascript("window.alanView?.restore(JSON.parse("+JSONObject.quote(cached)+"))",null)
                        painted=true
                    }
                }
                loadDataWithBaseURL("https://alan-visual.invalid/",document,"text/html","UTF-8",null)
            }
        },onRelease={if(web===it)web=null;it.destroy()})
    }
    // Keep the expansion control outside the generated document. Its first
    // row may contain the title, a slider, or a draggable point.
    val screen = androidx.compose.ui.platform.LocalConfiguration.current
    val inlineHeight = (screen.screenHeightDp * .34f).coerceIn(212f, 390f).dp
    if(expanded){
        Spacer(Modifier.fillMaxWidth().height(inlineHeight + 44.dp))
        Dialog(onDismissRequest={resize(false)},properties=DialogProperties(usePlatformDefaultWidth=false,decorFitsSystemWindows=false)){
            Surface(Modifier.fillMaxSize()){Column(Modifier.fillMaxSize().padding(agentDialogPadding())){
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.End){
                    TextButton(onClick={web?.zoomIn()}){Text("放大")}
                    TextButton(onClick={resize(false)}){Text("关闭")}
                }
                diagram(Modifier.fillMaxWidth().weight(1f))
            }}
        }
    }else{
        Surface(Modifier.fillMaxWidth(),shape=androidx.compose.foundation.shape.RoundedCornerShape(14.dp),
            border=androidx.compose.foundation.BorderStroke(1.dp,androidx.compose.ui.graphics.Color(0xffe3e8ef))){
            Column {
                diagram(Modifier.fillMaxWidth().height(inlineHeight))
                Row(Modifier.fillMaxWidth().height(44.dp), horizontalArrangement = Arrangement.End,
                    verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    TextButton(onClick={resize(true)},modifier=Modifier.semantics{contentDescription="打开交互图"},
                        contentPadding=PaddingValues(horizontal=14.dp)) {
                        androidx.compose.foundation.Canvas(Modifier.size(14.dp)){
                            val ink=androidx.compose.ui.graphics.Color(0xff354760)
                            for(x in listOf(0f,size.width))for(y in listOf(0f,size.height)){
                                val point=androidx.compose.ui.geometry.Offset(x,y)
                                drawLine(ink,point,point.copy(x=x*.24f+size.width*.38f),1.6.dp.toPx())
                                drawLine(ink,point,point.copy(y=y*.24f+size.height*.38f),1.6.dp.toPx())
                            }
                        }
                        Spacer(Modifier.width(7.dp))
                        Text("放大查看", color=CalmMuted)
                    }
                }
            }
        }
    }
}

@Composable
internal fun ChatHtml(client:Client,file:JSONObject,close:()->Unit) {
    var document by remember(file) { mutableStateOf<String?>(null) }
    var error by remember(file) { mutableStateOf(false) }
    LaunchedEffect(file) {
        try { document=client.interactiveDocument(file.getString("id")) }
        catch(e:kotlinx.coroutines.CancellationException){throw e}
        catch(_:Exception){error=true}
    }
    if (document==null) EdgePanel(onDismissRequest=close,title={Text(file.getString("name"))},
        text={Text(if(error)"暂时无法预览，检查网络或下载原件。" else "正在读取交互文件…")},
        confirmButton={TextButton(onClick=close){Text("返回")}})
    else InteractiveDocument(file.getString("name"),document!!,"html",ready={client.actionReady(file)},close=close)
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun InteractiveDocument(title:String,payload:String,type:String,ready:()->Unit={},close:()->Unit) {
    var painted by remember(payload) { mutableStateOf(false) }
    var web by remember { mutableStateOf<WebView?>(null) }
    var generation by remember { mutableIntStateOf(0) }
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
      Surface(Modifier.fillMaxSize()) { Column(Modifier.fillMaxSize().padding(agentDialogPadding())) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
          Text(title, modifier = Modifier.weight(1f).padding(vertical = 12.dp))
          TextButton(onClick={web?.zoomIn()}){Text("放大")}
          TextButton(onClick={painted=false;generation++}){Text("复位")}
          TextButton(onClick = close) { Text("关闭") }
        }
    val document = if (type == "svg") "<!doctype html><html><head><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><style>body{margin:0}svg{max-width:100%;height:auto}</style></head><body>$payload</body></html>" else payload
    key(generation) { AndroidView(modifier = Modifier.fillMaxWidth().weight(1f).semantics { contentDescription = title;stateDescription = if (painted) "可视化已载入" else "可视化正在载入" },factory = { context ->
        WebView(context).apply {
            if (context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
            web=this
            settings.javaScriptEnabled = true
            settings.builtInZoomControls=true;settings.displayZoomControls=false
            settings.domStorageEnabled=false;settings.javaScriptCanOpenWindowsAutomatically=false
            settings.setSupportMultipleWindows(true)
            settings.allowFileAccess = false;settings.allowContentAccess = false;settings.blockNetworkLoads = true
            setBackgroundColor(android.graphics.Color.WHITE)
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = WebResourceResponse("text/plain", "UTF-8", java.io.ByteArrayInputStream(byteArrayOf()))
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                override fun onPageFinished(view: WebView, url: String) { view.postVisualStateCallback(0,object : WebView.VisualStateCallback() { override fun onComplete(requestId: Long) { painted = true;ready() } }) }
            }
        }
    }, update = { view -> if (view.tag != document) { view.tag = document;painted = false;view.loadDataWithBaseURL("https://alan-visual.invalid/",
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; base-uri 'none'; form-action 'none'">""" + document,
        "text/html", "UTF-8", null) } },onRelease = { if(web===it)web=null;it.destroy() }) }
      } }
    }
}

@Composable
internal fun AgentResearchOutline(client: Client, message: ChatMessage, outline: JSONObject) {
    val progress=outline.optJSONObject("progress")
    var sourceScope by remember(message.id){mutableStateOf(progress?.optString("scope")?:"web")}
    val original = outline.optJSONArray("sub_topics")?.objects().orEmpty()
    val titles = remember(message.id) { mutableStateListOf(*original.map { it.optString("title") }.toTypedArray()) }
    var editing by remember { mutableStateOf(false) }
    val disabled = client.chatBusy || client.chatWaiting || client.chatSubmitting || client.chatNeedsRefresh ||
        client.researchRun != null
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("研究范围", style = MaterialTheme.typography.titleMedium)
        ResearchScope(sourceScope){sourceScope=it}
        ResearchProgress(progress)
        original.forEachIndexed { i, item ->
            if (editing) OutlinedTextField(titles[i], { titles[i] = it },label = { Text("方向 ${i+1}") },modifier = Modifier.fillMaxWidth())
            else Text("${i+1}. ${titles[i]}")
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val confirmed = JSONArray()
                original.forEachIndexed { i, item -> confirmed.put(JSONObject().put("title", titles[i]).put("overview", item.optString("overview"))) }
                val config = JSONObject(outline.optJSONObject("research_config")?.toString() ?: "{}").put("confirmed_outline", confirmed)
                config.put("background_research", true).put("research_scope",sourceScope)
                client.ask(JSONObject().put("engine", "deeptutor").put("capability", "deep_research")
                    .put("knowledge_ids", JSONArray()).put("research_from", message.id).put("config", config),
                    utterance = "按这个范围开始研究")
            }, enabled = !disabled && titles.isNotEmpty() && titles.none(String::isBlank)) { Text("后台开始研究") }
            TextButton(onClick = { editing = !editing }, enabled = !disabled) { Text(if (editing) "收起编辑" else "调整范围") }
        }
    }
}
