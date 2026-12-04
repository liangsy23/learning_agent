package dev.learning.agent

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject

/** Local alarms wake the existing authenticated sync, which rechecks pause/quiet settings. */
internal class ReminderAlarms(private val context:Context) {
 private val prefs=context.getSharedPreferences("learning-reminders",Context.MODE_PRIVATE)
 private val alarm=context.getSystemService(AlarmManager::class.java)
 private fun pending(id:String)=PendingIntent.getBroadcast(context,0,Intent(context,ReminderAlarm::class.java).setData(Uri.parse("learning-reminder:$id")),PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
 fun clear(){JSONArray(prefs.getString("ids","[]")).let{ids->for(i in 0 until ids.length())alarm.cancel(pending(ids.getString(i)))};prefs.edit().clear().commit()}
 fun replace(goals:List<JSONObject>){
  val before=JSONArray(prefs.getString("ids","[]"));val active=goals.filter{!it.optBoolean("paused")&&!it.optBoolean("completed")&&it.optLong("remind_at")>System.currentTimeMillis()/1000}
  for(i in 0 until before.length())if(active.none{it.optString("id")==before.getString(i)})alarm.cancel(pending(before.getString(i)))
  active.forEach{g->val time=g.getLong("remind_at")*1000;val pi=pending(g.getString("id"));if(Build.VERSION.SDK_INT<31||alarm.canScheduleExactAlarms())alarm.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,time,pi)else alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,time,pi)}
  prefs.edit().putString("ids",JSONArray(active.map{it.getString("id")}).toString()).commit()
 }
}
class ReminderAlarm:BroadcastReceiver(){override fun onReceive(context:Context,intent:Intent){Classes(context).jobs()}}
