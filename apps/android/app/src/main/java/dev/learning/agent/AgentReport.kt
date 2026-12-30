package dev.learning.agent

import android.annotation.SuppressLint
import android.content.Intent
import android.webkit.*
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.*
import org.json.JSONObject

@SuppressLint("SetJavaScriptEnabled")
@Composable internal fun AgentReport(client:Client,message:ChatMessage,conversation:String=client.conversationId,initialOpen:Boolean=false,
    openFile:((JSONObject)->Unit)?=null,returnToFollow:(()->Unit)?=null,viewingSource:Boolean=false){
    val scope=rememberCoroutineScope();val context=LocalContext.current
    var document by remember{mutableStateOf<JSONObject?>(null)}
    var error by remember{mutableStateOf("")};var painted by remember{mutableStateOf(false)}
    val save=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/markdown")){uri->
        if(uri!=null)document?.let{value->scope.launch(Dispatchers.IO){
            try{val body=value.getString("markdown")+"\n\n"+value.optJSONArray("references")?.objects().orEmpty().joinToString("\n"){"- <"+it.getString("url")+">"}
                context.contentResolver.openOutputStream(uri)?.use{it.write(body.toByteArray(Charsets.UTF_8))}
            }catch(e:Exception){withContext(Dispatchers.Main){error="报告未能保存，请重试。"}}
        }}
    }
    fun load(){scope.launch{try{error="";painted=false;document=client.apiCall("agent/conversations/${conversation}/messages/${message.id}/report") as JSONObject}catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"报告未能读取"}}}
    var scroll by rememberSaveable(message.id){mutableIntStateOf(0)}
    var wave by remember{mutableStateOf<JSONObject?>(null)}
    var revise by remember{mutableStateOf(false)}
    var shown by rememberSaveable(message.id){mutableStateOf(initialOpen)}
    LaunchedEffect(shown){if(shown&&document==null)load()}
    val close:()->Unit=returnToFollow?:{shown=false;document=null}
    if(returnToFollow==null){
        TextButton(onClick={if(shown)load()else shown=true}){Text("打开研究报告")}
        if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
    }else if(viewingSource){
        // Keep the report and scroll position while the reader owns the screen.
        LaunchedEffect(Unit){painted=false}
        return
    }else if(document==null){
        Dialog(onDismissRequest=close){
            Surface { Column(Modifier.padding(20.dp)){
                if(error.isBlank())Text("正在读取研究报告…") else {
                    Text(displayChatNotice(error),color=MaterialTheme.colorScheme.error)
                    TextButton(onClick={load()}){Text("重新读取报告")}
                }
                TextButton(onClick=close){Text("返回跟进")}
            } }
        }
    }
    val content=document?:return
    Dialog(onDismissRequest=close,properties=DialogProperties(usePlatformDefaultWidth=false,decorFitsSystemWindows=false)){
        Surface(Modifier.fillMaxSize()){Column(Modifier.fillMaxSize().padding(agentDialogPadding())){
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal=16.dp)){
                if(returnToFollow!=null)TextButton(onClick=close){Text("返回跟进")}
                Text("研究报告",Modifier.padding(vertical=12.dp))
                val origin=message.data.optJSONObject("research_origin")
                if(openFile!=null&&origin!=null)TextButton(onClick={openFile(origin)}){Text("查看依据")}
                if(returnToFollow!=null&&openFile!=null){
                    val sources=content.optJSONArray("private_materials")?.objects().orEmpty()
                    sources.forEachIndexed { index,entry -> entry.optJSONObject("source")?.let { target ->
                        TextButton(onClick={openFile(target)}){Text(if(sources.size==1)"查看依据" else "依据 ${index+1}")}
                    } }
                }
                if(WaveTrial.terms(content.optString("markdown")).isNotEmpty())TextButton(onClick={
                    wave=JSONObject().put("title",content.optString("title")).put("source",origin).put("id",message.id)
                        .put("text",content.optString("markdown")).put("back","返回报告")
                }){Text("开波形")}
                if(message.data.has("research_from")&&conversation==client.conversationId)
                    TextButton(onClick={revise=!revise}){Text(if(revise)"取消调整" else "调整范围")}
                TextButton(onClick={save.launch("阿蓝-研究报告.md")}){Text("保存")}
                if(returnToFollow==null)TextButton(onClick=close){Text("关闭")}
            }
            if(returnToFollow!=null&&error.isNotBlank())Text(displayChatNotice(error),color=MaterialTheme.colorScheme.error)
            wave?.let{WaveDialog(it,client){wave=null}}
            if(revise)ContinueResearch(client,message)
            if(message.data.optJSONArray("products")?.objects()?.any { it.optJSONObject("research_report")?.optBoolean("partial")==true }==true)
                Text("部分研究未完成，可补充资料后继续。", Modifier.padding(horizontal=16.dp,vertical=4.dp),
                    style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            AndroidView(modifier=Modifier.fillMaxWidth().weight(1f).semantics{contentDescription="研究报告";stateDescription=if(painted)"报告已排版"else"报告正在排版"},factory={ctx->
                WebView(ctx).apply{
                    setOnScrollChangeListener{_,_,top,_,_->if(painted)scroll=top}
                    settings.javaScriptEnabled=true;settings.allowFileAccess=false;settings.allowContentAccess=false;settings.blockNetworkLoads=true
                    if(ctx.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE!=0)WebView.setWebContentsDebuggingEnabled(true)
                    webViewClient=object:WebViewClient(){
                        override fun shouldInterceptRequest(view:WebView,request:WebResourceRequest):WebResourceResponse{
                            val path=request.url.path.orEmpty().removePrefix("/report/")
                            if(request.url.host!="appassets.androidplatform.net"||!request.url.path.orEmpty().startsWith("/report/")||path.contains(".."))return WebResourceResponse("text/plain","UTF-8",java.io.ByteArrayInputStream(byteArrayOf()))
                            val mime=when{path.endsWith(".js")->"text/javascript";path.endsWith(".css")->"text/css";path.endsWith(".html")->"text/html";else->"font/woff2"}
                            return WebResourceResponse(mime,"UTF-8",try{ctx.assets.open("report/$path")}catch(e:java.io.IOException){java.io.ByteArrayInputStream(byteArrayOf())})
                        }
                        override fun shouldOverrideUrlLoading(view:WebView,request:WebResourceRequest):Boolean{
                            if(request.hasGesture()&&request.isForMainFrame&&request.url.scheme=="https"&&
                                request.url.host=="appassets.androidplatform.net"&&request.url.path?.startsWith("/report/material/")==true){
                                val index=request.url.lastPathSegment?.toIntOrNull()?:return true
                                val target=content.optJSONArray("private_materials")?.optJSONObject(index)?.optJSONObject("source")?:return true
                                if(openFile!=null){scroll=view.scrollY;openFile(target)}
                                return true
                            }
                            if(request.hasGesture()&&request.url.scheme in listOf("http","https")&&request.url.host!="appassets.androidplatform.net")runCatching{ctx.startActivity(Intent(Intent.ACTION_VIEW,request.url))}
                            return true
                        }
                        override fun onPageFinished(view:WebView,url:String){
                            view.evaluateJavascript("window.alanRenderReport(JSON.parse(${JSONObject.quote(content.toString())})).then(()=>console.log('ALAN_REPORT_READY'))",null)
                        }
                    }
                    webChromeClient=object:WebChromeClient(){override fun onConsoleMessage(m:ConsoleMessage):Boolean{
                        if(m.message()=="ALAN_REPORT_READY")postVisualStateCallback(0,object:WebView.VisualStateCallback(){override fun onComplete(id:Long){scrollTo(0,scroll);painted=true}})
                        return true
                    }}
                    loadUrl("https://appassets.androidplatform.net/report/index.html")
                }
            },onRelease={it.setOnScrollChangeListener(null);it.destroy()})
        }}
    }
}

@Composable internal fun ResearchScope(value:String,change:(String)->Unit){
    Row{
        TextButton(onClick={change("course")}){Text((if(value=="course")"✓ " else "")+"只用本课资料")}
        TextButton(onClick={change("web")}){Text((if(value=="web")"✓ " else "")+"扩展联网检索")}
    }
}

@Composable internal fun ResearchProgress(data:JSONObject?){
    if(data==null)return
    var expanded by remember{mutableStateOf(false)}
    TextButton(onClick={expanded=!expanded}){
        Text(if(data.optBoolean("semester")) data.optString("status","整理课程资料") else "材料与进度 · "+data.optString("stage")+" · "+(data.optJSONArray("tools")?.length()?:0)+" 条记录")
    }
    if(expanded)ResearchProgressDetails(data)
}

@Composable internal fun ResearchProgressDetails(data:JSONObject){
        if(data.optBoolean("semester")){
            Text(data.optString("title"))
            data.optJSONArray("materials")?.let { arr -> repeat(arr.length()){Text(arr.getString(it))} }
            Text("离开后可在「跟进」查看。")
            return
        }
        val list=data.optJSONArray("tools")?.objects().orEmpty()
        Text(if(data.optString("scope")=="course")"只用本课资料" else "允许联网检索")
        Text("已选材料 · "+data.optJSONArray("materials")?.let{v->List(v.length()){v.optString(it)}.joinToString("、")}.orEmpty().ifBlank{"无"})
        Text((if(data.optString("effort")=="high")"模型请求高推理" else "沿用服务配置")+"，各阶段实际采用档位未回传。")
        for(item in list.takeLast(8))Text(item.optString("host").ifBlank{item.optString("name")}+" · "+item.optString("status"))
}

@Composable internal fun ContinueResearch(client:Client,message:ChatMessage){
    var supplement by remember(message.id){mutableStateOf("")}
    var scope by remember(message.id){mutableStateOf(message.data.optJSONObject("research_progress")?.optString("scope")?:"web")}
    ResearchScope(scope){scope=it}
    OutlinedTextField(supplement,{supplement=it.take(2000)},label={Text("补充材料与方向")})
    TextButton(enabled=client.researchRun==null&&!client.chatBusy,onClick={
        val config=JSONObject().put("background_research",true).put("research_scope",scope)
            .put("confirmed_outline",message.data.optJSONArray("research_outline_items"))
            .put("research_resume",message.runId).put("research_supplement",supplement)
        client.ask(JSONObject().put("engine","deeptutor").put("capability","deep_research")
            .put("research_from",message.data.getString("research_from")).put("config",config),
            utterance="按补充要求另做一份研究")
    }){Text("按新范围另做一份")}
}
