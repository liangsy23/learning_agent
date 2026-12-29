package dev.learning.agent

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable
internal fun ReminderReceipt(client: Client, goal: JSONObject, showGoal: ((String) -> Unit)? = null) {
    val context = LocalContext.current
    val id = goal.optionalText("goal_id") ?: goal.getString("id")
    val delivery = goal.optString("delivery")
    val due = goal.optLong("remind_at")
    val notify = goal.optLong("notify_at")
    val alarms = remember(context) { ReminderAlarms(context) }
    val registration = remember(id, notify, client.reminderRevision) { alarms.registration(goal) }
    val canNotify = remember(client.reminderRevision, delivery) { alarms.canNotify() }
    val exactAllowed = remember(client.reminderRevision, delivery) { alarms.canScheduleExact() }
    var requested by remember(id) { mutableStateOf(false) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        client.refreshReminders()
    }
    val zone = runCatching { ZoneId.of(goal.optString("timezone")) }.getOrDefault(ZoneId.of("Asia/Shanghai"))
    val clock = DateTimeFormatter.ofPattern("M月d日 HH:mm", Locale.CHINA).withZone(zone)
    val zoneName = if (zone.id == "Asia/Shanghai") "北京时间" else zone.id
    val online = delivery in setOf("waiting", "exact", "approximate", "blocked")
    val status = when (delivery) {
        "removed" -> "这项提醒已移除"
        "invalid" -> "这项提醒的时间无效，请重新设置"
        "paused" -> "这项提醒已暂停"
        "completed" -> "这件事已完成"
        "posted" -> "安卓系统已发出通知"
        "rest" -> "提醒落在休息时段，手机不会通知"
        "disabled" -> "阿蓝的安卓提醒已关闭"
        "expired" -> "已过提醒有效期"
        else -> when {
            !canNotify -> "已保存，手机通知还没开启"
            registration == "exact" -> "本机已登记，到点联网核对后通知"
            registration == "approximate" -> "本机已登记，系统可能延迟通知"
            else -> "已保存，等待本机同步"
        }
    }
    fun settings(intent: Intent) {
        runCatching { context.startActivity(intent) }.onFailure {
            runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:" + context.packageName))) }
        }
    }
    Surface(color = Color.White, shape = MaterialTheme.shapes.medium,
        modifier = Modifier.fillMaxWidth().testTag("reminder-$id")) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            if (showGoal!=null && goal.optString("title").isNotBlank()) Text(goal.getString("title"), fontWeight = FontWeight.Medium)
            if (due > 0) {
                Text("$zoneName " + clock.format(Instant.ofEpochSecond(due)), fontSize = 14.sp, color = CalmBlue)
            }
            if (notify > due) Text("安静时段结束后提醒 · " + clock.format(Instant.ofEpochSecond(notify)), fontSize = 14.sp)
            Text(status, color = CalmMuted, fontSize = 14.sp)
            if (delivery != "removed") Row {
                if(showGoal!=null) TextButton(onClick = { showGoal(id) }) { Text("查看事项") }
                when {
                    online && !canNotify -> TextButton(onClick = {
                        if (Build.VERSION.SDK_INT >= 33 && !requested && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                            requested = true
                            permission.launch(Manifest.permission.POST_NOTIFICATIONS)
                        } else {
                            val intent = if (context.getSystemService(android.app.NotificationManager::class.java).areNotificationsEnabled())
                                Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_CHANNEL_ID, ADVICE_CHANNEL)
                            else Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                            settings(intent.putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
                        }
                    }) { Text("开启通知") }
                    online && !exactAllowed && Build.VERSION.SDK_INT >= 31 ->
                        TextButton(onClick = { settings(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                            Uri.parse("package:" + context.packageName))) }) { Text("允许准时提醒") }
                    online && registration == null -> TextButton(onClick = client::refreshReminders) { Text("重新同步") }
                }
            }
        }
    }
}
