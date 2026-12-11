package dev.learning.agent

import android.graphics.Bitmap
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class ClassroomJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun optInStartsAndStopsAtClassBoundary() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val classes = Classes(inst.targetContext)
        val original = classes.automaticRecording
        val id = requireNotNull(args.getString("lessonId"))
        val background = requireNotNull(args.getString("backgroundLessonId"))
        val dir = File(inst.targetContext.cacheDir, "journey-$id").apply { mkdirs() }
        try {
            ui.icon("更多")
            ui.click("设置")
            ui.click("课堂录音方式")
            ui.click("按课表录音")
            check(classes.automaticRecording)
            ClassSync(classes).sync()
            val slot = requireNotNull(classes.lesson(id))
            val start = slot.getLong("starts") * 1000
            val end = slot.getLong("ends") * 1000
            screen.waitUntil(65_000) { Recorder.captureState.value.automaticLesson == id && Recorder.captureState.value.phase == CapturePhase.RECORDING }
            val observedStart = System.currentTimeMillis()
            val recording = requireNotNull(Recorder.captureState.value.recordingId)
            screen.waitUntil(40_000) { Recorder.captureState.value.phase == CapturePhase.IDLE }
            val stopped = System.currentTimeMillis()
            val found = classes.recordingItems().single { it.id == recording }
            val duration = (found.size-44)/32
            check(start <= observedStart && observedStart < end && stopped in end-250..end+2_000)
            check(duration in 1 until (end - start + 250))
            inst.uiAutomation.executeShellCommand("input keyevent 223").close()
            val limit = SystemClock.elapsedRealtime() + 45_000
            while (classes.manager.activeNotifications.none { it.id == 1 && it.tag == background }) {
                check(SystemClock.elapsedRealtime() < limit) { "熄屏后未收到手动接手提醒" }
                SystemClock.sleep(150)
            }
            check(Recorder.captureState.value.phase == CapturePhase.IDLE)
            val notification = classes.manager.activeNotifications.single { it.id == 1 && it.tag == background }.notification
            check(notification.extras.getCharSequence(android.app.Notification.EXTRA_TEXT).toString().contains("手动开始"))
            File(dir, "automatic.json").writeText(JSONObject().put("lesson",id).put("start_delay_ms",observedStart-start)
                .put("stop_delay_ms",stopped-end).put("audio_duration_ms",duration).put("recording_id",recording)
                .put("background_lesson",background).put("background_mic_started",false).toString())
        } finally {
            classes.automaticRecording = original
            inst.uiAutomation.executeShellCommand("input keyevent 224").close()
        }
    }

    /** Host drives only the virtual microphone and the QA server connection. */
    @Test fun confirmCaptureMarkAndKeepOfflineAudio() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val classes = Classes(inst.targetContext)
        val goal = requireNotNull(args.getString("lessonId"))
        val destination = File(inst.targetContext.cacheDir, "journey-" + goal)
        destination.mkdirs()
        fun await(seconds: Int, predicate: () -> Boolean) {
            val until = SystemClock.elapsedRealtime() + seconds * 1000
            while (!predicate()) {
                check(SystemClock.elapsedRealtime() < until) { "课堂操作超时，最后的阶段为 " + destination.list().orEmpty().joinToString() }
                SystemClock.sleep(120)
            }
        }
        fun save(name: String) {
            val shot = checkNotNull(inst.uiAutomation.takeScreenshot())
            File(destination, name + ".png").outputStream().use { shot.compress(Bitmap.CompressFormat.PNG, 100, it) }
            shot.recycle()
        }
        fun notification() = classes.manager.activeNotifications.firstOrNull { it.id == 1 && it.tag == goal }
        ClassSync(classes).sync()
        val activeRow = requireNotNull(classes.lesson(goal))
        check(!activeRow.getBoolean("cancelled"))
        await(65) { notification() != null }
        check(Recorder.captureState.value.phase == CapturePhase.IDLE)
        notification()!!.notification.contentIntent.send()
        fun confirm() = inst.uiAutomation.rootInActiveWindow?.findAccessibilityNodeInfosByText("开始录音")?.lastOrNull()
        await(15) { confirm() != null }
        check(Recorder.captureState.value.phase == CapturePhase.IDLE)
        save("confirm")
        check(confirm()!!.performAction(AccessibilityNodeInfo.ACTION_CLICK))
        try {
            await(15) { Recorder.captureState.value.phase == CapturePhase.RECORDING }
            val recording = requireNotNull(Recorder.captureState.value.recordingId)
            ui.click("查看")
            ui.waitText("标记此刻疑点")
            File(destination, "recording").writeText(recording)
            await(30) { File(destination, "mark-now").exists() }
            val tapped = SystemClock.elapsedRealtime()
            ui.click("标记此刻疑点")
            ui.waitText("已记下")
            val seen = SystemClock.elapsedRealtime()
            val offset = requireNotNull(Recorder.captureState.value.lastMarkMs)
            save("doubt")
            File(destination, "mark.json").writeText(JSONObject().put("ui_ack_ms", seen - tapped).put("offset_ms", offset).toString())
            inst.uiAutomation.executeShellCommand("input keyevent 223").close()
            await(50) { File(destination, "finish-offline").exists() }
            check(Recorder.captureState.value.phase == CapturePhase.RECORDING)
            val recordingNotification = classes.manager.activeNotifications.single { it.id == 4110 }.notification
            recordingNotification.actions.first().actionIntent.send()
            await(15) { Recorder.captureState.value.phase == CapturePhase.IDLE }
            val local = classes.recordingItems().single { it.id == recording }
            check(local.lessonId == goal && local.size > 44 && local.marksMs.single() == offset)
            File(destination, "saved.json").writeText(JSONObject().put("id", local.id).put("size", local.size)
                .put("lesson", local.lessonId).put("mark_ms", offset).put("state", local.state.name).toString())
        } finally {
            inst.uiAutomation.executeShellCommand("input keyevent 224").close()
            if (Recorder.captureState.value.phase == CapturePhase.RECORDING)
                inst.targetContext.startService(Recorder.stopIntent(inst.targetContext))
        }
    }
}
