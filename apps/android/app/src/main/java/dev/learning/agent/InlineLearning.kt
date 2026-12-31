package dev.learning.agent

import android.annotation.SuppressLint
import android.webkit.JavascriptInterface
import android.view.MotionEvent
import android.graphics.RectF
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject

internal fun lineCaption(p:JSONObject):String {
    val l=when(val v=p.optDouble("length")){
        0.0->"0";.25->"λ/4";.5->"λ/2";.75->"3λ/4";1.0->"λ";else->"$v λ"
    }
    val x=p.optDouble("x",0.0)
    val reactive=if(x==0.0)"" else (if(x<0)" − j" else " + j")+kotlin.math.abs(x)
    return "线长 $l · 负载 "+p.optString("r")+reactive+" Ω"
}

// Only bundled code is executable. Network traffic, content URIs, file access and
// page navigation are disabled. No model text is passed to evaluateJavascript.
private class PlotBridge(val view:WebView, val change:(JSONObject)->Unit) {
    var active=true
    @JavascriptInterface fun event(value:String) {
        if(value.length>900)return
        val data=runCatching{JSONObject(value)}.getOrNull()?:return
        view.post { if(active)change(data) }
    }
}
private fun plotValues(input:JSONObject):JSONObject? {
    val p=JSONObject()
    for(k in listOf("z0","r","x","length")) {
        val v=input.optDouble(k)
        if(!v.isFinite())return null
        p.put(k,v)
    }
    return p
}

// Claim only a drag that begins on the chart or its slider. A swipe on the
// legend, input captions or surrounding card must still scroll the transcript.
private class PlotView(context:android.content.Context):WebView(context) {
    private var handles = emptyList<RectF>()
    private var viewport = 1f
    private var draggingPlot = false
    fun resize(event:JSONObject) {
        val bounds=event.optJSONArray("handles") ?: return
        viewport=event.optInt("width",1).coerceAtLeast(1).toFloat()
        handles=(0 until minOf(bounds.length(),2)).mapNotNull { i ->
            val r=bounds.optJSONArray(i) ?: return@mapNotNull null
            if(r.length()!=4) return@mapNotNull null
            RectF(r.optInt(0).toFloat(), r.optInt(1).toFloat(), r.optInt(2).toFloat(), r.optInt(3).toFloat())
        }
    }
    override fun dispatchTouchEvent(event:MotionEvent):Boolean {
        if(event.actionMasked==MotionEvent.ACTION_DOWN){
            val scale=viewport/width.coerceAtLeast(1)
            draggingPlot=handles.any{it.contains(event.x*scale,event.y*scale)}
        }
        val took=super.dispatchTouchEvent(event)
        if(draggingPlot){
            draggingPlot=took && event.actionMasked!=MotionEvent.ACTION_UP && event.actionMasked!=MotionEvent.ACTION_CANCEL
            parent?.requestDisallowInterceptTouchEvent(draggingPlot)
        }
        return took
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable internal fun InlineLinePlot(id:String,initial:JSONObject,changed:(JSONObject)->Unit){
    val first=plotValues(initial)?:return
    var current by rememberSaveable(id){mutableStateOf(first.toString())}
    var height by rememberSaveable(id){mutableIntStateOf(500)}
    val change by rememberUpdatedState(changed)
    val state by rememberUpdatedState(current)
    var bridge by remember{mutableStateOf<PlotBridge?>(null)}
    AndroidView(modifier=Modifier.fillMaxWidth().height(height.dp).semantics{contentDescription="无损传输线交互圆图"},
        factory={context->PlotView(context).apply {
            isVerticalScrollBarEnabled=false
            isHorizontalScrollBarEnabled=false
            overScrollMode=android.view.View.OVER_SCROLL_NEVER
            settings.javaScriptEnabled=true
            settings.allowContentAccess=false
            settings.allowFileAccess=false
            settings.blockNetworkLoads=true
            settings.useWideViewPort=false
            settings.loadWithOverviewMode=false
            settings.textZoom=100
            val instance=PlotBridge(this){event->
                when(event.optString("type")){
                    "line-size" -> {resize(event);height=(event.optInt("height")+3).coerceIn(220,830)}
                    "line-change" -> event.optJSONObject("state")?.let { raw ->
                        plotValues(raw)?.let { p ->
                            current=p.toString()
                            change(p.put("message_id",id))
                        }
                    }
                }
            }
            bridge=instance
            addJavascriptInterface(instance,"AlanPlot")
            webViewClient=object:WebViewClient(){
                override fun shouldOverrideUrlLoading(view:WebView,request:WebResourceRequest)=true
                override fun onPageFinished(view:WebView,url:String){
                    val p=plotValues(JSONObject(state))?:first
                    view.evaluateJavascript("init($first);setValues($p);draw(false);height()",null)
                }
            }
            val markup=context.assets.open("line-explorer.html").bufferedReader().use {it.readText()}
            loadDataWithBaseURL("https://appassets.androidplatform.net/plot/",markup,"text/html","UTF-8",null)
        }}, onRelease={view->
            bridge?.active=false
            view.removeJavascriptInterface("AlanPlot")
            view.destroy()
        })
}

@OptIn(ExperimentalLayoutApi::class)
@Composable internal fun ExamInConversation(client:Client,message:ChatMessage,card:JSONObject,open:(String,Boolean)->Unit) {
    val state=card.optString("state")
    val ready=state=="ready"
    val canPlan=!client.chatBusy && !client.chatWaiting && !client.chatNeedsRefresh
    fun fill(text:String){
        if(text.isNotEmpty()&&!client.extendDraft(text))return
        if(client.mode!=LearningMode.Exam)client.chooseMode(LearningMode.Exam)
        if(state!="clarify" || client.messages.lastOrNull()?.id!=message.id)client.quote=message
    }
    if(state=="replaced")return
    if(state=="clarify"){
        val choices=card.optJSONArray("choices")?:return
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            repeat(choices.length()){index->
                val option=choices.getString(index)
                OutlinedButton(onClick={fill(option)},enabled=canPlan,contentPadding=PaddingValues(horizontal=14.dp)){
                    Text(option)
                }
            }
        }
    }else if(card.optionalText("id")==null || state=="unavailable"){
        Text("这份试卷已不在作业本中。",color=CalmMuted)
    }else{
        Surface(color=Color(0xfff4f7fc),shape=RoundedCornerShape(16.dp),modifier=Modifier.fillMaxWidth()){
            Column(Modifier.padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
                Text(card.optionalText("title")?:card.optString("requirements"),fontSize=17.sp,lineHeight=25.sp,fontWeight=androidx.compose.ui.text.font.FontWeight.SemiBold)
                Text((card.optionalText("material_name")?:"模拟考试")+" · "+card.optInt("question_count")+" 题 · "+card.optInt("minutes")+" 分钟",color=CalmMuted,fontSize=14.sp)
                if(state=="active" && card.optLong("ends_at")>0){
                    val received=remember(card){android.os.SystemClock.elapsedRealtime()}
                    var seconds by remember(card){mutableLongStateOf((card.optLong("ends_at")-card.optLong("server_now")).coerceAtLeast(0L))}
                    LaunchedEffect(card){
                        while(seconds>0){
                            kotlinx.coroutines.delay(1000)
                            seconds=(card.optLong("ends_at")-card.optLong("server_now")-
                                (android.os.SystemClock.elapsedRealtime()-received)/1000).coerceAtLeast(0L)
                        }
                    }
                    Text(if(seconds>0)String.format(java.util.Locale.ROOT,"剩余 %02d:%02d",seconds/60,seconds%60) else "作答时间已到",color=CalmBlue)
                }
                if(ready&&card.optionalText("title")!=null){
                    var expanded by remember(message.id){mutableStateOf(false)}
                    TextButton(onClick={expanded=!expanded},contentPadding=PaddingValues(0.dp)){Text(if(expanded)"收起出题要求" else "查看出题要求",color=CalmMuted)}
                    if(expanded)Text(card.optString("requirements"),fontSize=15.sp,lineHeight=22.sp)
                }
                FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    Button(enabled=!ready||canPlan,onClick={open(card.getString("id"),ready)},colors=ButtonDefaults.buttonColors(containerColor=CalmBlue)){
                        Text(when(state){"ready"->"开始考试";"graded"->"查看批改";"active"->"继续作答";else->"查看试卷"})
                    }
                    if(ready)TextButton(onClick={fill(card.optString("requirements"))},enabled=canPlan){Text("修改要求")}
                }
            }
        }
    }
}

private val helpChoices=listOf("auto" to "自动 · 根据这次问题决定","light" to "轻度 · 只给方向","medium" to "中度 · 帮我推一步","deep" to "深度 · 完整讲解")
private val tips=mapOf(
    LearningMode.Auto to "直接提问，由阿蓝判断",
    LearningMode.Socratic to "每次问一步，跟着你的回答走",
    LearningMode.Feynman to "先讲给阿蓝听，再一起查漏",
    LearningMode.Exam to "说说想怎么考，准备好再计时",
    LearningMode.Visual to "用交互图理解变化",
    LearningMode.Solve to "分析一道具体的题",
    LearningMode.Guide to "逐步学习一个知识点",
    LearningMode.Practice to "用一道练习检验理解",
    LearningMode.Research to "查资料并整理成报告"
)

@Composable private fun PickOption(title:String,selected:Boolean,tip:String="",select:()->Unit){
    Row(Modifier.fillMaxWidth().clickable(onClick=select).padding(horizontal=18.dp,vertical=10.dp),
        verticalAlignment=Alignment.CenterVertically){
        Column(Modifier.weight(1f)){
            Text(title,color=if(selected)CalmBlue else Color(0xff182b43),fontSize=16.sp)
            if(tip.isNotEmpty())Text(tip,color=CalmMuted,fontSize=13.sp)
        }
        if(selected)CompositionLocalProvider(LocalContentColor provides CalmBlue){CalmGlyph("check",Modifier.size(18.dp))}
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun RowScope.PromptOptions(client:Client, compact:Boolean, iconsOnly:Boolean) {
    var menu by remember{mutableStateOf("")}
    val chosen=client.mode!=LearningMode.Auto
    val help=client.helpLevel
    val deep=client.reasoningEffort=="high"
    @Composable fun Option(label:String,icon:String,description:String,selected:Boolean,onClick:()->Unit){
        TextButton(onClick=onClick,contentPadding=PaddingValues(horizontal=5.dp),
            modifier=Modifier.defaultMinSize(minWidth=48.dp).then(if (compact) Modifier.weight(1f,fill=false) else Modifier).semantics{contentDescription=description},
            colors=ButtonDefaults.textButtonColors(contentColor=if(selected)CalmBlue else Color(0xff495e78))){
            CalmGlyph(icon,Modifier.size(16.dp))
            if (!iconsOnly) {
                Spacer(Modifier.width(4.dp))
                Text(label,fontSize=13.sp,overflow=TextOverflow.Ellipsis,maxLines=1)
            }
        }
    }
    val label=when(client.mode){LearningMode.Auto->"学习方式";LearningMode.Socratic->"引导";LearningMode.Visual->"可视化";else->client.mode.label}
    Option(if(compact && label.length>2) (if(chosen) label.take(2) else "方式") else label,"book","学习方式 · "+client.mode.label,chosen){menu="methods"}
    Option(when(help){"light"->"轻度";"medium"->"中度";"deep"->"深度";else->if(deep)"深思" else "帮助"},
        "settings","帮助与思考",help!="auto"||deep){menu="help"}
    val choices:@Composable ()->Unit={
        if(menu=="methods"){
            for((mode,tip) in tips)PickOption(mode.label,mode==client.mode,tip){
                if(mode!=client.mode)client.chooseMode(mode)
                menu=""
            }
        } else {
            Text("希望阿蓝帮到哪一步",fontWeight=FontWeight.SemiBold,modifier=Modifier.padding(16.dp))
            for((id,title) in helpChoices)PickOption(title,id==help){client.changeHelp(level=id)}
            Text("思考程度",fontWeight=FontWeight.SemiBold,modifier=Modifier.padding(16.dp))
            PickOption("自动思考",!deep){client.changeHelp(effort="auto")}
            PickOption("深度思考",deep){client.changeHelp(effort="high")}
            TextButton(onClick={menu=""},modifier=Modifier.fillMaxWidth()){Text("完成")}
        }
    }
    if(LocalConfiguration.current.screenWidthDp<600){
        if(menu.isNotEmpty())ModalBottomSheet(onDismissRequest={menu=""},containerColor=Color.White,
            sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true)){
            Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding()){choices()}
        }
    }else DropdownMenu(expanded=menu.isNotEmpty(),onDismissRequest={menu=""},modifier=Modifier.width(284.dp)){choices()}
}
