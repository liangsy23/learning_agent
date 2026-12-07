package dev.learning.agent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.UUID

@Composable internal fun CalmReader(client:Client,initial:JSONObject,drafts:WorkspaceDrafts,back:()->Unit,ask:(JSONObject)->Unit) {
 val scope=rememberCoroutineScope();val scroll=rememberScrollState();var noteKey by remember(initial){mutableStateOf(initial.optString("note_id"))};val asset=initial.optString("asset_id")
 val focus=LocalFocusManager.current;val keyboard=LocalSoftwareKeyboardController.current
 val draftKey=if(noteKey=="new")"new:"+initial.optString("course_id") else noteKey
 val initialDraft=remember{drafts.notes[draftKey]};val newId=remember{initialDraft?.original?.id?:UUID.randomUUID().toString()};var page by rememberSaveable{mutableIntStateOf(initial.optInt("page",1))}
 var note by remember{mutableStateOf<JSONObject?>(null)};var title by rememberSaveable{mutableStateOf(initialDraft?.title?:"")};var content by rememberSaveable{mutableStateOf(initialDraft?.content?:"")};var revision by rememberSaveable{mutableIntStateOf(initialDraft?.original?.revision?:-1)}
 var editing by rememberSaveable{mutableStateOf(initialDraft!=null||noteKey=="new")};var busy by remember{mutableStateOf(false)};var error by remember{mutableStateOf("")};var confirm by remember{mutableStateOf(false)};var tools by remember{mutableStateOf(false)};var retry by remember{mutableIntStateOf(0)}
 LaunchedEffect(editing){if(!editing)withContext(Dispatchers.Main.immediate){focus.clearFocus();keyboard?.hide()}}
 var material by remember{mutableStateOf<JSONObject?>(null)};var bitmap by remember{mutableStateOf<android.graphics.Bitmap?>(null)}
 var conflict by remember{mutableStateOf(false)};var latest by remember{mutableStateOf<JSONObject?>(null)}
 val dirty=title!=(note?.optString("title")?:"")||content!=(note?.optString("content")?:"")
 fun association():JSONObject {val s=JSONObject((note?.optJSONObject("source")?:initial).toString());s.remove("note_title");s.remove("asset_name");if(note!=null)s.put("note_id",note!!.getString("id"))else if(noteKey.isNotBlank()&&noteKey!="new")s.put("note_id",noteKey);if(asset.isNotBlank())s.put("page",page);return s}
 fun savePosition(){if(noteKey=="new"&&note==null)return;val s=association();val filtered=JSONObject();listOf("note_id","asset_id","course_id","course","name","page","recording_id","segment").forEach{if(!s.isNull(it))filtered.put(it,s.get(it))};client.saveReadingPosition(filtered,note?.optString("title")?:material?.optString("name")?:initial.optString("name"),scroll.value)}
 fun leave(){if(editing&&dirty)confirm=true else {savePosition();back()}}
 BackHandler {leave()}
 LaunchedEffect(noteKey,retry){if(noteKey.isNotBlank()&&noteKey!="new"){try{val n=client.workspace("notes/$noteKey") as JSONObject;note=n;val d=drafts.notes[noteKey];title=d?.title?:n.getString("title");content=d?.content?:n.getString("content");revision=d?.original?.revision?:n.getInt("revision");if(d!=null)editing=true;val last=client.apiCall("workspace/reading-state") as? JSONObject;if(last?.optJSONObject("source")?.optString("note_id")==noteKey)scroll.scrollTo(last.optInt("position"))}catch(e:CancellationException){throw e}catch(e:Exception){error="笔记暂时无法读取，请稍后重试。"}}}
 LaunchedEffect(asset,page,retry,noteKey){if(asset.isNotBlank()&&noteKey.isBlank()){busy=true;error="";try{material=client.workspace("materials/$asset",page=page) as JSONObject;val name=material!!.optString("name");if(name.substringAfterLast('.').lowercase() in setOf("pdf","ppt","pptx"))bitmap=client.originalPage(asset,page)}catch(e:CancellationException){throw e}catch(e:Exception){error="这页暂时无法读取，请重试。"}finally{busy=false}}}
 LaunchedEffect(scroll.value,note?.optString("id"),page){delay(900);savePosition()}
 LaunchedEffect(title,content,editing){if(editing&&dirty){val key=draftKey;drafts.notes[key]=WorkspaceDrafts.NoteDraft(WorkspaceDrafts.Note(if(noteKey=="new")newId else noteKey,revision,note?.optString("title")?:"",note?.optString("content")?:""),title,content,association())}}
 fun save(copy:Boolean=false){if(busy||title.isBlank())return;busy=true;error="";scope.launch{try{val body=JSONObject().put("title",if(copy)title.take(190)+" · 草稿副本" else title).put("content",content);val n=if(copy||noteKey=="new"&&note==null)client.workspace("notes","POST",body.put("id",if(copy)UUID.randomUUID().toString() else newId).put("source",JSONObject().apply{val course=association().optString("course_id");if(course.isNotBlank())put("course_id",course)}))else client.workspace("notes/${note?.optString("id")?:noteKey}","PUT",body.put("revision",revision));note=n as JSONObject;title=n.getString("title");revision=n.getInt("revision");drafts.notes.remove(draftKey);editing=false;conflict=false;if(copy)noteKey=n.getString("id")}catch(e:CancellationException){throw e}catch(e:Exception){if(e is ApiRequestRejected&&e.status==409)conflict=true;error=e.message?:"保存失败，内容已保留。"}finally{busy=false}}}
 Column(Modifier.fillMaxSize()) {
  CalmHeader(if(noteKey.isNotBlank())"笔记" else "阅读资料",::leave){if(noteKey.isNotBlank())TextButton(onClick={if(editing)save()else editing=true},enabled=!busy&&(note!=null||noteKey=="new")){Text(if(editing)"保存"else"编辑",fontSize=14.sp)}else CalmIcon("more","更多阅读工具"){tools=!tools}}
  if(error.isNotBlank())Row(Modifier.padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically){Text(error,Modifier.weight(1f),color=MaterialTheme.colorScheme.error,fontSize=13.sp);if(!editing)TextButton(onClick={retry++}){Text("重试")}}
  if(conflict)Row(Modifier.padding(horizontal=16.dp),horizontalArrangement=Arrangement.spacedBy(8.dp)){
   TextButton(enabled=!busy,onClick={scope.launch{try{latest=client.workspace("notes/${note?.optString("id")?:noteKey}") as JSONObject}catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"最新版本暂时无法读取。"}}}){Text("对照最新版本")}
   TextButton(enabled=!busy,onClick={save(copy=true)}){Text("另存为新笔记")}
  }
  if(busy)LinearProgressIndicator(Modifier.fillMaxWidth())
  if(tools||initial.has("recording_id"))Box(Modifier.weight(1f)){StudentWorkspace(client,initial,back,drafts)}else if(noteKey.isNotBlank())Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll).padding(horizontal=22.dp,vertical=16.dp)) {
   Text(note?.optJSONObject("source")?.optString("course")?:initial.optString("course"),fontSize=13.sp,color=CalmMuted)
   if(editing){OutlinedTextField(title,{if(it.length<=200)title=it},label={Text("标题")},modifier=Modifier.fillMaxWidth().padding(top=16.dp));OutlinedTextField(content,{if(it.length<=64000)content=it},label={Text("正文")},modifier=Modifier.fillMaxWidth().padding(top=16.dp),minLines=12);TextButton(onClick={if(dirty)confirm=true else editing=false}){Text("取消编辑")}}
   else if(note!=null){Text(note!!.getString("title"),fontSize=26.sp,fontWeight=FontWeight.SemiBold,lineHeight=36.sp,modifier=Modifier.padding(top=16.dp,bottom=26.dp));SelectionContainer{NotePreview(note!!.getString("content"),client,alwaysExpanded=true)}}else Text("正在读取笔记…",fontSize=14.sp,color=CalmMuted,modifier=Modifier.padding(top=30.dp))
  }else Column(Modifier.weight(1f).fillMaxWidth()) {
   Row(Modifier.fillMaxWidth().padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically){TextButton(onClick={page--},enabled=page>1&&!busy){Text("上一页")};Text("第 $page 页 / ${material?.optInt("pages")?:"…"}",Modifier.weight(1f),fontSize=13.sp);TextButton(onClick={page++},enabled=!busy&&page<(material?.optInt("pages")?:1)){Text("下一页")}}
   Column(Modifier.weight(1f).verticalScroll(scroll).padding(16.dp)){bitmap?.let{Image(it.asImageBitmap(),"课件第 $page 页",Modifier.fillMaxWidth())}?:material?.let{LearningText(it.optString("text"))}}
  }
  if(!editing)Row(Modifier.fillMaxWidth().padding(horizontal=16.dp),horizontalArrangement=Arrangement.End){TextButton(onClick={savePosition();val s=JSONObject();val a=association();listOf("course","asset_id","page","recording_id","start_ms").forEach{if(!a.isNull(it))s.put(it,a.get(it))};if(note!=null){s.put("note_id",note!!.getString("id"));s.put("note_title",note!!.getString("title"))};if(asset.isNotBlank())s.put("asset_name",material?.optString("name")?:initial.optString("name"));ask(s)}){Text("问助手 ↗",fontSize=14.sp)}}
 }
 if(confirm)AlertDialog(onDismissRequest={confirm=false},title={Text("有未保存的内容")},text={Text("可以返回继续编辑，或者保留草稿后离开。")},confirmButton={TextButton(onClick={confirm=false;editing=false;back()}){Text("保留草稿并离开")}},dismissButton={TextButton(onClick={confirm=false}){Text("继续编辑")}})
 latest?.let{n->AlertDialog(onDismissRequest={latest=null},title={Text("另一端的最新版本")},text={Column(Modifier.heightIn(max=420.dp).verticalScroll(rememberScrollState())){Text(n.getString("title"),fontWeight=FontWeight.SemiBold);SelectionContainer{Text(n.getString("content"))}}},confirmButton={TextButton(onClick={latest=null}){Text("返回草稿")}})}
}
