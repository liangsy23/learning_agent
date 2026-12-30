package dev.learning.agent

import android.app.AlarmManager
import android.app.NotificationManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.*
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters

@Composable internal fun LessonNavigation(client:Client,open:(String)->Unit,manage:()->Unit){
    val item=client.weekTarget?:return
    val zone=client.studyZone
    val first=TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)
    var offset by rememberSaveable(item.optString("id")) {
        val day=Instant.ofEpochSecond(item.getLong("starts")).atZone(zone).toLocalDate()
        mutableIntStateOf(ChronoUnit.WEEKS.between(LocalDate.now(zone).with(first),day.with(first)).toInt())
    }
    QuickWeek(client,offset,{offset=it},choose={key->
        val lesson=client.timetable.find{it.optString("id")==key}
        if(lesson!=null){client.weekTarget=null;open(key)}
    },manage={client.weekTarget=null;manage()},close={client.weekTarget=null},target=item.getString("lesson_id"))
}

@Composable internal fun CourseMeeting(client:Client,course:String,id:String){
    val lesson=client.timetable.find{it.optString("course_id")==course&&it.optString("id")==id&&!it.optBoolean("cancelled")}?:return
    val context=LocalContext.current
    val capture by Recorder.captureState.collectAsState()
    val now=System.currentTimeMillis()/1000
    Surface(color=Color(0xfff1f6ff),shape=RoundedCornerShape(12.dp),modifier=Modifier.padding(horizontal=16.dp)){
        Row(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=8.dp),verticalAlignment=Alignment.CenterVertically){
            Column(Modifier.weight(1f)){
                val label=if(lesson.has("change"))"本次调课" else "本节课"
                Text(label+" · "+lesson.classTime("starts","M月d日 E HH:mm")+"–"+lesson.classTime("ends"),
                    fontWeight=FontWeight.Medium,color=Color(0xff20426a),fontSize=14.sp)
                Text(lesson.optionalText("location")?:"教室待定",color=CalmMuted,fontSize=14.sp)
            }
            val start=lesson.classLead().takeIf { it>0L }?:lesson.optLong("starts")
            if(now in start until lesson.optLong("ends")&&capture.phase==CapturePhase.IDLE){
                TextButton(onClick={context.startActivity(lessonAction(context,lesson,true))}){Text("开始录音")}
            }
        }
    }
}

internal fun reminderDescription(item:JSONObject):String {
    val stamp=item.optString("remind_when")
    return (if(stamp.substringBefore(" ")==item.optString("when").substringBefore(" "))
        stamp.takeLast(5) else stamp)+" 提醒"
}

@Composable private fun LessonDelivery(client:Client,item:JSONObject){
    val context=LocalContext.current
    val id=item.getString("lesson_id")
    val lifecycle by LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
    val local=client.timetable.firstOrNull{it.optString("id")==id}
    val synced=local?.optJSONObject("change")?.optString("id")==item.getString("id")
    val manager=context.getSystemService(NotificationManager::class.java)
    val permitted=remember(lifecycle) {
        manager.areNotificationsEnabled()&&manager.getNotificationChannel("classes")?.importance!=NotificationManager.IMPORTANCE_NONE
    }
    val precise=remember(lifecycle) { Build.VERSION.SDK_INT<31||context.getSystemService(AlarmManager::class.java).canScheduleExactAlarms() }
    val armed=remember(local,lifecycle){id in Classes(context).prefs.getStringSet("armed",emptySet()).orEmpty()}
    val label=when{
        !synced&&client.lessonSyncFailed->"课表已改，手机还没同步。点此重试"
        !synced->"正在同步到本机…"
        !permitted->"手机通知未开启，点此设置"
        !armed->"已随课表保存，临近时在手机排程"
        !precise->"本机已同步，未允许准时提醒，可能延迟"
        else->"本机已设置提醒"
    }
    if(synced&&permitted&&precise||(!synced&&!client.lessonSyncFailed)){
        Text(label,fontSize=13.sp,color=CalmMuted)
    }else{
        TextButton(onClick={
            if(!synced)client.refreshLessonPlan()
            else{
                val settings=if(!permitted)Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,context.packageName)
                    else if(Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,Uri.parse("package:"+context.packageName))
                    else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+context.packageName))
                runCatching{context.startActivity(settings)}.onFailure{
                    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+context.packageName)))
                }
            }
        },contentPadding=PaddingValues(0.dp)){Text(label,fontSize=13.sp)}
    }
}

@Composable internal fun LessonChange(client:Client,item:JSONObject,brief:Boolean=false,changed:()->Unit={}){
    val id=item.optionalText("id")?:return
    val scope=rememberCoroutineScope()
    var busy by remember(id){mutableStateOf(false)}
    var done by remember(id){mutableStateOf(false)}
    var error by remember(id){mutableStateOf("")}
    val status=item.optString("state")
    if(done || status=="undone"){Text("已撤销本次调课，课表与提醒已恢复。",color=CalmMuted);return}
    if(status=="changed"){Text("之后又有变动，请以最新课表为准。",color=CalmMuted);return}
    val active=status=="applied"&&item.getLong("starts")>System.currentTimeMillis()/1000
    Surface(Modifier.fillMaxWidth().padding(vertical=10.dp),color=Color(0xfff3f7ff),shape=RoundedCornerShape(16.dp)){
        Column(Modifier.fillMaxWidth().padding(horizontal=16.dp,vertical=14.dp),verticalArrangement=Arrangement.spacedBy(4.dp)){
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                CalmGlyph("calendar",Modifier.size(18.dp))
                Text(item.getString("course"),fontSize=15.sp,fontWeight=FontWeight.Medium)
            }
            Text("原定 "+item.getString("old_when"),Modifier.padding(top=6.dp),color=CalmMuted,fontSize=14.sp)
            Text(item.getString("when"),fontWeight=FontWeight.SemiBold,color=Color(0xff183b65),fontSize=18.sp)
            Text(listOfNotNull(item.optionalText("room")?:"教室待定",if(item.optLong("lead")>0L)reminderDescription(item) else null)
                .joinToString("　·　"),fontSize=14.sp,color=Color(0xff35587a))
            if(!brief && active && item.optLong("lead")>0L)LessonDelivery(client,item)
            if(status=="ended")Text("这节课已结束",fontSize=13.sp,color=CalmMuted)
            Row(horizontalArrangement=Arrangement.spacedBy(8.dp),verticalAlignment=Alignment.CenterVertically){
                FilledTonalButton(onClick={client.weekTarget=item;client.refreshLessonPlan()},shape=RoundedCornerShape(10.dp),
                    colors=ButtonDefaults.filledTonalButtonColors(containerColor=Color(0xffe2edff),contentColor=CalmBlue)){
                    Text("查看课表")
                }
                if(active)TextButton(enabled=!busy,onClick={
                    busy=true
                    scope.launch{
                        try{
                            client.apiCall("classroom/changes/$id/undo","POST",JSONObject())
                            done=true
                            client.refreshLessonPlan()
                            client.refreshIdleChat()
                            changed()
                        }catch(e:CancellationException){throw e}
                        catch(e:Exception){error=e.message?:"未能恢复，请刷新课表。"}
                        finally{busy=false}
                    }
                }){Text(if(busy)"恢复中…" else "撤销修改",color=CalmMuted)}
            }
            if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error,fontSize=14.sp)
        }
    }
}
