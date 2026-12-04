package dev.learning.agent

import android.app.NotificationManager
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import androidx.test.platform.app.InstrumentationRegistry
import java.time.Instant
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.*
import org.junit.Assert.*
import org.junit.Test

class ClassroomTest {
    @Test
    fun largeTimetableArmsUpcomingLessonsAndRefillsAfterCancellation() {
        val c = Classes(InstrumentationRegistry.getInstrumentation().targetContext)
        val previous = c.rows()
        val starts = Instant.now().epochSecond + 3600
        val rows = JSONArray()
        for (i in 0 until 600) {
            rows.put(
                JSONObject()
                    .put("id", "bulk-$i")
                    .put("cancelled", false)
                    .put("starts", starts + 3600L * i)
                    .put("ends", starts + 3600L * i + 1800)
            )
        }
        try {
            c.replace(rows)
            val armed = c.prefs.getStringSet("armed", null)!!
            assertEquals(600, c.rows().length())
            assertTrue("bulk-0" in armed && "bulk-599" !in armed)
            val count = armed.size
            rows.getJSONObject(0).put("cancelled", true)
            c.replace(rows)
            val refreshed = c.prefs.getStringSet("armed", null)!!
            assertEquals(count, refreshed.size)
            assertTrue("bulk-0" !in refreshed && "bulk-$count" in refreshed)
        } finally {
            c.replace(previous)
        }
    }

    @Test
    fun reminderRequiresConfirmationThenSavesAudio() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val ctx = inst.targetContext
        val c = Classes(ctx)
        val origin = args.getString("origin")!!
        val name = args.getString("account")!!
        c.rememberedSession()?.let { session ->
            check(session.origin == origin.trimEnd('/') && session.account == name) {
                "Use an isolated test profile; the existing personal session is preserved."
            }
        }
        val http = OkHttpClient()
        var token = ""
        fun api(path: String, payload: JSONObject? = null): String {
            val r = Request.Builder().url("$origin/api/$path").header("X-Learning-Client", "1")
            if (token.isNotEmpty()) r.header("Authorization", "Bearer $token")
            if (payload != null)
                r.post(payload.toString().toRequestBody("application/json".toMediaType()))
            return http.newCall(r.build()).execute().use {
                assertTrue("HTTP ${it.code}", it.isSuccessful)
                it.body!!.string()
            }
        }
        token =
            JSONObject(
                    api(
                        "login?mobile=true",
                        JSONObject().put("name", name).put("password", args.getString("password")),
                    )
                )
                .getString("token")
        c.session(origin, name, token)
        val start = Instant.now().plusSeconds(12)
        api(
            "classroom/schedule",
            JSONObject()
                .put("term", "模拟器")
                .put("course", "采集验证")
                .put("starts", start.toString())
                .put("ends", start.plusSeconds(3600).toString()),
        )
        ClassSync(c).sync()
        val mgr = ctx.getSystemService(NotificationManager::class.java)
        fun await(timeout: Long = 60000, condition: () -> Boolean) {
            val end = SystemClock.elapsedRealtime() + timeout
            while (!condition()) {
                check(SystemClock.elapsedRealtime() < end) { "等待超时" }
                SystemClock.sleep(250)
            }
        }
        await { mgr.activeNotifications.any { it.id == 1 } }
        assertFalse(mgr.activeNotifications.any { it.id == 4110 })
        mgr.activeNotifications.first { it.id == 1 }.notification.contentIntent.send()
        await {
            inst.uiAutomation.rootInActiveWindow
                ?.findAccessibilityNodeInfosByText("开始录音")
                ?.isNotEmpty() == true
        }
        assertFalse(mgr.activeNotifications.any { it.id == 4110 })
        inst.uiAutomation.rootInActiveWindow
            .findAccessibilityNodeInfosByText("开始录音")
            .last()
            .performAction(AccessibilityNodeInfo.ACTION_CLICK)
        await { mgr.activeNotifications.any { it.id == 4110 } }
        inst.uiAutomation.executeShellCommand("input keyevent 223").close()
        SystemClock.sleep(3000)
        mgr.activeNotifications
            .first { it.id == 4110 }
            .notification
            .actions
            .first()
            .actionIntent
            .send()
        await(120000) {
            val rows = JSONArray(api("classroom/recordings"))
            (0 until rows.length()).any {
                val row = rows.getJSONObject(it)
                row.getLong("received") == row.getLong("size")
            }
        }
        inst.uiAutomation.executeShellCommand("input keyevent 224").close()
        c.logout()
    }
}
