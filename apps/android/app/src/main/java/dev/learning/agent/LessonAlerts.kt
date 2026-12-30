package dev.learning.agent

import android.app.*
import android.content.*
import android.net.Uri
import android.os.Build
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

internal const val EARLY_CLASS = "dev.learning.agent.LESSON_SOON"
internal const val OPEN_CLASS = "dev.learning.agent.SHOW_LESSON"
internal const val RECORD_CLASS = "dev.learning.agent.RECORD_LESSON"
internal const val LESSON_VERSION = "lesson.version"

internal fun JSONObject.studyZone(): ZoneId = runCatching { ZoneId.of(getString("timezone")) }
    .getOrDefault(ZoneId.of("Asia/Shanghai"))

internal fun JSONObject.classTime(field: String = "starts", pattern: String = "HH:mm"): String =
    Instant.ofEpochSecond(optLong(field)).atZone(studyZone())
        .format(DateTimeFormatter.ofPattern(pattern, Locale.CHINA))

internal fun JSONObject.classLead(): Long {
    val change = optJSONObject("change") ?: return 0L
    val lead = change.optLong("lead")
    val at = change.optLong("remind_at")
    if (lead !in 1L..180L || optLong("starts") - at != lead * 60L) return 0L
    return at
}

internal fun JSONObject.classVersion() = listOf(
    optString("id"), optLong("revision"), optLong("starts"), optLong("ends"), classLead(),
    optString("location"), optBoolean("cancelled")
).joinToString(":")

internal fun JSONObject.matchesIntent(intent: Intent): Boolean {
    val expected = intent.getStringExtra(LESSON_VERSION)
    return if (expected == null) !has("change") else expected == classVersion()
}

internal fun lessonAction(context:Context, item:JSONObject, record:Boolean): Intent =
    Intent(context, if (record) ConfirmLesson::class.java else MainActivity::class.java)
        .setAction(if(record) RECORD_CLASS else OPEN_CLASS)
        .setData(Uri.fromParts("lesson", item.getString("id"), item.classVersion()))
        .putExtra(LESSON_VERSION, item.classVersion())
        .apply { if(!record) addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP) }

internal fun Classes.announced(item:JSONObject): Boolean =
    item.classVersion() in prefs.getStringSet("announced", emptySet()).orEmpty()

/** Never arm the microphone early. The regular lesson alarm retains its original recording policy. */
internal fun Classes.syncAdvance(
    old:Map<String,JSONObject>, next:Map<String,JSONObject>, upcoming:Set<String>, restore:Boolean
){
    val alarms=context.getSystemService(AlarmManager::class.java)
    fun ticket(id:String)=PendingIntent.getBroadcast(
        context,0,Intent(context,LessonAlarm::class.java).setAction(EARLY_CLASS).setData(Uri.fromParts("lesson",id,null)),
        PendingIntent.FLAG_IMMUTABLE)
    val was=prefs.getStringSet("earlyAlarms",emptySet()).orEmpty().toSet()
    val shown=prefs.getStringSet("announced",emptySet()).orEmpty().filterTo(mutableSetOf()) {
        val item=next[it.substringBefore(':')]
        item!=null && item.classVersion()==it && item.optLong("ends")*1000>System.currentTimeMillis()
    }
    val active=upcoming.filterTo(mutableSetOf()){ id->
        val item=next.getValue(id)
        item.classLead()>0 && item.classVersion() !in shown
    }
    for(id in was-active)alarms.cancel(ticket(id))
    for(id in active){
        val item=next.getValue(id)
        if(!restore && id in was && item.classVersion()==old[id]?.classVersion())continue
        armClassClock(alarms,item.classLead()*1000,ticket(id))
    }
    prefs.edit().putStringSet("announced",shown).putStringSet("earlyAlarms",active).apply()
}

internal fun armClassClock(alarms:AlarmManager, at:Long, intent:PendingIntent) {
    if(Build.VERSION.SDK_INT<31 || alarms.canScheduleExactAlarms()){
        try { alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,intent);return }
        catch(_:SecurityException){ /* The user may revoke exact alarms after the check. */ }
    }
    alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,intent)
}

class LessonAlarm : BroadcastReceiver() {
    override fun onReceive(context: Context,intent: Intent){
        val c=Classes(context.applicationContext)
        if(intent.action==Intent.ACTION_BOOT_COMPLETED ||
           intent.action==AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED ||
           intent.action==Intent.ACTION_MY_PACKAGE_REPLACED){
            c.rearmCached(restore=true)
            return
        }
        val id=intent.data?.schemeSpecificPart ?: return
        val early=intent.action==EARLY_CLASS
        val before=c.lesson(id)
        if(before==null){c.rearmCached(delivered=id);return}
        val pending=goAsync()
        kotlin.concurrent.thread(name="lesson-alert") {
            try {
                // A change made on another device may invalidate an alarm that the OS has already queued.
                val online=runCatching { ClassSync(c).refreshLessons(quick=true) }.isSuccess
                synchronized(Classes::class.java) {
                    if(!early)c.rearmCached(delivered=id)
                    val item=c.lesson(id) ?: return@synchronized
                    val now=System.currentTimeMillis()/1000
                    if(before.classVersion()!=item.classVersion())return@synchronized
                    if(early){
                        if(item.classLead()==0L || now<item.classLead() || c.announced(item))return@synchronized
                    }else{
                        if(now<item.getLong("starts"))return@synchronized
                        if(canAutoRecord(c.automaticRecording, Recorder.captureState.value.phase,
                            context.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)==android.content.pm.PackageManager.PERMISSION_GRANTED,
                            Build.VERSION.SDK_INT<30 || MainActivity.visible)) {
                            try {
                                context.startForegroundService(Recorder.automaticIntent(context,id).putExtra(LESSON_VERSION,item.classVersion()))
                                return@synchronized
                            } catch(_:RuntimeException){ /* The OS may have withdrawn the foreground exemption. */ }
                        }
                        if(c.announced(item))return@synchronized
                    }
                    if(Recorder.captureState.value.phase!=CapturePhase.IDLE &&
                        Recorder.captureState.value.course==item.optString("course"))return@synchronized
                    promptRecording(c,item,online)
                }
            } finally { pending.finish() }
        }
    }
}

internal fun promptRecording(c:Classes,item:JSONObject,online:Boolean=true){
    val context=c.context
    val id=item.getString("id")
    if(!c.manager.areNotificationsEnabled()||
        c.manager.getNotificationChannel("classes")?.importance==NotificationManager.IMPORTANCE_NONE)return
    val record=PendingIntent.getActivity(context,0,lessonAction(context,item,true),PendingIntent.FLAG_IMMUTABLE)
    val view=PendingIntent.getActivity(context,0,lessonAction(context,item,false),PendingIntent.FLAG_IMMUTABLE)
    val early=item.getLong("starts")>System.currentTimeMillis()/1000
    val title=item.getString("course")+if(early)"即将上课" else "上课时间到了"
    val where=item.classTime()+"　"+(item.optionalText("location")?:"地点待定")
    val adjustment=item.optJSONObject("change")
    val from=adjustment?.optString("old_when")?.substringAfter(" ").orEmpty()
    val detail=listOfNotNull(if(from.isNotBlank())"本次由 $from 调至今天" else null,
        if(!online)"离线课表" else null,if(!early && c.automaticRecording)"自动录音未启动" else null).joinToString(" · ")
    val text=if(detail.isBlank())where else "$where\n$detail"
    val notice=Notification.Builder(context,"classes").setSmallIcon(R.drawable.ic_alan_notification)
        .setContentTitle(title).setContentText(text.replace("\n"," · ")).setContentIntent(view)
        .setStyle(Notification.BigTextStyle().bigText(text)).setCategory(Notification.CATEGORY_EVENT)
        .setAutoCancel(true).setOnlyAlertOnce(true)
        .setTimeoutAfter((item.getLong("ends")*1000-System.currentTimeMillis()).coerceAtLeast(1000L))
        .addAction(Notification.Action.Builder(null,"开始录音",record).build())
        .addAction(Notification.Action.Builder(null,"查看课程",view).build()).build()
    try {
        c.manager.notify(id,1,notice)
        if(item.classLead()>0L){
            val prior=c.prefs.getStringSet("announced",emptySet()).orEmpty()
            c.prefs.edit().putStringSet("announced",prior+item.classVersion()).apply()
        }
    } catch(_:SecurityException){ /* Permission changed while preparing the notification. */ }
}
