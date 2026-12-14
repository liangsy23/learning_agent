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

/** A wakeup is not a delivery. The authenticated client still checks current
 * quiet hours, pauses, cancellation and revision before posting anything. */
internal class ReminderAlarms(private val context: Context) {
    private val prefs = context.getSharedPreferences("learning-reminders", Context.MODE_PRIVATE)
    private val alarm = context.getSystemService(AlarmManager::class.java)
    private val notifications = context.getSystemService(android.app.NotificationManager::class.java)
    private fun pending(id: String) = PendingIntent.getBroadcast(context, 0,
        Intent(context, ReminderAlarm::class.java).setData(Uri.parse("learning-reminder:$id")),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    private fun ids(): List<String> {
        val stored = JSONArray(prefs.getString("ids", "[]"))
        return List(stored.length()) { stored.getString(it) }
    }

    fun clear() {
        ids().forEach { alarm.cancel(pending(it)) }
        prefs.edit().clear().commit()
    }

    fun canNotify() = notifications.areNotificationsEnabled() &&
        notifications.getNotificationChannel(ADVICE_CHANNEL)?.importance != android.app.NotificationManager.IMPORTANCE_NONE

    fun canScheduleExact() = Build.VERSION.SDK_INT < 31 || alarm.canScheduleExactAlarms()

    fun registration(goal: JSONObject): String? {
        val key = goal.optString("goal_id")
        val time = goal.optLong("notify_at")
        return if (time > 0 && prefs.getLong("at:$key", 0L) == time &&
            prefs.getLong("edition:$key", 0L) == goal.optLong("remind_at")
        ) prefs.getString("state:$key", null) else null
    }

    /** Called while holding Classes' account lock. Return only actual registrations. */
    fun replace(goals: List<JSONObject>): JSONArray {
        val now = System.currentTimeMillis()
        val future = goals.filter {
            !it.optBoolean("paused") && !it.optBoolean("completed") &&
                it.optLong("notify_at", it.optLong("remind_at")) * 1000 > now
        }
        val next = future.map { it.getString("id") }.toSet()
        (ids() - next).forEach { alarm.cancel(pending(it)) }
        val edit = prefs.edit().clear()
        val reports = JSONArray()
        for (goal in future) {
            val key = goal.getString("id")
            val time = goal.optLong("notify_at", goal.getLong("remind_at"))
            val pi = pending(key)
            val exact = canScheduleExact() && try {
                alarm.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time * 1000, pi)
                true
            } catch (_: SecurityException) { false }
            if (!exact) alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time * 1000, pi)
            val state = if (!canNotify()) "blocked" else if (exact) "exact" else "approximate"
            edit.putLong("at:$key", time).putLong("edition:$key", goal.getLong("remind_at"))
                .putString("state:$key", state)
            if (goal.has("notify_at") && (goal.optString("delivery") != state || goal.optLong("registered_at") < now / 1000 - 86400)) {
                reports.put(JSONObject().put("goal_id", key).put("edition", goal.getLong("remind_at"))
                    .put("notify_at", time).put("state", state))
            }
        }
        edit.putString("ids", JSONArray(next.toList()).toString()).commit()
        return reports
    }
}

class ReminderAlarm : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val account = Classes(context)
        if (account.identity.isNotEmpty()) account.reminderJob()
    }
}
