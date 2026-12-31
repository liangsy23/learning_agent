package dev.learning.agent

import dev.learning.alan.homework.Workbook
import androidx.compose.ui.platform.LocalConfiguration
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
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
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal fun JSONArray.objects() = List(length()) { getJSONObject(it) }
internal val CalmMuted = Color(0xFF626D7E)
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
            "download" -> {line(12f,3f,12f,15f);line(6f,10f,12f,16f);line(12f,16f,18f,10f);line(4f,20f,20f,20f)}
            "down" -> {line(12f,4f,12f,19f);line(6f,13f,12f,19f);line(12f,19f,18f,13f)}
            "close" -> {line(7f,7f,17f,17f);line(7f,17f,17f,7f)}
            "stop" -> drawRoundRect(color,Offset(6f*u,6f*u),Size(12f*u,12f*u),androidx.compose.ui.geometry.CornerRadius(2f*u))
            "back" -> {line(14f,5f,7f,12f);line(7f,12f,14f,19f)}
            "forward" -> {line(9f,5f,16f,12f);line(16f,12f,9f,19f)}
            "chevron-down" -> {line(6f,9f,12f,15f);line(12f,15f,18f,9f)}
            "refresh" -> {drawArc(color,35f,285f,false,Offset(4f*u,4f*u),Size(16f*u,16f*u),style=stroke);line(20f,4f,20f,10f);line(14f,10f,20f,10f)}
            "more" -> listOf(5f,12f,19f).forEach { drawCircle(color,1.1f*u,Offset(it*u,12f*u)) }
            "search" -> {drawCircle(color,6.5f*u,Offset(10.5f*u,10.5f*u),style=stroke);line(16f,16f,21f,21f)}
            "chat" -> {drawRoundRect(color,Offset(3f*u,3f*u),Size(18f*u,16f*u),androidx.compose.ui.geometry.CornerRadius(4f*u),style=stroke);line(7f,19f,3f,22f)}
            "check" -> {drawRoundRect(color,Offset(3f*u,3f*u),Size(18f*u,18f*u),androidx.compose.ui.geometry.CornerRadius(5f*u),style=stroke);line(7f,12f,11f,16f);line(11f,16f,17f,8f)}
            "file" -> {drawRoundRect(color,Offset(5f*u,3f*u),Size(14f*u,18f*u),androidx.compose.ui.geometry.CornerRadius(2f*u),style=stroke);line(8f,9f,16f,9f);line(8f,13f,16f,13f);line(8f,17f,13f,17f)}
            "calendar" -> {drawRoundRect(color,Offset(3f*u,5f*u),Size(18f*u,16f*u),androidx.compose.ui.geometry.CornerRadius(3f*u),style=stroke);line(8f,3f,8f,7f);line(16f,3f,16f,7f);line(3f,10f,21f,10f)}
            "settings" -> {for(i in 0..2){val y=6f+6f*i;val x=if(i==1)16f else 8f;line(3f,y,x-2f,y);line(x+2f,y,21f,y);drawCircle(color,2f*u,Offset(x*u,y*u),style=stroke)}}
            "user" -> {drawCircle(color,4f*u,Offset(12f*u,7f*u),style=stroke);drawArc(color,180f,180f,false,Offset(4f*u,14f*u),Size(16f*u,12f*u),style=stroke)}
            "book" -> {for(x in listOf(2f,12f)){line(x,4f,x,20f);line(x,4f,x+10f,4f);line(x,20f,x+10f,20f)};line(22f,4f,22f,20f)}
            "camera" -> {line(2f,7f,8f,7f);line(8f,7f,10f,4f);line(10f,4f,14f,4f);line(14f,4f,16f,7f);line(16f,7f,22f,7f);line(22f,7f,22f,20f);line(22f,20f,2f,20f);line(2f,20f,2f,7f);drawCircle(color,4f*u,Offset(12f*u,13f*u),style=stroke)}
 "pin" -> {drawArc(color,150f,240f,false,Offset(5f*u,2f*u),Size(14f*u,14f*u),style=stroke);line(6f,12.5f,12f,22f);line(18f,12.5f,12f,22f);drawCircle(color,2f*u,Offset(12f*u,9f*u),style=stroke)}
            "copy" -> {for(i in listOf(3,8))drawRoundRect(color,Offset(i*u,i*u),Size(12f*u,12f*u),androidx.compose.ui.geometry.CornerRadius(2f*u),style=stroke)}
            "edit" -> {line(3f,5f,11f,5f);line(3f,5f,3f,21f);line(3f,21f,19f,21f);line(19f,21f,19f,13f);line(9f,15f,20f,4f);line(9f,15f,13f,14f)}
            "mic" -> {drawRoundRect(color,Offset(8f*u,2f*u),Size(8f*u,13f*u),androidx.compose.ui.geometry.CornerRadius(4f*u),style=stroke);line(5f,12f,5f,16f);line(5f,16f,12f,19f);line(12f,19f,19f,16f);line(19f,16f,19f,12f);line(12f,19f,12f,22f)}
            "history" -> {drawArc(color,199f,302f,false,Offset(4f*u,4f*u),Size(16f*u,16f*u),style=stroke);line(3f,4f,3f,10f);line(3f,10f,9f,10f);line(12f,7f,12f,12f);line(12f,12f,16f,14f)}
            "bell" -> {drawArc(color,180f,180f,false,Offset(6f*u,4f*u),Size(12f*u,11f*u),style=stroke);line(6f,9f,5f,15f);line(18f,9f,19f,15f);line(5f,15f,3f,17f);line(19f,15f,21f,17f);line(3f,17f,21f,17f);line(10f,20f,14f,20f)}
            "audio" -> listOf(3f,7f,10f,5f,2f).forEachIndexed { i,h -> val x=4f+4f*i;line(x,12f-h,x,12f+h) }
            else -> {drawRoundRect(color,Offset(4f*u,3f*u),Size(15f*u,19f*u),androidx.compose.ui.geometry.CornerRadius(3f*u),style=stroke);line(8f,8f,15f,8f);line(4f,17f,19f,17f)}
        }
    }
}

@Composable internal fun CalmIcon(name:String,label:String,click:()->Unit) { IconButton(onClick=click,modifier=Modifier.semantics{contentDescription=label}) { CalmGlyph(name) } }

@Composable internal fun CalmHeader(title:String,back:(()->Unit)?=null,returnLabel:String?=null,actions:@Composable RowScope.()->Unit={}) {
 Row(Modifier.fillMaxWidth().heightIn(min=56.dp).padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically) {
  if(back!=null&&returnLabel!=null) {
    TextButton(onClick=back,modifier=Modifier.semantics{contentDescription="返回"},contentPadding=PaddingValues(horizontal=5.dp)) {
       CalmGlyph("back",Modifier.size(18.dp))
       Text("返回$returnLabel",fontSize=13.sp,maxLines=1)
    }
    Spacer(Modifier.width(4.dp))
  } else if(back!=null) CalmIcon("back","返回",back) else Spacer(Modifier.width(8.dp))
  Text(title,Modifier.weight(1f),fontSize=20.sp,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
  actions()
 }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun CalmSignedIn(client:Client,adviceTarget:String?,onAdviceOpened:()->Unit) {
 val context=LocalContext.current;val scope=rememberCoroutineScope();val pages=rememberSaveableStateHolder()
 var learningSearch by rememberSaveable { mutableStateOf(false) };var learningQuery by rememberSaveable { mutableStateOf("") };var learningSubpage by rememberSaveable { mutableStateOf(false) }
 var screen by rememberSaveable { mutableStateOf("chat") };var menu by remember { mutableStateOf(false) };var memory by remember { mutableStateOf(false) };var reminderSettings by remember { mutableStateOf(false) }
 var review by remember { mutableStateOf<ReviewStart?>(null) }
 var returnToReview by remember { mutableStateOf<ReviewStart?>(null) }
 var record by remember { mutableStateOf(false) };var recordDetails by rememberSaveable { mutableStateOf(false) };var recordNotice by remember { mutableStateOf("") }
 var showCourses by rememberSaveable {mutableStateOf(false)}
 var quickWeek by rememberSaveable { mutableStateOf(false) }
 var recordCourse by rememberSaveable { mutableStateOf<String?>(null) }
 var sourceMessage by remember { mutableStateOf<JSONObject?>(null) }
 var sourceAudio by remember { mutableStateOf<JSONObject?>(null) }
 var source by rememberSaveable(stateSaver=androidx.compose.runtime.saveable.Saver<JSONObject,String>(save={it.toString()},restore={JSONObject(it)})) { mutableStateOf(JSONObject()) }
 var companion by rememberSaveable { mutableStateOf(false) }
 var trail by rememberSaveable { mutableStateOf(listOf<String>()) }
 val readerStates=rememberSaveableStateHolder()
 var reader by rememberSaveable { mutableStateOf(false) }
 var parent by rememberSaveable { mutableStateOf("learn") }
 var resumeReader by rememberSaveable { mutableStateOf<String?>(null) }
 var practiceRecommendation by rememberSaveable { mutableStateOf("") }
 var practiceConversation by rememberSaveable { mutableStateOf("") }
 var practiceRun by rememberSaveable { mutableStateOf("") }
 var showStudy by remember { mutableStateOf(false) }
 var requestedGoal by rememberSaveable { mutableStateOf<String?>(null) }
 var notes by remember { mutableStateOf(emptyList<JSONObject>()) };var recent by remember { mutableStateOf<JSONObject?>(null) };var error by remember { mutableStateOf("") }
 val capture by Recorder.captureState.collectAsState();val recordings=rememberRecordingItems(client);val drafts=remember { WorkspaceDrafts() }
 var assignedCourse by rememberSaveable { mutableStateOf<String?>(null) }
 var assignedLesson by rememberSaveable { mutableStateOf<String?>(null) }
 val assignment=FileAssignment(assignedCourse,assignedLesson)
 var fromSearch by rememberSaveable { mutableStateOf(false) }
 var writing by remember { mutableStateOf(false) }
 var followHistory by rememberSaveable {mutableStateOf(false)}
 var addingTask by rememberSaveable { mutableStateOf(false) }
 var menuPage by rememberSaveable { mutableStateOf("") }
 var bookJump by remember { mutableStateOf<JSONObject?>(null) }
 var bookOrigin by rememberSaveable { mutableStateOf("") }
 var backToNotes by rememberSaveable { mutableStateOf(false) }
 var examReturnY by rememberSaveable { mutableIntStateOf(0) }
 var examReturnIndex by rememberSaveable {mutableIntStateOf(0)}
 var examFocus by remember {mutableStateOf("")}
 var examId by rememberSaveable { mutableStateOf<String?>(null) }
 var followReport by rememberSaveable { mutableStateOf<Pair<String,String>?>(null) }
 LaunchedEffect(screen){if(screen!="follow"){addingTask=false;followReport=null;followHistory=false}}
 var startPaper by rememberSaveable { mutableStateOf(false) }
 var secondaryTrail by rememberSaveable { mutableStateOf(listOf<String>()) }
 fun navigate(target:String){if(screen!=target){secondaryTrail=secondaryTrail+screen;screen=target}}
 fun back(){screen=secondaryTrail.lastOrNull()?:"learn";secondaryTrail=secondaryTrail.dropLast(1)}
 fun files(target:FileAssignment){assignedCourse=target.courseId;assignedLesson=target.lessonId;navigate("files")}
 var pendingMessage by rememberSaveable { mutableStateOf("") }
 var searchOrigin by rememberSaveable { mutableStateOf("learn") }
 fun closeReadingChat(){
   companion=false
   examFocus=""
   if(client.chatContext?.optBoolean("_paper")==true||client.chatContext?.has("exam_ref")==true)client.chatContext=null
 }
 fun returnFromBook(){
   val previous=bookOrigin
   bookOrigin=""
   source=JSONObject(previous)
   reader=true
   if(backToNotes)menuPage="notes"
   backToNotes=false
   if(secondaryTrail.isNotEmpty())back() else screen=parent
 }
 fun home(target:String){
   bookOrigin=""
   backToNotes=false
   if(reader||examFocus.isNotEmpty())closeReadingChat()
   sourceAudio=null;sourceMessage=null;companion=false;reader=false;trail=emptyList();fromSearch=false;learningSearch=false;learningQuery="";secondaryTrail=emptyList();screen=target}
 fun planExam(){
   client.chooseMode(LearningMode.Exam)
   home("chat")
 }
 fun enterPaper(id:String,start:Boolean){
   if(reader){resumeReader=source.toString();home("chat")}
   if(examFocus.isNotEmpty())closeReadingChat()
   examReturnY=0;examReturnIndex=0;examId=id;startPaper=start;navigate("exams")
 }
 fun searchAll(){fromSearch=false;searchOrigin=screen;learningSearch=true;learningQuery="";screen="learn"}
 var photoName by rememberSaveable { mutableStateOf("") }
 val photoDir=java.io.File(context.cacheDir,"study-photos")
 fun photoUri(file:java.io.File)=androidx.core.content.FileProvider.getUriForFile(context,context.packageName+".studyphotos",file)
 val camera=rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()){ok->
    val file=java.io.File(photoDir,photoName)
    if(file.isFile && ok && file.length()>0)client.attachToChat(context.contentResolver,listOf(photoUri(file)))
    else if(file.isFile)file.delete()
    photoName=""
 }
 fun takePhoto(){
    try{
        photoDir.mkdirs()
        photoDir.listFiles()?.filter{it.isFile&&it.lastModified()<System.currentTimeMillis()-86400000L}?.forEach{it.delete()}
        val file=java.io.File.createTempFile("question-", ".jpg",photoDir)
        photoName=file.name
        camera.launch(photoUri(file))
    }catch(_:Exception){
        android.widget.Toast.makeText(context,"无法打开相机，请用加号选择已有图片",android.widget.Toast.LENGTH_LONG).show()
    }
 }
 val open=rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris->client.attachToChat(context.contentResolver,uris) }
 val download=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri->if(uri!=null)client.selected?.let{client.save(context.contentResolver,uri,it)};client.selected=null }
 fun openStudy(s: JSONObject) {
  val id = s.optionalText("attachment_id")
  if (id != null && s.optionalText("note_id") == null) {
   val file = Asset(id, s.optionalText("attachment_name") ?: "学习材料", 0L)
   client.selected = file
   download.launch(file.name)
   return
  }
  val file = client.files.firstOrNull { it.id == s.optionalText("asset_id") }
  if (file != null && s.optionalText("note_id") == null) {
   if (s.optionalText("name") == null) s.put("name", file.name)
   if (s.optionalText("course_id") == null) s.put("course_id", file.courseId)
  }
  if(reader && source.toString()!=s.toString()) {
    val previous=JSONObject(source.toString())
    if(companion) previous.put("_backToChat",true)
    trail=trail+previous.toString()
  }
   closeReadingChat();source=s
  reader=true
 }
 fun read(s:JSONObject) {
   if(s.optionalText("message_id")!=null&&s.optionalText("conversation_id")!=null){
     sourceMessage=s;return
   }
   if ((reader || screen=="learn" && learningSearch || screen=="follow" || screen=="chat" && s.optBoolean("preview")) &&
       s.optionalText("recording_id")!=null && s.has("start_ms") &&
       s.optionalText("note_id")==null && s.optionalText("book_id")==null && !s.has("_action")) {
       sourceAudio=JSONObject(s.toString()).put("_fromReader",reader)
       return
   }
   val book=s.optionalText("book_id")
   if(book!=null){
      reader=false;companion=false;
      fromSearch=learningSearch
      bookJump=JSONObject(s.toString()).put("id",book).put("pageId",s.optionalText("pageId")?:s.optionalText("page_id"))
      if (fromSearch)screen="workbook" else navigate("workbook")
   } else {if(!reader)parent=screen;openStudy(s)}
 }
 fun returnSearch(){fromSearch=false;screen="learn";learningSearch=true}
 var noteFailure by remember { mutableStateOf(false) }
 fun refresh(){
   client.loadFiles();client.syncClasses()
   scope.launch{
    try {recent=client.apiCall("workspace/reading-state", query="history" to "true") as? JSONObject;error=""}
    catch(e:CancellationException){throw e}
    catch(e:Exception){error="阅读进度暂时无法刷新，稍后可重试。"}
   }
   scope.launch{
    try {notes=(client.workspace("notes") as JSONArray).objects();noteFailure=false}
    catch(e:CancellationException){throw e}
    catch(e:Exception){noteFailure=true}
   }
 }
 LaunchedEffect(screen) { if(screen=="learn")refresh() }
 val state by LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
 androidx.activity.compose.ReportDrawnWhen {
  screen!="chat" || client.chatLoaded || client.chatNotice.isNotBlank()
 }
 LaunchedEffect(screen,reader,companion,state) {
  if(((screen=="chat"&&!reader)||companion)&&state==Lifecycle.State.RESUMED)while(true){
   client.refreshIdleChat()
   delay(if (client.researchRun != null) 4000 else 10000)
  }
 }
 LaunchedEffect(adviceTarget) {
  if(adviceTarget!=null){
   reader=false
   if(adviceTarget.startsWith("lesson:")){
     client.weekTarget=null;client.courseLesson=adviceTarget.removePrefix("lesson:");quickWeek=false;home("learn")
   } else if(adviceTarget.isEmpty())navigate("advice") else {requestedGoal=adviceTarget;home("follow")}
   onAdviceOpened()
  }
 }
 BackHandler(!reader&&screen!="chat" && !fromSearch) { if(screen in listOf("calendar","files","settings","advice","practice","exams"))back() else screen="chat" }
 val recordingStatus: @Composable ()->Unit = {
   ClassCaptureBar(capture,recordNotice,{recordNotice=it}){
      quickWeek=false
      recordCourse=null
      record=true
   }
 }
 val ime=WindowInsets.ime.getBottom(LocalDensity.current)>0
 val wide=LocalConfiguration.current.screenWidthDp>=700 && LocalConfiguration.current.screenHeightDp>=450
 val destinations=remember { listOf(Triple("chat","chat","对话"),Triple("learn","book","学习"),Triple("workbook","edit","作业本"),Triple("follow","check","跟进")) }
 val showNavigation=(!writing||screen!="workbook"||wide)&&(!reader||wide)&&destinations.any { it.first==screen } && (wide||screen!="learn"||!learningSubpage)
 val readingChat:@Composable ()->Unit={
   Column(Modifier.fillMaxSize().imePadding().background(Color.White)) {
     Row(Modifier.fillMaxWidth().height(54.dp).padding(start=14.dp,end=4.dp),verticalAlignment=Alignment.CenterVertically){
       Image(painterResource(R.drawable.alan_portrait),contentDescription=null,contentScale=ContentScale.Crop,modifier=Modifier.size(27.dp).clip(CircleShape))
       Text("阿蓝",Modifier.padding(start=7.dp).weight(1f),fontWeight=FontWeight.SemiBold)
       CalmIcon("chat","对话记录"){client.chatHistoryOpen=true}
       if(reader)TextButton(onClick={
         val question=client.chatContext
         if(resumeReader==null)resumeReader=source.toString()
         home("chat")
         client.chatContext=question
       }){Text("展开")}
       CalmIcon("close","收起阿蓝",::closeReadingChat)
     }
     CalmDivider()
     CalmChat(client,camera=::takePhoto,openExam=::enterPaper,
       record={record=true},upload={open.launch(arrayOf("*/*"))},openFile=::read,saveFile={client.selected=it;download.launch(it.name)},
       showGoal={requestedGoal=it;home("follow")},quiet=true,readingId=if(reader)source.optString("asset_id") else examFocus)
   }
 }
 Scaffold(containerColor=Color.White,contentWindowInsets=WindowInsets(0,0,0,0),
  topBar={if(!reader&&!(screen=="learn"&&learningSubpage)&&(screen in listOf("chat","learn","follow")||screen=="workbook"&&!writing))Column{
   if(screen=="chat"&&!fromSearch) Box(Modifier.fillMaxWidth().height(56.dp).padding(horizontal=12.dp)) {
    Row(Modifier.align(Alignment.CenterStart)){CalmIcon("chat","对话记录"){client.chatHistoryOpen=true}}
    Row(Modifier.align(Alignment.Center),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
     Image(painterResource(R.drawable.alan_portrait),contentDescription=null,contentScale=ContentScale.Crop,modifier=Modifier.size(28.dp).clip(CircleShape))
     Text("阿蓝",fontSize=18.sp,fontWeight=FontWeight.Medium)
    }
    Row(Modifier.align(Alignment.CenterEnd)){CalmIcon("search","搜索",::searchAll);if(!wide)CalmIcon("more","更多"){menu=true}}
   } else CalmHeader(when(screen){"learn"->"学习";"workbook"->"作业本";"chat"->"阿蓝";else->"跟进"},
      back=if(fromSearch) ::returnSearch else null,returnLabel=if(fromSearch)"搜索" else null) {
    if(screen=="workbook") TextButton(onClick=::planExam,
        colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),contentPadding=PaddingValues(horizontal=6.dp)) {
        Text("模拟考试",fontSize=14.sp)
    }
    if(screen=="workbook") CalmIcon("plus","新建作业"){bookJump=JSONObject().put("create",true)}
    if(screen=="follow"){
        CalmIcon(if(followHistory)"back" else "history",if(followHistory)"返回跟进" else "历史记录"){followHistory=!followHistory;addingTask=false}
        CalmIcon(if(addingTask)"close" else "plus",if(addingTask)"收起添加" else "添加提醒"){followHistory=false;addingTask=!addingTask}
    }
    if(screen=="learn") {
     TextButton(onClick={showCourses=true},contentPadding=PaddingValues(6.dp),
         colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){Text("课程",fontSize=14.sp)}
     TextButton(onClick={files(FileAssignment())},contentPadding=PaddingValues(6.dp),
         colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){Text("资料库",fontSize=14.sp)}
     CalmIcon("mic","课堂录音"){record=true}
    }
    if(!fromSearch) CalmIcon("search","搜索",::searchAll)
    if(!wide)CalmIcon("more","更多"){menu=true}
   }
   recordingStatus()
  } else if(reader||screen=="workbook"||screen=="learn")recordingStatus()},
  bottomBar={if(showNavigation&&!wide&&!ime) NavigationBar(containerColor=Color.White,tonalElevation=0.dp,windowInsets=WindowInsets(0,0,0,0),modifier=Modifier.height(68.dp)) {
    destinations.forEach{(id,glyph,label)->NavigationBarItem(selected=screen==id,onClick={home(id)},icon={CalmGlyph(glyph,Modifier.size(22.dp))},label={Text(label,fontSize=11.sp)},colors=NavigationBarItemDefaults.colors(indicatorColor=Color.White,selectedIconColor=CalmBlue,selectedTextColor=Color(0xFF25272C),unselectedIconColor=CalmMuted,unselectedTextColor=CalmMuted))}
  }}
 ) { padding->Row(Modifier.fillMaxSize().padding(padding)) {
  if(wide&&showNavigation) NavigationRail(containerColor=Color(0xFFF7F9FC),windowInsets=WindowInsets(0,0,0,0)){
    Image(painterResource(R.drawable.alan_portrait),contentDescription="阿蓝",contentScale=ContentScale.Crop,modifier=Modifier.padding(vertical=6.dp).size(34.dp).clip(CircleShape))
    destinations.forEach{(id,glyph,label)->NavigationRailItem(selected=screen==id,onClick={reader=false;home(id)},icon={CalmGlyph(glyph,Modifier.size(22.dp))},label={Text(label,fontSize=12.sp)})}
    Spacer(Modifier.weight(1f))
    CalmIcon("more","账号和设置"){menu=true}
  }
  Box(Modifier.weight(1f).fillMaxHeight()){
  Workbook(client,screen=="workbook"&&!reader,jump=bookJump,onWriting={active->
      val leftBookSource=writing && !active && bookOrigin.isNotBlank() && screen=="workbook" && !reader
      val leftSearchResult=writing && !active && fromSearch && screen=="workbook" && !reader
      writing=active
      if(leftBookSource)returnFromBook() else if(leftSearchResult)returnSearch()
  },openExam=::planExam,openSource={entry->
      if(entry.has("recording_id"))sourceAudio=entry else read(entry)
  }){if(bookOrigin.isNotBlank())returnFromBook() else if(fromSearch)returnSearch() else if(secondaryTrail.isNotEmpty())back() else home("chat")}
  if (reader) readerStates.SaveableStateProvider(trail.size) {
   fun leaveContent(){
     val depth=trail.size
     readerStates.removeState(depth)
     if(depth>0){
        val previous=JSONObject(trail.last())
        companion=previous.remove("_backToChat")==true
        source=previous;trail=trail.dropLast(1)
     } else {reader=false;screen=parent;returnToReview=null;refresh()}
   }
   CalmReader(client,source,drafts,returnLabel=when {
     trail.lastOrNull()?.let { JSONObject(it).optBoolean("_backToChat") }==true ->"对话"
     trail.lastOrNull()?.let { JSONObject(it).has("note_id") }==true ->"笔记"
     trail.isNotEmpty()->"上一级"
     menuPage=="notes"->"我的笔记"
     learningSearch && parent=="learn"->"搜索结果"
     parent=="follow"&&followReport!=null&&sourceAudio==null->"研究报告"
     parent=="follow"->"跟进"
     parent=="workbook"->"作业本"
     parent=="chat"->"对话"
     parent=="files"->"课程资料"
     parent=="exams"->"考试"
     parent=="practice"->"练习"
     parent=="calendar"->"课表"
     else->"学习"
   },book={
     if(it.has("id")&&source.has("note_id")){
          bookOrigin=source.toString();backToNotes=menuPage=="notes"
     }
     menuPage="";menu=false;closeReadingChat();bookJump=it;reader=false;navigate("workbook")
   },back=::leaveContent,
    markPage={asset,page->review=ReviewStart(asset=asset,page=page)},
    resume=returnToReview?.let{entry->{review=entry}},
    companionVisible=companion,closeCompanion=::closeReadingChat,
    ask={s->
     if (s.has("resume_page")) resumeReader=JSONObject(source.toString()).put("page",s.getInt("resume_page")).put("resume_viewport",s.optJSONObject("resume_viewport")).toString()
     client.chatContext=s;companion=true
    }, open={entry->
      if(entry.has("book_id") && source.has("note_id")){
         bookOrigin=source.toString();backToNotes=menuPage=="notes";menuPage="";menu=false
      }
      read(entry)
    },
    studyAsk={text,hint->
     client.chatContext=null
     companion=true
     client.askStudy(text,hint)
    })
  }
  else when(screen) {
   "chat"->pages.SaveableStateProvider("chat"){CalmChat(client,camera=::takePhoto,openExam=::enterPaper,
    resumeReader=resumeReader?.let { saved -> { resumeReader=null;read(JSONObject(saved)) } },
    dismissResume={resumeReader=null},pendingMessage=pendingMessage,consumed={pendingMessage=""},record={record=true},upload={open.launch(arrayOf("*/*"))},openFile=::read,saveFile={client.selected=it;download.launch(it.name)},
    showGoal={requestedGoal=it;home("follow")}, quiet=record||menu||showStudy||reader||memory||reminderSettings||ime||capture.phase!=CapturePhase.IDLE)}
   "learn"->{
    @Composable fun contents() { pages.SaveableStateProvider("learn"){CalmLearning(client,notes,recent,error,searching=learningSearch,query=learningQuery,onQuery={learningQuery=it},onSearch={learningSearch=it;if(!it)learningQuery=""},cancelSearch={home(searchOrigin)},onMessage={pendingMessage=it;fromSearch=true;screen="chat"},onSubpageChange={learningSubpage=it},refresh=::refresh,read=::read,calendar={navigate("calendar")},showWeek=quickWeek,weekStatus=recordingStatus,showShelf=showCourses,shelfShown={showCourses=false},toggleWeek={quickWeek=it},recordings={recordCourse=it;recordDetails=true},manage=::files)} }
    if(learningSearch)StudyDrawer(false,{home(searchOrigin)},showClose=false){contents()} else contents()
   }
   "calendar"->pages.SaveableStateProvider("calendar"){WeekSchedule(client,recordings,{navigate("settings")},{recordDetails=true},openFiles=::files,back=::back,status=recordingStatus)}
   "files"->pages.SaveableStateProvider("files:${assignment.courseId}:${assignment.lessonId}"){CourseFiles(client,assignment,::read,download={client.selected=it;download.launch(it.name)},back=::back,status=recordingStatus)}
   "follow"->pages.SaveableStateProvider("follow"){CalmFollowups(client,requestedGoal,{requestedGoal=null},
    historyMode=followHistory,askMarked={s->home("chat");client.chatContext=JSONObject(s.toString())},recordings=recordings,openStudy=::read,ask={text->client.chatDraft=text;home("chat")},openExam={id->examReturnY=0;examReturnIndex=0;examId=id;startPaper=false;navigate("exams")},
    openReport={conversation,message->followReport=conversation to message},adding=addingTask,added={addingTask=false},openPractice={recommendation,conversation,run->
    practiceRecommendation=recommendation;practiceConversation=conversation;practiceRun=run;navigate("practice")
   },quiet=followReport!=null||record||menu||showStudy||memory||reminderSettings||capture.phase!=CapturePhase.IDLE,askStudy={text,hint->home("chat");client.askStudy(text,hint)})}
   "practice"->FollowupPractice(client,practiceRecommendation,practiceConversation,practiceRun,::back,recordingStatus,::read){text->client.chatDraft=text;home("chat")}
   "exams"->TimedExams(client,{closeReadingChat();back()},recordingStatus,::read,startPaper,initialId=examId,
       fromFollowup=secondaryTrail.lastOrNull() in listOf("follow","chat") && examId!=null,
       returnY=examReturnY,returnIndex=examReturnIndex,
       rememberPaper={id,y,i->examId=id;examReturnY=y;examReturnIndex=i;startPaper=false},
       dismissQuestion=::closeReadingChat,plan=::planExam){entry->
     client.chooseMode(LearningMode.Auto)
     client.lineTrial=null
     client.chatContext=entry
     val ref=entry.getJSONObject("exam_ref")
     examFocus="exam:"+(ref.optionalText("question")?:ref.getString("paper"))
     companion=true
   }
   "advice"->CalmAdvice(client,::back,recordingStatus,::read){text->client.chatDraft=text;home("chat")}
   "settings"->SettingsPage(client,::back,capture.phase==CapturePhase.IDLE,recordingStatus)
  }
 }
   if((reader||screen=="exams")&&companion&&wide) {
     VerticalDivider(color=Color(0xffe4e9f1))
     Box(Modifier.fillMaxHeight().width((LocalConfiguration.current.screenWidthDp*.335f).dp.coerceIn(310.dp,438.dp))){
         readingChat()
     }
   }
 }}
 BackHandler(!reader && screen=="follow" && sourceAudio==null && (followHistory||addingTask)){followHistory=false;addingTask=false}
 BackHandler((reader||screen=="exams")&&companion&&wide){closeReadingChat()}
 BackHandler(fromSearch&&!reader&&(screen=="chat" || (screen=="workbook" && !writing))){returnSearch()}
 if((reader||screen=="exams")&&companion&&!wide){
   ModalBottomSheet(onDismissRequest=::closeReadingChat,containerColor=Color.White,
        dragHandle=null,sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true)){
       Box(Modifier.fillMaxWidth().fillMaxHeight(if(ime).95f else .73f)){readingChat()}
   }
 }
 if(showStudy)StudyNow(client,NextPlace.Manual,::read,compose={client.chatDraft=it;home("chat")},
    ask={text,hint->home("chat");client.askStudy(text,hint)},close={showStudy=false})
 LessonNavigation(client,open={id->client.courseLesson=id;quickWeek=false;home("learn")},manage={navigate("calendar")})
 BackHandler(menu){menu=false;menuPage=""}
 if(menu)androidx.compose.ui.window.Popup(
     alignment=if(wide)Alignment.BottomStart else Alignment.TopEnd,
     offset=with(LocalDensity.current){androidx.compose.ui.unit.IntOffset(if(wide)12.dp.roundToPx() else -10.dp.roundToPx(),if(wide) -60.dp.roundToPx() else 54.dp.roundToPx())},
     onDismissRequest={menu=false;menuPage=""},
     properties=androidx.compose.ui.window.PopupProperties(focusable=true)){
   Surface(Modifier.widthIn(max=344.dp).heightIn(max=(LocalConfiguration.current.screenHeightDp-114).coerceAtLeast(160).dp),
     shape=RoundedCornerShape(20.dp),shadowElevation=12.dp,color=Color.White){
  Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal=24.dp,vertical=8.dp)){
  @Composable fun entry(icon:String,label:String,run:()->Unit){
    Row(Modifier.fillMaxWidth().clickable{menu=false;run()}.padding(vertical=14.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(15.dp)){
        CalmGlyph(icon,Modifier.size(20.dp));Text(label,fontSize=16.sp)
    }
  }
  entry("book","接着学"){showStudy=true}
  entry("audio","本机录音与云端原声"){menuPage="audio";recordDetails=true}
  entry("edit","我的笔记"){menuPage="notes";refresh()}
  entry("check","自测记录"){examReturnY=0;examReturnIndex=0;examId=null;startPaper=false;navigate("exams")}
  if(screen!="learn")entry("mic","课堂录音"){record=true}
  entry("calendar","课堂建议"){navigate("advice")}
  if(screen=="chat")entry("refresh","刷新对话"){client.loadChat()}
  HorizontalDivider(color=Color(0xffe6e8ec),modifier=Modifier.padding(vertical=10.dp))
  entry("user","关于你"){memory=true}
  entry("calendar","提醒偏好"){reminderSettings=true;client.loadAdvice()}
  entry("settings","设置"){navigate("settings")}
  Spacer(Modifier.height(16.dp))
 }}}
 if(menuPage=="notes"&&!reader) {
   val done={menuPage="";menu=true}
   StudyDrawer(false,done,showClose=false) {
     Column(Modifier.fillMaxSize()){
       CalmHeader("我的笔记",done)
       LazyColumn(Modifier.weight(1f),contentPadding=PaddingValues(18.dp)){
         item { DeletedNotes(client) { refresh();read(it) } }
         if(noteFailure)item{Text("笔记暂时无法刷新。");TextButton(onClick=::refresh){Text("重试")}}
          else if(notes.isEmpty())item{Text("暂无笔记")}
         items(notes){n->CalmRow(n.optString("title"),noteSummary(n.optString("content").take(240)).take(72),"edit"){
             read(JSONObject().put("note_id",n.getString("id")))
         }}
       }
     }
   }
 }
 if(memory)LearningPreferences(client,close={memory=false},openStudy=::read)
 if(reminderSettings&&client.adviceSettings!=null)AdviceSettings(client.adviceSettings!!,{reminderSettings=false},client::saveAdviceSettings)
 if(screen=="follow")followReport?.let { (conversation,message)->
  AgentReport(client,ChatMessage("assistant","",id=message),conversation=conversation,initialOpen=true,
   openFile=::read,returnToFollow={followReport=null},viewingSource=reader||sourceAudio!=null)
 }
 sourceMessage?.let { entry ->
   MessageEvidence(client,entry,when{reader->"笔记";screen=="follow"->"跟进";else->"对话"},
       open={sourceMessage=null;read(it)}){sourceMessage=null}
 }
 if((!reader && screen in listOf("workbook","learn","follow","chat")) ||
      (reader && sourceAudio?.optBoolean("_fromReader")==true && !sourceAudio!!.has("resume_ms")))sourceAudio?.let { entry->
  WorkbookAudio(client,entry,returnLabel=if(reader)"笔记" else when(screen){"chat"->"对话";"learn"->"搜索结果";"follow"->if(followReport!=null)"研究报告" else "跟进";else->"作业本"},
      ask=if(!reader&&screen=="follow"){ clip ->
          home("chat");client.chatContext=JSONObject(clip.toString())
      }else null,openPage={target,ms->
   if(reader)sourceAudio=null
   else {sourceAudio=JSONObject(entry.toString()).put("resume_ms",ms);parent=screen}
   openStudy(target)
  }){sourceAudio=null}
 }
 if(recordDetails || record)RecordingDetails(client,capture,recordings,courseId=recordCourse,
   review={start->review=start},
   openPage={target->recordDetails=false;record=false;recordCourse=null;read(target)},
   askSegment={target->recordDetails=false;record=false;recordCourse=null;client.chatContext=target;home("chat")}
 ){record=false;recordCourse=null;recordDetails=false;if(menuPage=="audio"){menuPage="";menu=true}}
 review?.let { start ->
  LessonReview(client,start,{review=null},open={entry,target->
   recordDetails=false;record=false;recordCourse=null;review=null;returnToReview=entry;read(target)
  },ask={text,hint->
   recordDetails=false;record=false;recordCourse=null;review=null;reader=false;home("chat");client.askStudy(text,hint)
  })
 }
}

@Composable internal fun CalmLabel(text:String){Text(text,fontSize=13.sp,color=CalmMuted,modifier=Modifier.padding(top=22.dp,bottom=12.dp))}
@Composable internal fun CalmRow(title:String,subtitle:String,icon:String="book",click:()->Unit){Column{Row(Modifier.fillMaxWidth().clickable(onClick=click).padding(vertical=16.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)){Surface(color=Color(0xFFF3F5F9),shape=RoundedCornerShape(12.dp),modifier=Modifier.size(40.dp)){Box(contentAlignment=Alignment.Center){CalmGlyph(icon,Modifier.size(21.dp))}};Column(Modifier.weight(1f)){Text(title,fontSize=17.sp,fontWeight=FontWeight.Normal,lineHeight=25.sp);if(subtitle.isNotBlank())Text(subtitle,fontSize=13.sp,color=CalmMuted,modifier=Modifier.padding(top=5.dp))}};HorizontalDivider(color=Color(0xFFF0F1F3))}}
