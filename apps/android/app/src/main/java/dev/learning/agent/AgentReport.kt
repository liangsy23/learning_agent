package dev.learning.agent

import android.annotation.SuppressLint
import android.content.Intent
import android.webkit.*
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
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
@Composable internal fun AgentReport(client:Client,message:ChatMessage){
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
    TextButton(onClick={scope.launch{try{error="";painted=false;document=client.apiCall("agent/conversations/${client.conversationId}/messages/${message.id}/report") as JSONObject}catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"报告未能读取"}}}){Text("打开研究报告")}
    if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
    val content=document?:return
    Dialog(onDismissRequest={document=null},properties=DialogProperties(usePlatformDefaultWidth=false,decorFitsSystemWindows=false)){
        Surface(Modifier.fillMaxSize()){Column(Modifier.fillMaxSize().padding(agentDialogPadding())){
            Row(Modifier.fillMaxWidth().padding(horizontal=16.dp)){
                Text("研究报告",Modifier.weight(1f).padding(vertical=12.dp))
                TextButton(onClick={save.launch("阿蓝-研究报告.md")}){Text("保存")}
                TextButton(onClick={document=null}){Text("关闭")}
            }
            if(message.data.optJSONArray("products")?.objects()?.any { it.optJSONObject("research_report")?.optBoolean("partial")==true }==true)
                Text("部分研究未完成，可补充资料后继续。", Modifier.padding(horizontal=16.dp,vertical=4.dp),
                    style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            AndroidView(modifier=Modifier.fillMaxWidth().weight(1f).semantics{contentDescription="研究报告";stateDescription=if(painted)"报告已排版"else"报告正在排版"},factory={ctx->
                WebView(ctx).apply{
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
                            if(request.hasGesture()&&request.url.scheme in listOf("http","https")&&request.url.host!="appassets.androidplatform.net")runCatching{ctx.startActivity(Intent(Intent.ACTION_VIEW,request.url))}
                            return true
                        }
                        override fun onPageFinished(view:WebView,url:String){
                            view.evaluateJavascript("window.alanRenderReport(JSON.parse(${JSONObject.quote(content.toString())})).then(()=>console.log('ALAN_REPORT_READY'))",null)
                        }
                    }
                    webChromeClient=object:WebChromeClient(){override fun onConsoleMessage(m:ConsoleMessage):Boolean{
                        if(m.message()=="ALAN_REPORT_READY")postVisualStateCallback(0,object:WebView.VisualStateCallback(){override fun onComplete(id:Long){painted=true}})
                        return true
                    }}
                    loadUrl("https://appassets.androidplatform.net/report/index.html")
                }
            },onRelease={it.destroy()})
        }}
    }
}
