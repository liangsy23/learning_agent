package dev.learning.agent

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private data class Visit(val source:JSONObject, val name:String, val detail:String, val icon:String,
                         val time:Long, val id:String, val heading:String?)

private fun historyEntries(current:JSONObject?, ids:List<String>, assets:List<Asset>, notes:List<JSONObject>,
                           courses:List<JSONObject>):List<Visit> {
    val files=assets.filterNot{it.isAttachment()}.associateBy{it.id}
    val all=buildList {
        addAll(current?.optJSONArray("history")?.objects().orEmpty())
        if(current!=null)add(current)
        // Older builds kept only asset identifiers in this preference.
        ids.mapNotNull{ files[it] }.forEach{add(JSONObject().put("source",it.studySource()))}
    }
    return all.mapNotNull { entry->
        val src=entry.optJSONObject("source")?:return@mapNotNull null
        val note=src.optionalText("note_id")
        val asset=files[src.optionalText("asset_id")]
        val recording=src.optionalText("recording_id")
        val id=note?:asset?.id?:recording?:return@mapNotNull null
        val title=when {
            note!=null -> notes.firstOrNull{it.optString("id")==note}?.optionalText("title")
            asset!=null -> asset.name
            else -> entry.optionalText("title")?:src.optionalText("course")?:"课堂原声"
        } ?: return@mapNotNull null
        val courseId=src.optionalText("course_id")?:asset?.courseId
        val course=courses.find{it.optString("course_id")==courseId}?.optionalText("course")
            ?:asset?.course?:src.optionalText("course")
        val type=when{
            note!=null -> "笔记"
            asset!=null -> "第 "+src.optInt("page",1).coerceAtLeast(1)+" 页"
            else -> "课堂原声"
        }
        val icon=when{ note!=null -> "edit";asset!=null -> "file";else -> "mic" }
        Visit(src,title,listOfNotNull(course,type).joinToString(" · "),icon,entry.optLong("at_ms"),id,entry.optionalText("heading"))
    }.distinctBy{it.id}.take(10)
}

@Composable
internal fun StudyStart(client:Client, recent:JSONObject?, knownFiles:List<String>, notes:List<JSONObject>,
    courses:List<JSONObject>, zone:ZoneId, read:(JSONObject)->Unit, library:()->Unit, week:()->Unit,
    openLesson:(JSONObject)->Unit) {
    val visits=remember(recent,knownFiles,client.files,notes,courses){
        historyEntries(recent,knownFiles,client.files,notes,courses)
    }
    val current=visits.firstOrNull()
    val open:(Visit)->Unit={read(JSONObject(it.source.toString()))}
    Column(verticalArrangement=Arrangement.spacedBy(14.dp)){
        ResumeReading(current){ if(current==null) library() else open(current) }
        BoxWithConstraints(Modifier.fillMaxWidth()){
            if(maxWidth>=648.dp) {
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(30.dp)){
                    Box(Modifier.weight(1.25f)){ RecentList(visits,open) }
                    Box(Modifier.weight(1f)){ DailyLessons(client,zone,true,week,openLesson,read) }
                }
            } else Column {
                DailyLessons(client,zone,false,week,openLesson,read)
                if(visits.isNotEmpty())RecentList(visits,open)
            }
        }
    }
}

@Composable
private fun ResumeReading(current:Visit?,open:()->Unit){
    val name=current?.heading?:current?.name?.replace(Regex("(?i)\\.(?:pdf|pptx?|md)$"),"")?:"从一份资料开始"
    val action=when(current?.icon){
        null -> "打开资料库"
        "mic" -> "继续听"
        "edit" -> "打开笔记"
        else -> "继续阅读"
    }
    val shape=RoundedCornerShape(19.dp)
    BoxWithConstraints(Modifier.fillMaxWidth().clip(shape)
        .background(Brush.linearGradient(listOf(Color(0xFFF0F5FF),Color(0xFFDFEBFF))))
        .clickable(onClickLabel=action,onClick=open)) {
        val wide=maxWidth>=600.dp
        val pad=if(wide)28.dp else 17.dp
        Image(painterResource(R.drawable.study_book),null,modifier=Modifier
            .align(if(wide) Alignment.CenterEnd else Alignment.BottomEnd)
            .padding(bottom=if(wide)0.dp else 10.dp)
            .width((maxWidth * (if(wide) .48f else .5f)).coerceAtMost(if(wide) 535.dp else 189.dp)))
        Column(Modifier.fillMaxWidth().padding(pad),verticalArrangement=Arrangement.spacedBy(if(wide)10.dp else 6.dp)){
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
                CompositionLocalProvider(LocalContentColor provides CalmBlue){CalmGlyph("book",Modifier.size(16.dp))}
                Text(if(current==null)"学习空间" else "继续学习",fontSize=13.sp,color=CalmBlue)
            }
            Text(name,modifier=Modifier.fillMaxWidth(if(wide).5f else 1f),color=Color(0xFF142C4C),
                fontSize=if(wide)25.sp else 20.sp,lineHeight=if(wide)34.sp else 26.sp,fontWeight=FontWeight.Bold,
                maxLines=2,overflow=TextOverflow.Ellipsis)
            Text(current?.detail?:"课件、笔记和课堂原声",modifier=Modifier.fillMaxWidth(if(wide).52f else .58f),
                color=Color(0xFF465E83),maxLines=2,overflow=TextOverflow.Ellipsis,fontSize=13.sp,lineHeight=19.sp)
            Surface(shape=RoundedCornerShape(12.dp),color=CalmBlue,contentColor=Color.White,
                modifier=Modifier.padding(top=if(wide)10.dp else 4.dp)){
                Row(Modifier.heightIn(min=40.dp).padding(horizontal=15.dp),verticalAlignment=Alignment.CenterVertically,
                    horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    Text(action,fontSize=14.sp,fontWeight=FontWeight.Medium)
                    CalmGlyph("forward",Modifier.size(16.dp))
                }
            }
        }
    }
}

@Composable
private fun Heading(title:String,more:String,show:()->Unit){
    Row(Modifier.fillMaxWidth().heightIn(min=44.dp),verticalAlignment=Alignment.CenterVertically){
        Text(title,modifier=Modifier.weight(1f),fontSize=17.sp,fontWeight=FontWeight.SemiBold)
        if(more.isNotBlank())TextButton(onClick=show,contentPadding=PaddingValues(horizontal=4.dp),
            colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){
            Text(more,fontSize=13.sp)
            CalmGlyph("forward",Modifier.size(15.dp))
        }
    }
}

@Composable
private fun RecentList(visits:List<Visit>,open:(Visit)->Unit){
    var expanded by rememberSaveable{mutableStateOf(false)}
    Column {
        Heading("最近打开",when{ visits.size<=5 -> ""; expanded -> "收起"; else -> "查看全部" }){ expanded=!expanded }
        if(visits.isEmpty()) Text("打开资料后，可以从这里接着读。",color=CalmMuted,fontSize=14.sp)
        visits.take(if(expanded)10 else 5).forEach { visit ->
            Row(Modifier.fillMaxWidth().clickable{open(visit)}.padding(vertical=11.dp),
                verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(11.dp)){
                val accent=when(visit.icon){"file" -> Color(0xFFC24D38);"mic" -> Color(0xFF158372);else -> CalmBlue}
                Surface(Modifier.size(36.dp),color=accent.copy(alpha=.085f),contentColor=accent,shape=RoundedCornerShape(11.dp)){
                    Box(contentAlignment=Alignment.Center){CalmGlyph(visit.icon,Modifier.size(19.dp))}
                }
                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)){
                    Text(visit.name,fontSize=15.sp,lineHeight=21.sp,maxLines=2,overflow=TextOverflow.Ellipsis)
                    Text(visit.detail,fontSize=12.sp,color=CalmMuted,maxLines=1,overflow=TextOverflow.Ellipsis)
                }
                if(visit.time>0)Text(relativeNoteTime(visit.time/1000.0),color=CalmMuted,fontSize=12.sp)
            }
            CalmDivider()
        }
    }
}

@Composable
private fun DailyLessons(client:Client,zone:ZoneId,wide:Boolean,week:()->Unit,choose:(JSONObject)->Unit,read:(JSONObject)->Unit) {
    val context=LocalContext.current
    val capture by Recorder.captureState.collectAsState()
    var now by remember { mutableLongStateOf(System.currentTimeMillis()/1000) }
    LaunchedEffect(Unit){while(true){delay(15_000); now=System.currentTimeMillis()/1000}}
    fun at(sec:Long)=Instant.ofEpochSecond(sec).atZone(zone)
    val today=at(now).toLocalDate()
    val meetings=remember(client.timetable){
        client.timetable.filterNot{it.optBoolean("cancelled")}.sortedBy{it.optLong("starts")}
    }
    val inDay=meetings.filter{at(it.optLong("starts")).toLocalDate()==today}
    val next=meetings.firstOrNull{it.optLong("ends")>now}
    val show=when{
        !wide -> listOfNotNull(next?:inDay.lastOrNull())
        inDay.isNotEmpty() -> inDay
        next!=null -> meetings.filter{at(it.optLong("starts")).toLocalDate()==at(next.optLong("starts")).toLocalDate()}
        else -> emptyList()
    }
    Column{
        val day=show.firstOrNull()?.let{at(it.optLong("starts"))}
        val heading=if(day==null||day.toLocalDate()==today)"今日课表"
            else day.format(DateTimeFormatter.ofPattern("M 月 d 日 EEE",Locale.CHINA))
        Heading(heading,"本周",week)
        if(show.isEmpty())Text(when{
            client.timetableNotice.isNotBlank()->"课表暂时无法同步"
            client.timetableBusy->"正在同步课表…"
            meetings.isEmpty()->"还没有课表，可以从本周课表导入。"
            else->"今天没有安排课程。"
        },Modifier.padding(vertical=10.dp),color=CalmMuted,fontSize=14.sp)
        show.forEach{lesson->
            val start=lesson.getLong("starts")
            val end=lesson.getLong("ends")
            val current=now in start until end
            val canRecord=now in minOf(start-15*60,lesson.classLead().takeIf{it>0}?:start) until end &&
                    capture.phase==CapturePhase.IDLE
            val detail=when{
                current->"上课中"
                now>=end->"已结束"
                start-now<=3600 -> ((start-now+59)/60).toString()+" 分钟后上课"
                else -> ""
            }
            Row(Modifier.fillMaxWidth().heightIn(min=58.dp).padding(vertical=6.dp),verticalAlignment=Alignment.CenterVertically){
                Row(Modifier.weight(1f).clickable{choose(lesson)}.padding(vertical=5.dp),
                    horizontalArrangement=Arrangement.spacedBy(12.dp),verticalAlignment=Alignment.CenterVertically){
                    Text(at(start).format(DateTimeFormatter.ofPattern("HH:mm")),fontSize=15.sp,color=if(now>=end)CalmMuted else CalmBlue)
                    Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)){
                        Text(lesson.getString("course"),fontSize=15.sp,fontWeight=FontWeight.Medium,maxLines=2,overflow=TextOverflow.Ellipsis)
                        Text(listOfNotNull(lesson.optionalText("location"),detail.takeIf{it.isNotBlank()}).joinToString(" · ").ifBlank{
                            "至 "+at(end).format(DateTimeFormatter.ofPattern("HH:mm"))
                        },fontSize=12.sp,color=CalmMuted,maxLines=2,overflow=TextOverflow.Ellipsis)
                    }
                }
                if(canRecord)OutlinedButton(onClick={context.startActivity(lessonAction(context,lesson,true))},
                    contentPadding=PaddingValues(horizontal=10.dp),shape=RoundedCornerShape(12.dp)){
                    CalmGlyph("mic",Modifier.size(16.dp));Spacer(Modifier.width(4.dp));Text("开始录音",fontSize=13.sp)
                }
            }
            if(current)lessonMaterial(lesson,client.files)?.let{file->
                TextButton(onClick={read(file.studySource())},contentPadding=PaddingValues(horizontal=6.dp)){
                    Text("打开课件",fontSize=13.sp)
                }
            }
            CalmDivider()
        }
    }
}

@Composable
internal fun ShelfHeading(terms:List<String>,selectedTerm:String,chooseTerm:(String)->Unit,layout:Int,
                          chooseStyle:(Int)->Unit) {
    var termOpen by remember{mutableStateOf(false)}
    var styleOpen by remember{mutableStateOf(false)}
    val styles=listOf("书架","列表","紧凑")
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
        Text("我的课程",fontSize=17.sp,fontWeight=FontWeight.SemiBold)
        Spacer(Modifier.weight(1f))
        if(terms.size>1)Box(Modifier.widthIn(max=135.dp)){
            TextButton(onClick={termOpen=true},colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),
                contentPadding=PaddingValues(6.dp)){
                Text(if(selectedTerm=="__ALL__")"全部学期" else selectedTerm,Modifier.weight(1f,false),
                     maxLines=1,fontSize=13.sp,overflow=TextOverflow.Ellipsis)
                CalmGlyph("chevron-down",Modifier.size(16.dp))
            }
            DropdownMenu(expanded=termOpen,onDismissRequest={termOpen=false}){
                (terms+"__ALL__").forEach{t->DropdownMenuItem(text={Text(if(t=="__ALL__")"全部学期" else t)},
                    onClick={chooseTerm(t);termOpen=false})}
            }
        }
        Box {
            TextButton(onClick={styleOpen=true},colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),
                contentPadding=PaddingValues(6.dp)){
                Text(styles.getOrElse(layout){"书架"},fontSize=13.sp)
                CalmGlyph("chevron-down",Modifier.size(16.dp))
            }
            DropdownMenu(expanded=styleOpen,onDismissRequest={styleOpen=false}){
                styles.forEachIndexed{i,name->DropdownMenuItem(text={Text(name)},onClick={chooseStyle(i);styleOpen=false})}
            }
        }
    }
}
