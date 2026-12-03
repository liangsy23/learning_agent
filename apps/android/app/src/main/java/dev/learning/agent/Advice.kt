package dev.learning.agent

import android.app.*
import android.content.Intent
import android.media.MediaPlayer
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

internal const val ADVICE_CHANNEL = "learning-advice"

internal fun Classes.clearAdvice() {
    manager.activeNotifications
        .filter { it.notification.channelId == ADVICE_CHANNEL }
        .forEach { manager.cancel(it.tag, it.id) }
    prefs.edit().remove("postedAdvice").commit()
}

// A stable system notification tag and a durable local receipt make ACK retries silent.
internal fun Classes.postAdvice(rows: JSONArray, subject: String): List<Pair<String, Int>> =
    synchronized(Classes::class.java) {
        if (identity != subject || subject.isEmpty()) return@synchronized emptyList()
        manager.createNotificationChannel(
            NotificationChannel(ADVICE_CHANNEL, "学习建议", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val active = mutableSetOf<String>()
        val old = prefs.getStringSet("postedAdvice", emptySet()).orEmpty()
        val receipts = mutableListOf<Pair<String, Int>>()
        val posted = mutableSetOf<String>()
        for (i in 0 until rows.length()) {
            val row = rows.getJSONObject(i)
            val id = row.getString("id")
            val edition = row.getInt("edition")
            val key = "$id:$edition"
            val lifetime = row.getLong("expires") * 1000 - System.currentTimeMillis()
            if (lifetime <= 0) continue
            active.add(key)
            if (key in old) posted.add(key)
            if (row.getBoolean("acknowledged")) continue
            if (
                !manager.areNotificationsEnabled() ||
                    manager.getNotificationChannel(ADVICE_CHANNEL).importance ==
                        NotificationManager.IMPORTANCE_NONE
            )
                continue
            if (key !in posted) {
                val intent =
                    Intent(context, MainActivity::class.java)
                        .setAction(ADVICE_CHANNEL)
                        .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                val pi =
                    PendingIntent.getActivity(context, 81, intent, PendingIntent.FLAG_IMMUTABLE)
                manager.notify(
                    key,
                    4,
                    Notification.Builder(context, ADVICE_CHANNEL)
                        .setSmallIcon(android.R.drawable.ic_dialog_info)
                        .setContentTitle(row.getString("course"))
                        .setContentText(
                            if (row.getString("kind") == "preview") "查看课前预习建议" else "查看课后巩固建议"
                        )
                        .setContentIntent(pi)
                        .setAutoCancel(true)
                        .setOnlyAlertOnce(true)
                        .setTimeoutAfter(lifetime)
                        .build(),
                )
                posted.add(key)
            }
            receipts.add(id to edition)
        }
        manager.activeNotifications
            .filter { it.notification.channelId == ADVICE_CHANNEL && it.tag !in active }
            .forEach { manager.cancel(it.tag, it.id) }
        prefs.edit().putStringSet("postedAdvice", posted).commit()
        receipts
    }

@Composable
fun AdviceInbox(
    client: Client,
    back: () -> Unit,
    openWorkspace: (JSONObject) -> Unit,
    download: (Asset) -> Unit,
    askInChat: (String) -> Unit = {},
) {
    var showSettings by remember { mutableStateOf(false) }
    val settings = client.adviceSettings
    if (showSettings && settings != null) {
        AdviceSettings(
            settings,
            onDismiss = { showSettings = false },
            onSave = client::saveAdviceSettings,
        )
    }
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    DisposableEffect(player) {
        val saved = player
        onDispose { saved?.release() }
    }
    Column(Modifier.fillMaxSize().padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("帮你跟进", style = MaterialTheme.typography.titleLarge)
                Text("后台守护与主动学习建议", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            TextButton(onClick = client::loadAdvice, enabled = !client.busy) { Text("刷新") }
            TextButton(
                enabled = settings != null && !client.busy,
                onClick = { showSettings = true },
            ) {
                Text("提醒设置")
            }
        }
        if (client.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (client.notice.isNotBlank()) Text(client.notice)

        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 12.dp)) {
            if (client.adviceGoals.isNotEmpty()) {
                item {
                    Text("后台持续跟进中", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                items(client.adviceGoals, key = { it.getString("id") }) { goal ->
                    val steps = goal.optJSONArray("steps") ?: JSONArray()
                    val doneCount = (0 until steps.length()).count { steps.getJSONObject(it).optBoolean("done") }
                    OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                        Row(
                            Modifier.fillMaxWidth().padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(goal.optString("title"), style = MaterialTheme.typography.titleSmall)
                                Text("已完成 $doneCount/${steps.length()} 步", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                for (i in 0 until steps.length()) {
                                    val done = steps.getJSONObject(i).optBoolean("done")
                                    Surface(
                                        onClick = { client.toggleGoalStep(goal.getString("id"), i) },
                                        shape = CircleShape,
                                        color = if (done) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.secondaryContainer,
                                        modifier = Modifier.size(26.dp),
                                    ) {
                                        Box(contentAlignment = Alignment.Center) {
                                            Text(
                                                "${i + 1}",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = if (done) Color.White else MaterialTheme.colorScheme.onSecondaryContainer,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            item {
                Text("今日主动建议", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }

            if (client.adviceLoaded && client.advice.isEmpty() && !client.busy && client.notice.isBlank()) {
                item {
                    OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                        Text(
                            "当前没有需要处理的学习建议，你可以安心按自己的节奏学习。",
                            modifier = Modifier.padding(14.dp),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            items(client.advice, key = { it.getString("id") }) { row ->
                val course = row.getString("course")
                val src = row.getJSONObject("citation")
                val ref = Citation(
                    src.getString("recording_id"),
                    src.getLong("start_ms"),
                    course,
                    src.getString("quote"),
                    if (src.isNull("material_id")) null else src.getString("material_id"),
                    src.optString("chapter"),
                )
                OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Surface(color = Color(0xFFFCF0D5), shape = RoundedCornerShape(999.dp)) {
                                Text(
                                    "依据：${row.getString("reason")}",
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = Color(0xFF8B4C0B),
                                )
                            }
                        }
                        Text(
                            "$course · " + if (row.getString("kind") == "preview") "课前预习" else "课后巩固",
                            style = MaterialTheme.typography.labelLarge,
                            color = MaterialTheme.colorScheme.primary,
                        )
                        Text(row.getString("body"), style = MaterialTheme.typography.bodyMedium)
                        Text("课堂原句：“${src.getString("quote")}”", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)

                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Button(
                                onClick = {
                                    val source = JSONObject(src.toString()).put("course", course)
                                    if (!src.isNull("material_id"))
                                        source
                                            .put("asset_id", src.getString("material_id"))
                                            .put(
                                                "page",
                                                Regex("""(\d+)$""")
                                                    .find(src.optString("chapter"))
                                                    ?.value
                                                    ?.toIntOrNull() ?: 1,
                                            )
                                    openWorkspace(source)
                                },
                                shape = RoundedCornerShape(999.dp),
                            ) {
                                Text("在工作空间学习")
                            }
                            OutlinedButton(
                                onClick = { askInChat("继续聊聊《$course》的这条建议：${row.getString("body")}") },
                                shape = RoundedCornerShape(999.dp),
                            ) {
                                Text("跟助手聊聊")
                            }
                        }

                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                            TextButton(onClick = { player = client.playCitation(ref) }) {
                                Text("▶ 播放出处 · ${ref.milliseconds / 1000} 秒")
                            }
                            client.files.find { it.id == ref.material }?.let { asset ->
                                TextButton(onClick = { download(asset) }) {
                                    Text(ref.chapter.ifBlank { "保存课件" })
                                }
                            }
                        }

                        if (row.getString("state") == "published") {
                            val canDefer =
                                row.optLong("expires", Long.MAX_VALUE) >
                                    System.currentTimeMillis() / 1000L + 3600L
                            val actions = listOf("seen" to "已查看", "later" to "一小时后", "ignore" to "忽略")
                            Row {
                                actions.filter { (action, _) -> action != "later" || canDefer }.forEach { (action, label) ->
                                    TextButton(
                                        enabled = !client.busy,
                                        onClick = { client.adviceAction(row, action) },
                                    ) {
                                        Text(label)
                                    }
                                }
                            }
                        } else {
                            Text(
                                if (row.getString("state") == "seen") "已查看" else "已忽略",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }

            settings?.let { s ->
                val qFrom = s.optInt("quiet_from", 22)
                val qTo = s.optInt("quiet_to", 8)
                item {
                    Surface(
                        color = Color(0xFFD8E9DD),
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            if (qFrom == qTo) "免打扰守护当前未开启"
                            else String.format("🌙 免打扰守护已开启（%02d:00–%02d:00 自动静默低优提醒）", qFrom, qTo),
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                            style = MaterialTheme.typography.labelMedium,
                            color = Color(0xFF154634),
                        )
                    }
                }
            }
        }
        if (player != null) TextButton(onClick = { player = null }) { Text("停止播放") }
    }
}

@Composable
private fun AdviceSettings(
    settings: JSONObject,
    onDismiss: () -> Unit,
    onSave: suspend (JSONObject) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var preview by remember { mutableStateOf(settings.getBoolean("preview")) }
    var review by remember { mutableStateOf(settings.getBoolean("review")) }
    var android by remember { mutableStateOf(settings.getBoolean("android")) }
    var zone by remember { mutableStateOf(settings.getString("timezone")) }
    var start by remember { mutableStateOf(settings.getInt("quiet_from").toString()) }
    var end by remember { mutableStateOf(settings.getInt("quiet_to").toString()) }
    var limit by remember { mutableStateOf(settings.getInt("daily_limit").toString()) }
    var saving by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf<String?>(null) }
    AlertDialog(
        onDismissRequest = { if (!saving) onDismiss() },
        title = { Text("提醒设置") },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                AdviceToggle("课前预习", preview, !saving) { preview = it }
                AdviceToggle("课后巩固", review, !saving) { review = it }
                AdviceToggle("Android 通知", android, !saving) { android = it }
                OutlinedTextField(
                    zone,
                    { zone = it },
                    enabled = !saving,
                    singleLine = true,
                    label = { Text("时区") },
                    placeholder = { Text("如 Asia/Shanghai") },
                )
                OutlinedTextField(
                    start,
                    { start = it },
                    enabled = !saving,
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    label = { Text("免打扰开始（0–23 时）") },
                )
                OutlinedTextField(
                    end,
                    { end = it },
                    enabled = !saving,
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    label = { Text("免打扰结束（相同表示关闭）") },
                )
                OutlinedTextField(
                    limit,
                    { limit = it },
                    enabled = !saving,
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    label = { Text("每日最多提醒次数（1–10）") },
                )
                failure?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(
                enabled =
                    !saving &&
                        zone.isNotBlank() &&
                        start.toIntOrNull() in 0..23 &&
                        end.toIntOrNull() in 0..23 &&
                        limit.toIntOrNull() in 1..10,
                onClick = {
                    val values =
                        JSONObject()
                            .put("preview", preview)
                            .put("review", review)
                            .put("android", android)
                            .put("timezone", zone.trim())
                            .put("quiet_from", start.toInt())
                            .put("quiet_to", end.toInt())
                            .put("daily_limit", limit.toInt())
                    saving = true
                    failure = null
                    scope.launch {
                        try {
                            onSave(values)
                            onDismiss()
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            failure = e.message ?: "保存失败，请重试"
                        } finally {
                            saving = false
                        }
                    }
                },
            ) {
                Text(if (saving) "保存中…" else "保存")
            }
        },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !saving) { Text("取消") } },
    )
}

@Composable
private fun AdviceToggle(label: String, checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(checked, onCheckedChange = onChange, enabled = enabled)
        Text(label)
    }
}
