package dev.learning.agent

import android.app.Notification
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class SystemReminderJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun receiveOneExplicitReviewNotification() {
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        val inst = InstrumentationRegistry.getInstrumentation()
        val owner = Classes(inst.targetContext)
        val goal = requireNotNull(args.getString("goal"))
        val due = requireNotNull(args.getString("due")).toLong()
        val title = requireNotNull(args.getString("title"))
        val ignoredTitle = requireNotNull(args.getString("ignoredTitle"))
        val tag = "$goal:$due"
        val dir = File(inst.targetContext.cacheDir, "system-review-$goal").apply { mkdirs() }
        fun reminders() = owner.manager.activeNotifications.filter { it.notification.channelId == ADVICE_CHANNEL }
        fun heading(n: android.service.notification.StatusBarNotification) = n.notification.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()
        ui.login(args)
        ui.click("跟进")
        val alarms = inst.targetContext.getSharedPreferences("learning-reminders",0)
        screen.waitUntil(30_000) { alarms.getString("ids","[]").orEmpty().contains(goal) }
        check(System.currentTimeMillis() / 1000 < due)
        check(reminders().none { it.tag == tag || heading(it) == ignoredTitle })
        inst.uiAutomation.executeShellCommand("input keyevent 3").close()
        val limit = SystemClock.elapsedRealtime() + 120_000
        while (reminders().none { it.tag == tag }) {
            check(SystemClock.elapsedRealtime() < limit) { "预约到期后仍未投递 Android 通知" }
            SystemClock.sleep(200)
        }
        val posted = reminders().single { it.tag == tag }
        check(heading(posted) == title && posted.notification.contentIntent != null)
        check(reminders().none { heading(it) == ignoredTitle })
        inst.uiAutomation.executeShellCommand("cmd statusbar expand-notifications").close()
        val visibleLimit = SystemClock.elapsedRealtime()+15_000
        var match: AccessibilityNodeInfo? = null
        while (match == null && SystemClock.elapsedRealtime()<visibleLimit) {
            match = inst.uiAutomation.rootInActiveWindow?.findAccessibilityNodeInfosByText(title)?.firstOrNull()
            if (match == null) SystemClock.sleep(250)
        }
        val bitmap = checkNotNull(inst.uiAutomation.takeScreenshot())
        File(dir,"notification.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }
        bitmap.recycle()
        requireNotNull(match) { "通知栏没有显示预约的题目" }
        val row = generateSequence(match) { it.parent }.first { it.isClickable }
        check(row.performAction(AccessibilityNodeInfo.ACTION_CLICK))
        ui.waitText("开始练习")
        check(reminders().count { it.tag == tag } <= 1)
        File(dir,"delivery.json").writeText(JSONObject().put("title",title).put("due",due)
            .put("post_ms",posted.postTime).put("tag",posted.tag).put("ignored_title",ignoredTitle)
            .put("ignored_notifications",0).put("actionable",true).toString())
    }
}
