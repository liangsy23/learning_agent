package dev.learning.agent

import android.app.*
import android.app.job.*
import android.content.*
import android.net.Uri
import android.os.Build
import java.io.*
import java.security.MessageDigest
import java.util.concurrent.Executors
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.*

internal data class ClassSession(val origin: String, val account: String, val token: String)

internal class Classes(val context: Context) {
    companion object {
        val recordingsChanged = RecordingStore.changed
    }

    val prefs = context.getSharedPreferences("classroom", Context.MODE_PRIVATE)
    val manager = context.getSystemService(NotificationManager::class.java)
    private val alarms = context.getSystemService(AlarmManager::class.java)
    val identity
        get() = prefs.getString("identity", "") ?: ""

    var automaticRecording: Boolean
        get() = identity.isNotEmpty() && prefs.getString("automaticRecordingFor", null) == identity
        set(enabled) {
            prefs.edit().putString("automaticRecordingFor", if (enabled) identity else null).commit()
            if (!enabled) Recorder.updateAutomaticWindow(null)
        }

    init {
        manager.createNotificationChannel(
            NotificationChannel("classes", "上课提醒", NotificationManager.IMPORTANCE_HIGH)
        )
        manager.createNotificationChannel(
            NotificationChannel("record", "正在录音", NotificationManager.IMPORTANCE_LOW)
        )
    }

    fun rows() = JSONArray(prefs.getString("lessons", "[]"))

    fun lesson(id: String?): JSONObject? {
        val rows = rows()
        return (0 until rows.length())
            .map { rows.getJSONObject(it) }
            .firstOrNull {
                it.getString("id") == id &&
                    !it.getBoolean("cancelled") &&
                    it.getLong("ends") * 1000 > System.currentTimeMillis()
            }
    }

    fun activeLesson(): JSONObject? {
        val now = System.currentTimeMillis() / 1000
        return byId(rows()).values.singleOrNull {
            !it.getBoolean("cancelled") && now >= it.getLong("starts") && now < it.getLong("ends")
        }
    }

    fun recordingItems(): List<LocalRecording> {
        val key = identity
        if (key.isEmpty()) return emptyList()
        val dir = directory(key)
        Recorder.recover(dir)
        val lessons = byId(rows())
        val values = RecordingStore(dir).items().map { row ->
            if (row.course == null) row.copy(course = row.lessonId?.let { lessons[it]?.getString("course") }) else row
        }
        return if (identity == key) values else emptyList()
    }

    fun deferPages(recordingId: String): Boolean {
        val key = identity.takeIf { it.isNotBlank() } ?: return false
        val changed = RecordingStore(directory(key)).deferPages(recordingId)
        if (changed && key == identity) jobs()
        return changed
    }

    fun associateRecording(recordingId: String, lessonId: String): Boolean {
        val changed = synchronized(Classes::class.java) {
            val key = identity
            if (key.isEmpty()) return false
            val lesson = byId(rows())[lessonId]?.takeUnless { it.getBoolean("cancelled") } ?: return false
            val dir = directory(key)
            RecordingStore(dir).associate(recordingId, lessonId, lesson.getString("course"))
        }
        if (changed) jobs()
        return changed
    }

    private fun alarm(id: String) =
        PendingIntent.getBroadcast(
            context,
            0,
            Intent(context, LessonAlarm::class.java).setData(Uri.parse("lesson:$id")),
            PendingIntent.FLAG_IMMUTABLE,
        )

    private fun byId(rows: JSONArray) =
        (0 until rows.length()).map { rows.getJSONObject(it) }.associateBy { it.getString("id") }

    fun replace(rows: JSONArray, restore: Boolean = false, delivered: String? = null) =
        synchronized(Classes::class.java) {
            val old = byId(rows())
            val next = byId(rows)
            val now = System.currentTimeMillis()
            Recorder.captureState.value.automaticLesson?.let { Recorder.updateAutomaticWindow(if (automaticRecording) next[it] else null) }
            // A semester import can exceed Android's per-app alarm limit.
            val upcoming =
                next.values
                    .asSequence()
                    .filter { !it.getBoolean("cancelled") && it.getLong("starts") * 1000 > now }
                    .sortedBy { it.getLong("starts") }
                    .take(64)
                    .map { it.getString("id") }
                    .toSet()
            // Older installations armed every future lesson.
            val armed = prefs.getStringSet("armed", null)?.toSet() ?: old.keys
            // A late or simultaneous alarm may still be waiting for the OS to deliver it.
            val due =
                armed.filterTo(mutableSetOf()) { id ->
                    val item = next[id] ?: return@filterTo false
                    val starts = item.getLong("starts")
                    !restore &&
                        id != delivered &&
                        !item.getBoolean("cancelled") &&
                        old[id]?.getLong("starts") == starts &&
                        starts * 1000 <= now &&
                        item.getLong("ends") * 1000 > now
                }
            for (id in armed - upcoming - due) alarms.cancel(alarm(id))
            for ((id, before) in old) {
                val after = next[id]
                if (
                    after == null ||
                        (after.getBoolean("cancelled") && !before.getBoolean("cancelled")) ||
                        before.getLong("starts") != after.getLong("starts")
                )
                    manager.cancel(id, 1)
            }
            for (id in upcoming) {
                val start = next.getValue(id).getLong("starts")
                if (!restore && id in armed && old[id]?.getLong("starts") == start) continue
                val time = start * 1000
                if (Build.VERSION.SDK_INT < 31 || alarms.canScheduleExactAlarms())
                    alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time, alarm(id))
                else alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time, alarm(id))
            }
            prefs
                .edit()
                .putString("lessons", rows.toString())
                .putStringSet("armed", upcoming + due)
                .commit()
        }

    fun rearmCached(restore: Boolean = false, delivered: String? = null) =
        synchronized(Classes::class.java) {
            if (identity.isNotEmpty()) replace(rows(), restore, delivered)
        }

    fun session(origin: String, user: String, token: String) =
        synchronized(Classes::class.java) {
            val encrypted = SessionToken.encrypt(token)
            val key = origin.trim().trimEnd('/') + "|" + user
            if (identity != key) {
                clearAdvice()
                ReminderAlarms(context).clear()
                replace(JSONArray())
            }
            check(
                prefs.edit()
                    .putString("identity", key)
                    .putString("origin", origin.trim().trimEnd('/'))
                    .putString("encryptedToken", encrypted)
                    .remove("token")
                    .commit()
            ) { "无法保存登录状态" }
            ensurePeriodic()
        }

    fun rememberedSession(): ClassSession? {
        val state = prefs.all
        val origin = (state["origin"] as? String)?.takeIf { it.isNotBlank() } ?: return null
        val account = (state["identity"] as? String)?.substringAfter('|', "")
            ?.takeIf { it.isNotBlank() } ?: return null
        val encrypted = state["encryptedToken"] as? String ?: return null
        val token = SessionToken.decrypt(encrypted)?.takeIf { it.isNotBlank() } ?: return null
        return ClassSession(origin, account, token)
    }

    fun sessionToken(state: Map<String, *>): String? {
        val encrypted = state["encryptedToken"] as? String
        return if (encrypted == null) state["token"] as? String else SessionToken.decrypt(encrypted)
    }

    fun logout() =
        synchronized(Classes::class.java) {
            replace(JSONArray())
            clearAdvice()
            ReminderAlarms(context).clear()
            context.getSystemService(JobScheduler::class.java).cancel(4103)
            prefs.edit().clear().commit()
            context.stopService(Intent(context, Recorder::class.java))
        }

    fun reminderJob() {
        val job = JobInfo.Builder(4103, ComponentName(context, ClassJobs::class.java))
            .setPersisted(true).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setMinimumLatency(0).setOverrideDeadline(0)
            .setBackoffCriteria(10_000, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
            .build()
        context.getSystemService(JobScheduler::class.java).schedule(job)
    }

    fun ensurePeriodic() {
        val scheduler = context.getSystemService(JobScheduler::class.java)
        if (scheduler.getPendingJob(4101) != null) return
        scheduler.schedule(
            JobInfo.Builder(4101, ComponentName(context, ClassJobs::class.java)).setPersisted(true)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(15 * 60 * 1000L, 5 * 60 * 1000L)
                .build()
        )
    }

    // An explicit recording retry still needs a job even without an activity.
    fun jobs() {
        ensurePeriodic()
        val scheduler = context.getSystemService(JobScheduler::class.java)
        scheduler.schedule(
            JobInfo.Builder(4102, ComponentName(context, ClassJobs::class.java)).setPersisted(true)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setMinimumLatency(0)
                .build()
        )
    }

    fun directory(key: String) =
        File(
                context.filesDir,
                "class-audio/" +
                    MessageDigest.getInstance("SHA-256").digest(key.toByteArray()).joinToString(
                        ""
                    ) {
                        "%02x".format(it)
                    },
            )
            .apply { mkdirs() }
}

internal fun canAutoRecord(optIn:Boolean,phase:CapturePhase,permission:Boolean,foregroundAllowed:Boolean) =
    optIn && phase == CapturePhase.IDLE && permission && foregroundAllowed

class LessonAlarm : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val c = Classes(context)
        if (
            intent.action == Intent.ACTION_BOOT_COMPLETED ||
                intent.action == AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED
        ) {
            c.rearmCached(restore = true)
            return
        }
        val id = intent.data?.schemeSpecificPart ?: return
        c.rearmCached(delivered = id)
        val item = c.lesson(id) ?: return
        if (item.getLong("starts") * 1000 > System.currentTimeMillis()) return
        if (canAutoRecord(c.automaticRecording, Recorder.captureState.value.phase,
            context.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED,
            Build.VERSION.SDK_INT < 30 || MainActivity.visible)) {
            try {
                context.startForegroundService(Recorder.automaticIntent(context, id))
                return
            } catch (_: RuntimeException) {
                // The OS can revoke the foreground start exemption after this check.
            }
        }
        promptRecording(c, item)
    }
}

internal fun promptRecording(c: Classes, item: JSONObject) {
    val context = c.context
    val id = item.getString("id")
    val confirm =
        PendingIntent.getActivity(
            context,
            0,
            Intent(context, ConfirmLesson::class.java).setData(Uri.fromParts("lesson", id, null)),
            PendingIntent.FLAG_IMMUTABLE,
        )
    c.manager.notify(
        id,
        1,
        Notification.Builder(context, "classes")
            .setSmallIcon(R.drawable.ic_alan_notification)
            .setContentTitle(item.getString("course"))
            .setContentText(if (c.automaticRecording) "自动录音未启动，点此手动开始" else "上课时间到了，点此确认是否录音")
            .setContentIntent(confirm)
            .setAutoCancel(true)
            .build(),
    )
}

internal class ClassSync(val c: Classes) {
    private val client = OkHttpClient.Builder().proxySelector(ServiceProxySelector()).followRedirects(false).build()
    private val session = c.prefs.all
    private val identity = session["identity"] as? String ?: ""
    private val origin = session["origin"] as? String ?: ""
    private val token = c.sessionToken(session).orEmpty()

    private class RequestFailed(val status: Int, detail: String?) :
        IOException(detail ?: "课堂同步 HTTP $status")

    private class ConnectionFailed(cause: IOException) : IOException("无法连接服务器，稍后重试", cause)

    private fun call(path: String, body: RequestBody? = null, advice: Boolean = false): String {
        check(c.identity == identity && identity.isNotEmpty())
        val r =
            Request.Builder()
                .url("$origin/api/" + (if (advice) "advice/" else "classroom/") + path)
                .header("Authorization", "Bearer $token")
                .header("X-Learning-Client", "1")
        if (body != null) {
            if (advice) r.post(body) else r.put(body)
        }
        try {
            return client.newCall(r.build()).execute().use {
                val body = it.body?.string().orEmpty()
                if (!it.isSuccessful) {
                    val detail = runCatching { JSONObject(body).opt("detail") as? String }.getOrNull()
                    throw RequestFailed(it.code, detail?.takeIf(String::isNotBlank))
                }
                body
            }
        } catch (e: RequestFailed) {
            throw e
        } catch (e: IOException) {
            throw ConnectionFailed(e)
        }
    }

    fun syncReminderPlan(): List<JSONObject> = synchronized(adviceLock) {
        val goals = JSONArray(call("goals?for_android=true", advice = true)).objects()
        val reports = synchronized(Classes::class.java) {
            check(identity.isNotEmpty() && c.identity == identity)
            ReminderAlarms(c.context).replace(goals)
        }
        if (reports.length() > 0) {
            val payload = JSONObject().put("items", reports).toString().toRequestBody("application/json".toMediaType())
            // Reporting a future alarm is best effort. An old server or a
            // failed report must not suppress reminders already due.
            try {
                call("reminders/registrations", payload, advice = true)
            } catch (_: IOException) {
                // The next sync retries all missing registration receipts.
            }
        }
        goals
    }

    fun syncAdvice() =
        synchronized(adviceLock) {
            syncReminderPlan()
            val rows = JSONArray(call("android", advice = true))
            val reminders = JSONArray(call("reminders/android", advice = true))
            for(i in 0 until reminders.length()) rows.put(reminders.getJSONObject(i))
            var remindersUpdated=false
            for ((id, edition) in c.postAdvice(rows, identity)) {
                val body =
                    JSONObject()
                        .put("action", "ack")
                        .put("edition", edition)
                        .toString()
                        .toRequestBody("application/json".toMediaType())
                val reminder = reminders.objects().find { it.optString("id") == id }
                if(reminder != null){
                    call("reminders/$id/ack", JSONObject().put("edition", edition).toString().toRequestBody("application/json".toMediaType()), advice = true)
                    remindersUpdated=true
                } else call("$id/action", body, advice = true)
            }
            if (remindersUpdated) syncReminderPlan()
            Unit
        }

    companion object {
        private val syncLock = Any()
        // A large classroom upload must not block a time-sensitive reminder.
        private val adviceLock = Any()
    }

    fun sync(): Unit =
        synchronized(syncLock) {
            if (identity.isEmpty() || c.identity != identity) return
            val dir = c.directory(identity)
            Recorder.recover(dir)
            val refreshError = runCatching {
                val rows = JSONArray(call("lessons"))
                synchronized(Classes::class.java) {
                    if (c.identity == identity) c.replace(rows) else return
                }
            }.exceptionOrNull()
            if (refreshError is ConnectionFailed || refreshError is RequestFailed && refreshError.status == 401) {
                throw refreshError
            }
            val store = RecordingStore(dir)
            var retryError: Exception? = null
            for (file in store.audio()) {
                if (c.identity != identity) return
                val row = store.row(file) ?: continue
                // The WAV is an offline original. An upload receipt only stops repeat uploads.
                if (row.state == RecordingUploadState.UPLOADED) continue
                if (row.lessonId == null) continue
                store.uploading(file) {
                    var progress = row.copy(state = RecordingUploadState.UPLOADING, message = null)
                    try {
                        store.save(progress)
                        upload(file, row) { sent ->
                            progress = progress.copy(sent = sent)
                            store.save(progress)
                        }
                        store.save(progress.copy(state = RecordingUploadState.UPLOADED, uploadedAt = System.currentTimeMillis()))
                    } catch (e: Exception) {
                        val sessionOrNetworkBlocked = e is ConnectionFailed ||
                            e is RequestFailed && (e.status == 401 || e.status == 429)
                        val retryable = sessionOrNetworkBlocked ||
                            e is RequestFailed && (e.status == 408 || e.status >= 500)
                        val message = when (e) {
                            is RequestFailed, is ConnectionFailed -> e.message
                            else -> "无法上传该条录音，已保留本机文件"
                        }
                        runCatching {
                            store.save(
                                progress.copy(
                                    state = if (retryable) RecordingUploadState.SAVED else RecordingUploadState.FAILED,
                                    message = message,
                                )
                            )
                        }
                        // A rejected recording should not prevent later recordings from uploading.
                        if (sessionOrNetworkBlocked) throw e
                        if (retryable && retryError == null) retryError = e
                    }
                }
            }
            (refreshError ?: retryError)?.let { throw it }
        }

    private fun upload(file: File, row: LocalRecording, progress: (Long) -> Unit) {
        val path = "recordings/${row.id}"
        val size = row.size
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().buffered().use { src ->
            val buffer = ByteArray(65536)
            while (true) {
                val n = src.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
            }
        }
        val marksJson = JSONArray().apply { row.offsets.forEach { put(it) } }
        val meta = JSONObject()
            .put("lesson_id", row.lessonId)
            .put("size", size)
            .put("sha256", digest.digest().joinToString("") { "%02x".format(it) })
            .put("marks_ms", marksJson)
            .put("marks", if (row.pagesPending) JSONArray() else row.pageMarks.payload())
        val initial = call(path, meta.toString().toRequestBody("application/json".toMediaType()))
        var offset = JSONObject(initial).getLong("received")
        check(offset in 0..size)
        progress(offset)
        RandomAccessFile(file, "r").use { src ->
            src.seek(offset)
            val buffer = ByteArray(1024 * 1024)
            while (offset < size) {
                val n = src.read(buffer)
                check(n > 0)
                val chunk = call("$path/chunk?offset=$offset", buffer.toRequestBody(null, 0, n))
                val received = JSONObject(chunk).getLong("received")
                check(received == offset + n && received <= size)
                offset = received
                progress(offset)
            }
        }
    }
}

class ClassJobs : JobService() {
    private val executor = Executors.newFixedThreadPool(2)

    override fun onStartJob(params: JobParameters): Boolean {
        executor.execute {
            val c = Classes(this)
            if (params.jobId == 4103) {
                val failed = runCatching { if (c.identity.isNotEmpty()) ClassSync(c).syncAdvice() }.isFailure
                jobFinished(params, failed)
                return@execute
            }
            val retry = runCatching { if (c.identity.isNotEmpty()) ClassSync(c).sync() }.isFailure
            if (retry) c.prefs.edit().putString("syncMsg", "课堂同步待重试，请检查网络或重新登录").apply()
            else c.prefs.edit().putString("syncMsg", "课堂同步完成").apply()
            val adviceRetry =
                runCatching { if (c.identity.isNotEmpty()) ClassSync(c).syncAdvice() }.isFailure
            jobFinished(params, retry || adviceRetry)
        }
        return true
    }

    override fun onStopJob(params: JobParameters) = true

    override fun onDestroy() {
        executor.shutdownNow()
        super.onDestroy()
    }
}
