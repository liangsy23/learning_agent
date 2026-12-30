package dev.learning.agent

import androidx.compose.foundation.Canvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.core.graphics.PathParser
import org.json.JSONObject
import java.text.Normalizer
import java.time.*
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private fun String.ink() = Color(android.graphics.Color.parseColor(this))
private fun String.vector() = PathParser.createPathFromPathData(this)!!.asComposePath()
private fun org.json.JSONArray.strings() = List(length()){getString(it)}
private data class ThemeRule(val id:String,val palette:Int,val words:List<String>)
private data class Cover(val bg:Color,val ink:Color,val art:Path)
private class StudyUI(val json:JSONObject) {
    val subjects=json.getJSONArray("subjects").objects().map {
        ThemeRule(it.getString("id"),it.getInt("palette"),it.getJSONArray("words").strings())
    }
    val fallback=json.getJSONArray("fallback").strings()
    val shapes=json.getJSONObject("shapes").let { obj -> obj.keys().asSequence().associateWith { obj.getString(it).vector() } }
    val colors=json.getJSONArray("colors")
    fun match(name:String,choice:String?=null):Cover {
        val title=Normalizer.normalize(name,Normalizer.Form.NFKC).lowercase(Locale.ROOT)
        val normalized=title.replace(Regex("[^\\p{L}\\p{N}+]"),"")
        val english=" "+title.replace(Regex("[^a-z+]+")," ")+" "
        val hash=normalized.hashCode().toLong() and 0xffffffffL
        var best=0
        var art=fallback[(hash%fallback.size).toInt()]
        var palette=((hash/fallback.size)%colors.length()).toInt()
        for (subject in subjects) for(word in subject.words){
            val latin=word.first() in 'a'..'z'
            val score=if(latin)word.count{it==' '}+3 else word.length
            if(score>best && (if(latin)english.contains(" $word ") else normalized.contains(word))){
                best=score;art=subject.id;palette=subject.palette
            }
        }
        subjects.find { it.id == choice }?.let { art=it.id;palette=it.palette }
        val pair=colors.getJSONArray(palette)
        return Cover(pair.getString(0).ink(),pair.getString(1).ink(),shapes.getValue(art))
    }
    val actions=json.getJSONArray("actions").objects()
    fun suggestion(text:String,skill:String):JSONObject? {
        if(listOf("暂时无法","请求失败","请重试","已取消","已停止","操作失败").any{text.contains(it)})return null
        if(skill.isNotBlank())return actions.firstOrNull{it.getJSONArray("after").strings().contains(skill)}
        return actions.firstOrNull { item -> item.getJSONArray("words").strings().any { text.contains(it) } }
    }
}

@Composable internal fun StudyDrawer(left:Boolean,close:()->Unit,showClose:Boolean=true,content:@Composable ()->Unit){
    Dialog(onDismissRequest=close,properties=DialogProperties(usePlatformDefaultWidth=false)){
        val progress=remember{Animatable(1f)}
        val side=if(left)-1 else 1
        LaunchedEffect(Unit){progress.animateTo(0f,androidx.compose.animation.core.tween(190))}
        Box(Modifier.fillMaxSize()){
            Box(Modifier.matchParentSize().pointerInput(Unit){detectTapGestures{close()}})
            Surface(Modifier.align(if(left)Alignment.CenterStart else Alignment.CenterEnd)
                .fillMaxHeight().widthIn(max=540.dp).fillMaxWidth(.92f).graphicsLayer{translationX=side*size.width*progress.value}
                .pointerInput(left){
                    var distance=0f
                    detectHorizontalDragGestures(onDragStart={distance=0f},onDragEnd={if(distance*side>size.width*.18f)close()}){_,d->distance+=d}
                },color=Color.White){
                Column(Modifier.systemBarsPadding()){
                    if(showClose) Row(Modifier.fillMaxWidth(),horizontalArrangement=if(left)Arrangement.End else Arrangement.Start){
                        CalmIcon("close","关闭",close)
                    }
                    Box(Modifier.weight(1f)){content()}
                }
            }
        }
    }
}
private object StudyAssets {
    @Volatile var data:StudyUI?=null
}
@Composable private fun studyUI():StudyUI {
    val assets=LocalContext.current.assets
    return remember { StudyAssets.data ?: StudyUI(JSONObject(assets.open("study-ui.json").bufferedReader().use { it.readText() })).also { StudyAssets.data=it } }
}
private data class Layer(val path:Path,val fill:Color?,val stroke:Color?)
internal fun lessonMaterial(lesson:JSONObject, files:List<Asset>):Asset? {
    val course=lesson.optionalText("course_id")
    fun readable(file:Asset)=!file.isAttachment() && (file.courseId==null || course==null || file.courseId==course)
    val bound=lesson.optionalText("material_id")
    if(bound!=null)return files.firstOrNull{it.id==bound && readable(it)}
    val id=lesson.optionalText("id") ?: return null
    return files.singleOrNull{it.lessonId==id && readable(it)}
}

internal fun Asset.studySource()=JSONObject().put("asset_id",id).put("name",name).put("course_id",courseId).put("course",course).put("page",1)

@Composable internal fun ShelfCourse(name:String,index:Int,layout:Int,caption:String,captionIcon:String,choose:()->Unit,choice:String?=null,open:()->Unit){
    val ui=studyUI()
    val cover=remember(name,choice){ui.match(name,choice)}
    Column {
        if(layout==0){
            Box(Modifier.fillMaxWidth().height(108.dp).clip(RoundedCornerShape(11.dp)).background(cover.bg).clickable(onClick=choose)){
                Canvas(Modifier.align(Alignment.BottomEnd).fillMaxWidth(.48f).aspectRatio(100f/70f).heightIn(max=50.dp)){
                    scale(minOf(size.width/100f,size.height/70f),pivot=androidx.compose.ui.geometry.Offset.Zero){
                        drawPath(cover.art,cover.ink.copy(alpha=.83f),style=Stroke(1f))
                    }
                }
                Text(name,Modifier.padding(11.dp,17.dp),fontSize=14.sp,lineHeight=20.sp,fontWeight=FontWeight.SemiBold,color=cover.ink,maxLines=2,overflow=TextOverflow.Ellipsis)
                Text((index+1).toString().padStart(2,'0'),Modifier.align(Alignment.BottomStart).padding(11.dp),fontSize=12.sp,color=cover.ink)
            }
        }else{
            HorizontalDivider(color=Color(0xffe6e8ec))
            Text(name,Modifier.fillMaxWidth().clickable(onClick=choose).padding(top=12.dp),fontSize=16.sp,fontWeight=FontWeight.SemiBold)
        }
        if(caption.isNotBlank())Row(Modifier.fillMaxWidth().clickable(onClick=open).padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically){
            CompositionLocalProvider(LocalContentColor provides CalmMuted){
                CalmGlyph(captionIcon,Modifier.size(14.dp));Spacer(Modifier.width(4.dp));Text(caption,fontSize=12.sp,maxLines=1,overflow=TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable internal fun AnswerActions(client:Client, message:ChatMessage, assessment:Boolean,
    open:(JSONObject)->Unit, error:(String)->Unit) {
    if(message.role!="assistant" || message.ordinal<=0 || message.data.optString("kind")=="question") return
    val text=message.data.optionalText("action_text") ?: message.text.ifBlank {
        message.data.optJSONArray("files")?.objects()?.joinToString("\n"){it.optString("name")}.orEmpty().ifBlank{"学习成果"}
    }
    val clipboard=androidx.compose.ui.platform.LocalClipboardManager.current
    val scope=rememberCoroutineScope()
    var saving by remember { mutableStateOf(false) }
    val next=message.data.optJSONObject("next_action")?.takeUnless{assessment}
    val cid=client.conversationId
    Row(verticalAlignment=Alignment.CenterVertically) {
        CompositionLocalProvider(LocalContentColor provides CalmMuted){
            CalmIcon("copy","复制"){clipboard.setText(androidx.compose.ui.text.AnnotatedString(text))}
            CalmIcon("edit","存入笔记"){
                if (!saving) scope.launch {
                    saving=true
                    try {
                        val body=JSONObject()
                        if (message.data.optJSONArray("products")?.objects()?.any{it.has("visualization")}==true)
                            body.put("visualization",0)
                        val note=client.apiCall("agent/conversations/$cid/messages/${message.id}/collect","POST",body) as JSONObject
                        if(client.conversationId==cid) {
                            val saved=(note.optJSONObject("source")?:JSONObject()).put("note_id",note.getString("id"))
                            if(note.optBoolean("created"))saved.put("undo_revision",note.getInt("revision"))
                            open(saved)
                        }
                    }catch(e:kotlinx.coroutines.CancellationException){throw e}
                    catch(_:Exception){error("暂时无法保存这条回答，请检查网络和来源权限。")}
                    finally{saving=false}
                }
            }
            Text("“", Modifier.clickable{ client.quote=message.copy(text=text) }.size(44.dp).wrapContentSize()
                .semantics{contentDescription="引用"}.padding(top=7.dp),fontWeight=FontWeight.Bold,fontSize=28.sp)
            if(next!=null)TextButton(onClick={
                val activity=next.optionalText("activity_id")
                if (activity!=null) client.askStudy("换个条件，再考我一道变式题",JSONObject().put("activity_id",activity))
                else scope.launch {
                    try {
                        val target=next.optionalText("workspace_ref")?.let{client.openSnapshot(it)} ?: next.getJSONObject("source")
                        if(client.conversationId==cid)open(target)
                    } catch(e:kotlinx.coroutines.CancellationException){throw e}
                    catch(_:Exception){error("来源暂时不可用，请检查资料权限。")}
                }
            },enabled=client.canAskStudy,colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){
                Text(next.getString("label"),fontSize=13.sp)
            }
        }
    }
    message.data.optJSONObject("preferences")?.let { prefs ->
        val level=when(prefs.optString("help_level")){"light"->"轻度帮助";"medium"->"中度帮助";"deep"->"深度帮助";else->"自动帮助"}
        val effort=if(prefs.optString("reasoning_effort")=="high") "深度思考" else "自动思考"
        val method=LearningMode.entries.find{it.method==prefs.optionalText("method") && it.method!=null}?.label
        Text(listOfNotNull(method,level,effort,if(prefs.optBoolean("profile"))"已附个人偏好" else null).joinToString(" · "),
            fontSize=12.sp,color=CalmMuted)
    }
}
