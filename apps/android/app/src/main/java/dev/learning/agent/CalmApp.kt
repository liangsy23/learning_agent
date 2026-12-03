package dev.learning.agent

import android.content.Intent
import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal fun JSONArray.objects() = List(length()) { getJSONObject(it) }
internal val CalmMuted = Color(0xFF858B95)
internal val CalmBlue = Color(0xFF2864D7)

@Composable
internal fun CalmGlyph(name: String, modifier: Modifier = Modifier.size(23.dp)) {
    val color = LocalContentColor.current
    Canvas(modifier) {
        val u=size.width/24;val stroke=Stroke(1.7.dp.toPx())
        fun line(x:Float,y:Float,a:Float,b:Float)=drawLine(color,Offset(x*u,y*u),Offset(a*u,b*u),stroke.width)
        when(name) {
            "plus" -> {line(12f,4f,12f,20f);line(4f,12f,20f,12f)}
            "up" -> {line(12f,20f,12f,5f);line(6f,11f,12f,5f);line(12f,5f,18f,11f)}
            "back" -> {line(14f,5f,7f,12f);line(7f,12f,14f,19f)}
            "more" -> listOf(5f,12f,19f).forEach { drawCircle(color,1.1f*u,Offset(it*u,12f*u)) }
            "search" -> {drawCircle(color,6.5f*u,Offset(10.5f*u,10.5f*u),style=stroke);line(16f,16f,21f,21f)}
            "chat" -> {drawRoundRect(color,Offset(3f*u,3f*u),Size(18f*u,16f*u),androidx.compose.ui.geometry.CornerRadius(4f*u),style=stroke);line(7f,19f,3f,22f)}
            "check" -> {drawRoundRect(color,Offset(3f*u,3f*u),Size(18f*u,18f*u),androidx.compose.ui.geometry.CornerRadius(5f*u),style=stroke);line(7f,12f,11f,16f);line(11f,16f,17f,8f)}
            "mic" -> {drawRoundRect(color,Offset(8f*u,2f*u),Size(8f*u,13f*u),androidx.compose.ui.geometry.CornerRadius(4f*u),style=stroke);line(5f,12f,5f,16f);line(5f,16f,12f,19f);line(12f,19f,19f,16f);line(19f,16f,19f,12f);line(12f,19f,12f,22f)}
            else -> {drawRoundRect(color,Offset(4f*u,3f*u),Size(15f*u,19f*u),androidx.compose.ui.geometry.CornerRadius(3f*u),style=stroke);line(8f,8f,15f,8f);line(4f,17f,19f,17f)}
        }
    }
}

@Composable internal fun CalmIcon(name:String,label:String,click:()->Unit) { IconButton(onClick=click,modifier=Modifier.semantics{contentDescription=label}) { CalmGlyph(name) } }

@Composable internal fun CalmHeader(title:String,back:(()->Unit)?=null,actions:@Composable RowScope.()->Unit={}) {
 Row(Modifier.fillMaxWidth().heightIn(min=56.dp).padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically) {
  if(back!=null) CalmIcon("back","返回",back) else Spacer(Modifier.width(8.dp))
  Text(title,Modifier.weight(1f),fontSize=20.sp,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
  actions()
 }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun CalmSignedIn(client:Client,openAdvice:Boolean,onAdviceOpened:()->Unit) {
 val context=LocalContext.current;val scope=rememberCoroutineScope();val pages=rememberSaveableStateHolder()
 var screen by rememberSaveable { mutableStateOf("chat") };var menu by remember { mutableStateOf(false) };var memory by remember { mutableStateOf(false) };var reminderSettings by remember { mutableStateOf(false) }
 var record by remember { mutableStateOf(false) };var recordDetails by remember { mutableStateOf(false) };var recordNotice by remember { mutableStateOf("") }
 var source by remember { mutableStateOf(JSONObject()) };var reader by remember { mutableStateOf(false) };var parent by remember { mutableStateOf("learn") }
 var notes by remember { mutableStateOf(emptyList<JSONObject>()) };var recent by remember { mutableStateOf<JSONObject?>(null) };var error by remember { mutableStateOf("") }
 val capture by Recorder.captureState.collectAsState();val recordings=rememberRecordingItems(client);val drafts=remember { WorkspaceDrafts() };val assignment=remember { FileAssignment() }
 val open=rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri->if(uri!=null)client.upload(context.contentResolver,uri) }
 val download=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri->if(uri!=null)client.selected?.let{client.save(context.contentResolver,uri,it)};client.selected=null }
 fun read(s:JSONObject) { source=s;parent=screen;reader=true }
 fun refresh(){client.loadFiles();client.syncClasses();scope.launch{try{notes=(client.workspace("notes") as JSONArray).objects();recent=client.apiCall("workspace/reading-state") as? JSONObject;error=""}catch(e:CancellationException){throw e}catch(e:Exception){error="部分资料暂时未能加载，请重试。"}}}
 LaunchedEffect(Unit) { refresh();if(!client.chatLoaded)client.loadChat() }
 LaunchedEffect(screen) { if(screen=="learn")refresh();if(screen=="chat"&&!client.chatLoaded)client.loadChat() }
 LaunchedEffect(openAdvice) { if(openAdvice){screen="follow";onAdviceOpened()} }
 BackHandler(!reader&&screen!="chat") { screen="chat" }
 val ime=WindowInsets.ime.getBottom(LocalDensity.current)>0
 Scaffold(containerColor=Color.White,contentWindowInsets=WindowInsets(0,0,0,0),
  topBar={if(!reader)Column{
   CalmHeader(when(screen){"learn"->"学习";"follow"->"跟进";"calendar"->"本周课表";"files"->"课程资料";"settings"->"设置";else->"学习助手"},if(screen in listOf("calendar","files","settings")){{screen="learn"}}else null) {
    if(screen=="learn")TextButton(onClick={record=true}){Text("录音",fontSize=14.sp)}
    if(screen=="chat")CalmIcon("search","搜索对话"){client.chatSearchOpen=!client.chatSearchOpen}
    CalmIcon("more","更多"){menu=true}
   }
   if(capture.phase!=CapturePhase.IDLE) Row(Modifier.fillMaxWidth().background(Color(0xFFFCF0EE)).clickable{record=true}.padding(horizontal=20.dp,vertical=8.dp),verticalAlignment=Alignment.CenterVertically){Text(when(capture.phase){CapturePhase.STARTING->"正在启动录音";CapturePhase.STOPPING->"正在保存录音";else->"● 正在录音"},color=Color(0xFFA2443F),fontSize=13.sp);Spacer(Modifier.weight(1f));Text("查看",fontSize=13.sp,color=CalmBlue)}
   if(recordNotice.isNotBlank())Text(recordNotice,fontSize=13.sp,color=MaterialTheme.colorScheme.error,modifier=Modifier.padding(horizontal=20.dp))
  }},
  bottomBar={if(!reader&&!ime&&screen in listOf("chat","learn","follow")) NavigationBar(containerColor=Color.White,tonalElevation=0.dp,windowInsets=WindowInsets(0,0,0,0),modifier=Modifier.height(68.dp)) {
   listOf(Triple("chat","chat","对话"),Triple("learn","book","学习"),Triple("follow","check","跟进")).forEach{(id,glyph,label)->NavigationBarItem(selected=screen==id,onClick={screen=id},icon={CalmGlyph(glyph,Modifier.size(22.dp))},label={Text(label,fontSize=11.sp)},colors=NavigationBarItemDefaults.colors(indicatorColor=Color.White,selectedIconColor=CalmBlue,selectedTextColor=Color(0xFF25272C),unselectedIconColor=CalmMuted,unselectedTextColor=CalmMuted))}
  }}
 ) { padding->Box(Modifier.fillMaxSize().padding(padding)) {
  if(reader) CalmReader(client,source,drafts,back={reader=false;screen=parent;refresh()},ask={s->client.chatContext=s;reader=false;screen="chat"})
  else when(screen) {
   "chat"->CalmChat(client,record={record=true},upload={open.launch(arrayOf("*/*"))})
   "learn"->pages.SaveableStateProvider("learn"){CalmLearning(client,notes,recent,error,refresh=::refresh,read=::read,calendar={screen="calendar"},record={record=true},manage={screen="files"})}
   "calendar"->WeekSchedule(client,recordings,{screen="settings"},{recordDetails=true}) { screen="files" }
   "files"->CourseFiles(client,assignment,::read) { client.selected=it;download.launch(it.name) }
   "follow"->CalmFollowups(client)
   "settings"->SettingsPage(client,{screen="chat"},capture.phase==CapturePhase.IDLE)
  }
 }}
 if(menu)ModalBottomSheet(onDismissRequest={menu=false},containerColor=Color.White){Column(Modifier.padding(horizontal=24.dp,vertical=8.dp)){
  if(screen=="learn")TextButton(onClick={menu=false;screen="calendar"}){Text("导入与管理课表")}
  TextButton(onClick={menu=false;record=true}){Text("课堂录音")}
  TextButton(onClick={menu=false;screen="files"}){Text("管理课程资料")}
  TextButton(onClick={menu=false;memory=true}){Text("关于你")}
  TextButton(onClick={menu=false;reminderSettings=true;client.loadAdvice()}){Text("提醒偏好")}
  TextButton(onClick={menu=false;screen="settings"}){Text("设置")}
  TextButton(onClick={menu=false;client.loadChat()}){Text("刷新对话")}
  Spacer(Modifier.height(16.dp))
 }}
 if(memory)LearningPreferences(client){memory=false}
 if(reminderSettings&&client.adviceSettings!=null)AdviceSettings(client.adviceSettings!!,{reminderSettings=false},client::saveAdviceSettings)
 if(record)ModalBottomSheet(onDismissRequest={record=false},containerColor=Color.White){Column(Modifier.fillMaxWidth().padding(24.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(18.dp)){
  Text("课堂录音",fontSize=22.sp,fontWeight=FontWeight.SemiBold)
  Text(capture.course?:"自动关联正在上的课，也可以先录后关联",fontSize=14.sp,color=CalmMuted)
  var elapsed by remember { mutableStateOf(0L) };LaunchedEffect(capture.phase){while(capture.phase==CapturePhase.RECORDING){elapsed=(SystemClock.elapsedRealtime()-(capture.startedAt?:SystemClock.elapsedRealtime()))/1000;delay(250)}}
  Text(String.format(Locale.ROOT,"%02d:%02d",elapsed/60,elapsed%60),fontSize=38.sp,modifier=Modifier.padding(vertical=20.dp))
  RecordingButton(capture){recordNotice=it}
  if(capture.phase==CapturePhase.RECORDING)TextButton(onClick={Recorder.markDoubt(context)}){Text("标记此刻疑点")}
  Text("结束后保存在手机，联网后上传。",fontSize=13.sp,color=CalmMuted)
  TextButton(onClick={record=false;recordDetails=true}){Text("查看已录内容")}
  if(recordNotice.isNotBlank())Text(recordNotice,color=MaterialTheme.colorScheme.error)
  if(!capture.notice.isNullOrBlank())Text(capture.notice!!,fontSize=13.sp,color=CalmMuted)
  Spacer(Modifier.height(20.dp))
 }}
 if(recordDetails)RecordingDetails(client,capture,recordings){recordDetails=false}
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable private fun CalmChat(client:Client,record:()->Unit,upload:()->Unit) {
 val list=rememberLazyListState();var query by rememberSaveable{mutableStateOf("")};var add by remember{mutableStateOf(false)};var selected by remember{mutableStateOf<String?>(null)}
 val keyboard=LocalSoftwareKeyboardController.current;val focus=LocalFocusManager.current
 val clipboard=LocalClipboardManager.current;val scope=rememberCoroutineScope()
 val following by remember { derivedStateOf { !list.canScrollBackward } }
 LaunchedEffect(client.messages.size,client.partial,client.chatBusy){if(following&&list.layoutInfo.totalItemsCount>0)list.scrollToItem(0)}
 Column(Modifier.fillMaxSize()) {
  if(client.chatSearchOpen)OutlinedTextField(query,{query=it},placeholder={Text("搜索对话…")},singleLine=true,modifier=Modifier.fillMaxWidth().padding(horizontal=16.dp,vertical=8.dp),shape=RoundedCornerShape(14.dp))
  LazyColumn(state=list,reverseLayout=true,modifier=Modifier.weight(1f).fillMaxWidth(),contentPadding=PaddingValues(horizontal=16.dp,vertical=18.dp),verticalArrangement=Arrangement.spacedBy(21.dp)) {
   if(client.chatLoaded&&client.messages.isEmpty())item{Text("今天想聊点什么？",color=CalmMuted,modifier=Modifier.fillMaxWidth().padding(top=110.dp),fontSize=17.sp)}
   if(client.chatBusy)item{if(client.partial.isNotBlank())Surface(color=Color(0xFFF5F6F7),shape=RoundedCornerShape(20.dp),modifier=Modifier.fillMaxWidth(.95f)){Box(Modifier.padding(horizontal=16.dp,vertical=14.dp)){LearningText(client.partial)}}else Text("正在思考…",fontSize=14.sp,color=CalmMuted)}
   items(client.messages.filter{query.isBlank()||it.text.contains(query,true)}.asReversed()) { message -> val mine=message.role=="user"
    Row(Modifier.fillMaxWidth(),horizontalArrangement=if(mine)Arrangement.End else Arrangement.Start) {
     Surface(color=if(mine)Color(0xFFEAF0FC)else Color(0xFFF5F6F7),shape=RoundedCornerShape(20.dp),modifier=Modifier.fillMaxWidth(if(mine).87f else .95f).pointerInput(message.text){detectTapGestures(onLongPress={selected=message.text})}) {
      SelectionContainer {Box(Modifier.padding(horizontal=16.dp,vertical=14.dp)){if(mine)Text(message.text,fontSize=17.sp,lineHeight=28.sp)else LearningText(message.text)}}
     }
    }
   }
  }
  if(!following&&client.messages.isNotEmpty())TextButton(onClick={scope.launch{list.animateScrollToItem(0)}},modifier=Modifier.align(Alignment.CenterHorizontally)){Text("到最新消息 ↓",fontSize=12.sp)}
  if(client.chatNotice.isNotBlank())Row(Modifier.padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically){Text(client.chatNotice,Modifier.weight(1f),fontSize=13.sp,color=CalmMuted);TextButton(onClick=client::loadChat){Text("重试")}}
  client.chatContext?.let{ctx->Row(Modifier.padding(horizontal=20.dp),verticalAlignment=Alignment.CenterVertically){Text(ctx.optString("note_title",ctx.optString("asset_name",ctx.optString("course","当前资料"))),Modifier.weight(1f),fontSize=12.sp,color=CalmMuted,maxLines=2);TextButton(onClick={client.chatContext=null}){Text("×")}}}
  Surface(shape=RoundedCornerShape(23.dp),border=BorderStroke(1.dp,Color(0xFFE6E8ED)),color=Color.White,modifier=Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=10.dp)) {
   Row(Modifier.padding(5.dp),verticalAlignment=Alignment.Bottom) {
    CalmIcon("plus","添加"){add=true}
    BasicTextField(value=client.chatDraft,onValueChange={if(it.length<=4000)client.chatDraft=it},textStyle=LocalTextStyle.current.copy(fontSize=16.sp,lineHeight=25.sp),maxLines=4,modifier=Modifier.weight(1f).padding(vertical=10.dp),decorationBox={inner->if(client.chatDraft.isEmpty())Text("说点什么…",color=Color(0xFF969CA5),fontSize=16.sp);inner()})
    if(client.chatBusy)TextButton(onClick=client::stopChat){Text("停止",fontSize=13.sp)}else FilledIconButton(onClick={keyboard?.hide();focus.clearFocus();query="";scope.launch{list.scrollToItem(0)};client.ask()},enabled=client.chatLoaded&&!client.chatRunning&&!client.chatNeedsRefresh&&client.chatDraft.isNotBlank(),shape=CircleShape,modifier=Modifier.padding(4.dp).size(36.dp).semantics{contentDescription="发送"},colors=IconButtonDefaults.filledIconButtonColors(containerColor=CalmBlue,disabledContainerColor=Color(0xFFF0F1F3))){CalmGlyph("up",Modifier.size(21.dp))}
   }
  }
 }
 if(add)ModalBottomSheet(onDismissRequest={add=false},containerColor=Color.White){Column(Modifier.padding(24.dp)){Text("添加",fontSize=20.sp,fontWeight=FontWeight.SemiBold);TextButton(onClick={add=false;record()}){Text("课堂录音")};TextButton(onClick={add=false;upload()}){Text("上传学习资料")};Spacer(Modifier.height(20.dp))}}
 if(selected!=null)ModalBottomSheet(onDismissRequest={selected=null},containerColor=Color.White){Column(Modifier.padding(24.dp)){TextButton(onClick={clipboard.setText(AnnotatedString(selected!!));selected=null}){Text("复制")};TextButton(onClick={selected=null}){Text("关闭")};Spacer(Modifier.height(20.dp))}}
}

@Composable private fun CalmLearning(client:Client,notes:List<JSONObject>,recent:JSONObject?,error:String,refresh:()->Unit,read:(JSONObject)->Unit,calendar:()->Unit,record:()->Unit,manage:()->Unit) {
 var course by rememberSaveable{mutableStateOf("")};var query by rememberSaveable{mutableStateOf("")};var searching by remember{mutableStateOf(false)}
 val courses=client.timetable.distinctBy{it.optString("term")+":"+it.optString("course")};val selected=courses.find{it.optString("course_id")==course};val courseName=selected?.optString("course")?:"";val groupedIds=client.timetable.filter{it.optString("term")==selected?.optString("term")&&it.optString("course")==courseName}.map{it.optString("course_id")}.toSet();val now=System.currentTimeMillis()/1000
 val next=client.timetable.filter{!it.optBoolean("cancelled")&&it.optLong("ends")>now}.minByOrNull{it.optLong("starts")}
 LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(horizontal=20.dp,vertical=10.dp)) {
  item{Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){if(course.isNotBlank())TextButton(onClick={course=""}){Text("‹ 返回")};Text(courseName,Modifier.weight(1f),fontSize=18.sp,fontWeight=FontWeight.Medium);CalmIcon("search","搜索课程与资料"){searching=!searching}}}
  if(searching)item{OutlinedTextField(query,{query=it},modifier=Modifier.fillMaxWidth(),placeholder={Text("搜索笔记或资料…")},singleLine=true)}
  if(error.isNotBlank())item{Text(error,color=CalmMuted,fontSize=13.sp);TextButton(onClick=refresh){Text("重试")}}
  if(course.isBlank()&&query.isBlank()){
   recent?.optJSONObject("source")?.let{src->item{CalmLabel("继续阅读");Surface(onClick={read(JSONObject(src.toString()))},color=Color(0xFFF5F6F8),shape=RoundedCornerShape(20.dp),modifier=Modifier.fillMaxWidth()){Column(Modifier.padding(20.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){Text(src.optString("course","上次阅读"),fontSize=13.sp,color=CalmMuted);Text(recent.optString("title","继续阅读"),fontSize=19.sp,fontWeight=FontWeight.SemiBold);Text("接着上次的位置读 ›",fontSize=13.sp,color=CalmMuted)}}}}
   item{Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){Box(Modifier.weight(1f)){CalmLabel(if(next!=null&&next.optLong("starts")<=now)"正在上课"else"下一节课")};TextButton(onClick=calendar){Text("本周课表",fontSize=13.sp)}}}
   if(next!=null)item{CalmRow(next.optString("course"),SimpleDateFormat("M月d日 HH:mm",Locale.CHINA).format(Date(next.optLong("starts")*1000))+" · "+next.optString("location")){course=next.optString("course_id")}}
   item{CalmLabel("我的课程")}
   items(courses){c->CalmRow(c.optString("course"),c.optString("term")){course=c.optString("course_id")}}
   item{TextButton(onClick={searching=true}){Text("查找全部笔记与资料")}}
  }else{
   item{Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){Box(Modifier.weight(1f)){CalmLabel("笔记")};TextButton(onClick={read(JSONObject().put("note_id","new").put("course_id",selected?.optString("course_id")).put("course",courseName))}){Text("新建")}}}
   items(notes.filter{(course.isBlank()||it.optJSONObject("source")?.optString("course_id") in groupedIds)&&(query.isBlank()||it.optString("title").contains(query,true)||it.optJSONObject("source")?.optString("course")?.contains(query,true)==true)}){n->CalmRow(n.optString("title"),n.optJSONObject("source")?.optString("course")?:"笔记"){read(JSONObject(n.optJSONObject("source")?.toString()?:"{}").put("note_id",n.optString("id")))}}
   item{Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){Box(Modifier.weight(1f)){CalmLabel("课件与资料")};TextButton(onClick=manage){Text("管理")}}}
   items(client.files.filter{(course.isBlank()||it.courseId in groupedIds)&&(query.isBlank()||it.name.contains(query,true))}){a->CalmRow(a.name,formatSize(a.size)){read(JSONObject().put("asset_id",a.id).put("name",a.name).put("course",a.course).put("page",1))}}
   item{TextButton(onClick=calendar){Text("查看课堂与录音")}}
  }
 }
}
@Composable internal fun CalmLabel(text:String){Text(text,fontSize=13.sp,color=CalmMuted,modifier=Modifier.padding(top=22.dp,bottom=12.dp))}
@Composable internal fun CalmRow(title:String,subtitle:String,click:()->Unit){Column{Row(Modifier.fillMaxWidth().clickable(onClick=click).padding(vertical=16.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)){Surface(color=Color(0xFFF3F5F9),shape=RoundedCornerShape(12.dp),modifier=Modifier.size(40.dp)){Box(contentAlignment=Alignment.Center){CalmGlyph("book",Modifier.size(21.dp))}};Column(Modifier.weight(1f)){Text(title,fontSize=17.sp,fontWeight=FontWeight.Normal,lineHeight=25.sp);if(subtitle.isNotBlank())Text(subtitle,fontSize=13.sp,color=CalmMuted,modifier=Modifier.padding(top=5.dp))};Text("›",color=CalmMuted)};HorizontalDivider(color=Color(0xFFF0F1F3))}}
