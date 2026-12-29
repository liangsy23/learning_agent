package dev.learning.agent

import android.app.Notification
import android.os.Bundle
import android.os.SystemClock
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.time.Instant
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test

/** N37 on a disposable QA account. Never expand the shade or capture the device screen. */
class RedmiReminderDeviceTest {
    companion object {
        private const val ORIGIN = "http://127.0.0.1:17613"

        @BeforeClass @JvmStatic fun requireIsolatedProfile() {
            // Check before the activity rule starts a previously signed-in session.
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            val args = InstrumentationRegistry.getArguments()
            require(context.packageName == "dev.learning.agent.alanqa13")
            require(args.getString("origin")?.trimEnd('/') == ORIGIN)
            val account = requireNotNull(args.getString("account"))
            require(account.startsWith("qa-") && account.length > 3)
            require(args.getString("expected", "posted") in setOf("posted", "blocked"))
            Classes(context).rememberedSession()?.let {
                require(it.origin == ORIGIN && it.account == account)
            }
        }
    }

    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun receiptAndDestination() {
        val args = InstrumentationRegistry.getArguments()
        val inst = InstrumentationRegistry.getInstrumentation()
        val owner = Classes(inst.targetContext)
        val alarms = ReminderAlarms(inst.targetContext)
        val blocked = args.getString("expected") == "blocked"
        check(alarms.canNotify() == !blocked) { "QA notification permission differs from expected" }
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        check(client.origin == ORIGIN && client.account == args.getString("account"))
        val sync = ClassSync(owner)
        fun report(message: String) = inst.sendStatus(2, Bundle().apply { putString("stream", "\nN37 $message\n") })
        fun api(path: String, method: String = "GET", body: JSONObject? = null) =
            runBlocking { client.apiCall("advice/$path", method, body) }
        fun goals() = runBlocking {
            (client.apiCall("advice/goals", query = "for_android" to "true") as JSONArray).objects()
        }
        fun now() = System.currentTimeMillis() / 1000
        val original = api("settings") as JSONObject
        check(original.optLong("rest_until") <= now()) { "Use a QA account outside a rest period" }
        val quietDue = now() + 10
        val hour = Instant.ofEpochSecond(quietDue).atZone(ZoneId.of(original.getString("timezone"))).hour
        fun policy(quiet: Boolean) = JSONObject(original.toString()).put("android", true)
            .put("quiet_from", if (quiet) (hour + 23) % 24 else 0)
            .put("quiet_to", if (quiet) (hour + 1) % 24 else 0)

        val title = "核对课堂练习 " + UUID.randomUUID().toString().take(8)
        try {
            // Only the temporary account's in-app quiet hours change. System settings stay untouched.
            api("settings", "PUT", policy(true))
            val goal = api("goals", "POST", JSONObject().put("title", title).put("remind_at", quietDue)) as JSONObject
            val id = goal.getString("id")
            var due = quietDue
            fun receipt() = goals().single { it.getString("id") == id }
            fun matching(edition: Long) = owner.manager.activeNotifications.filter {
                it.packageName == inst.targetContext.packageName && it.id == 4 && it.tag == "$id:$edition"
            }
            fun register(): JSONObject {
                sync.syncReminderPlan()
                val row = receipt()
                val state = row.getString("delivery")
                check(if (blocked) state == "blocked" else state == "exact" || state == "approximate")
                check(row.getLong("remind_at") == due && alarms.registration(row.put("goal_id", id)) == state)
                report("due=$due notify_at=${row.getLong("notify_at")} registered=$state")
                return row
            }
            try {
                check(register().getLong("notify_at") > quietDue)
                SystemClock.sleep((quietDue * 1000 + 1200 - System.currentTimeMillis()).coerceAtLeast(0))
                sync.syncAdvice()
                check(matching(quietDue).isEmpty() && !receipt().has("android_ack"))
                check((api("reminders/android") as JSONArray).objects().none { it.getString("id") == id })
                report("quiet_hours_suppressed=true")

                // Reschedule the same goal to a future instant before ending quiet hours.
                due = now() + 12
                api("goals/$id", "PATCH", JSONObject().put("remind_at", due))
                api("settings", "PUT", policy(false))
                check(register().getLong("notify_at") == due)
                check(now() < due && matching(due).isEmpty())
                if (blocked) {
                    SystemClock.sleep((due * 1000 + 1200 - System.currentTimeMillis()).coerceAtLeast(0))
                    sync.syncAdvice()
                    check(matching(due).isEmpty() && receipt().getString("delivery") == "blocked")
                    report("blocked=true posted=false")
                    return
                }

                val deadline = SystemClock.elapsedRealtime() + 45_000
                while (matching(due).isEmpty() && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(200)
                val neededSync = matching(due).isEmpty()
                if (neededSync) {
                    report("no_automatic_post_within_45s=true requesting_sync=true")
                    sync.syncAdvice()
                }
                screen.waitUntil(8_000) { matching(due).isNotEmpty() }
                val posted = matching(due).single()
                check(posted.postTime >= due * 1000 && posted.notification.channelId == ADVICE_CHANNEL)
                check(posted.notification.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString() == title)
                screen.waitUntil(10_000) { receipt().getString("delivery") == "posted" }
                report("post_ms=${posted.postTime} manual_sync=$neededSync delivery=posted")
                val action = requireNotNull(posted.notification.contentIntent)
                check(action.creatorPackage == inst.targetContext.packageName)
                action.send()
                screen.waitUntil(15_000) { screen.onAllNodesWithTag("reminder-$id").fetchSemanticsNodes().isNotEmpty() }
                screen.onNodeWithText("安卓系统已发出通知").assertExists()
                screen.onNodeWithText("修改事项").assertExists()
                report("pending_intent_matching_goal=true")
            } finally {
                owner.manager.cancel("$id:$quietDue", 4)
                if (due != quietDue) owner.manager.cancel("$id:$due", 4)
                api("goals/$id", "DELETE")
                check(goals().none { it.getString("id") == id })
            }
        } finally {
            api("settings", "PUT", original)
            sync.syncAdvice()
            report("cleanup_complete=true")
        }
    }
}
