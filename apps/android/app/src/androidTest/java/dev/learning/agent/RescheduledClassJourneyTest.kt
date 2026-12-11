package dev.learning.agent

import android.os.SystemClock
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class RescheduledClassJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun saveWalkInAndAssociateLater() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val lesson = requireNotNull(args.getString("lesson"))
        val course = requireNotNull(args.getString("course"))
        val ui = CurrentUi(screen)
        ui.login(args)
        val classes = Classes(inst.targetContext)
        ClassSync(classes).sync()
        check(classes.activeLesson()==null) { "A class is in progress; this is not the walk-in fixture" }
        val dir = File(inst.targetContext.cacheDir,"unscheduled-$lesson").apply { mkdirs() }
        try {
            ui.chat(); ui.icon("添加"); ui.click("课堂录音"); ui.click("开始")
            screen.waitUntil(10_000) { Recorder.captureState.value.phase==CapturePhase.RECORDING }
            val id = requireNotNull(Recorder.captureState.value.recordingId)
            SystemClock.sleep(2000)
            ui.click("结束")
            screen.waitUntil(10_000) { Recorder.captureState.value.phase==CapturePhase.IDLE }
            val local = classes.recordingItems().single { it.id==id }
            check(local.lessonId==null && local.state==RecordingUploadState.UNASSIGNED)
            File(dir,"saved.json").writeText(JSONObject().put("id",id).put("bytes",local.size).toString())
            ui.click("查看已录内容")
            ui.waitText("已保存本机，待关联课次")
            screen.onAllNodes(hasText("关联课次") and hasClickAction()).onFirst().performClick()
            val target=hasText(course,substring=true) and hasClickAction()
            screen.waitUntil(12_000) { screen.onAllNodes(target).fetchSemanticsNodes().isNotEmpty() }
            screen.onAllNodes(target).onFirst().performSemanticsAction(SemanticsActions.OnClick)
            screen.waitUntil(30_000) { classes.recordingItems().single { it.id==id }.lessonId==lesson }
            ClassSync(classes).sync()
            val sent=classes.recordingItems().single { it.id==id }
            check(sent.state==RecordingUploadState.UPLOADED)
            File(dir,"result.json").writeText(JSONObject().put("id",id).put("lesson",sent.lessonId)
                .put("size",sent.size).put("state",sent.state.name).toString())
        } finally {
            if (Recorder.captureState.value.phase==CapturePhase.RECORDING)
                inst.targetContext.startService(Recorder.stopIntent(inst.targetContext))
        }
    }

    @Test fun moveAndCancelBeforeClass() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val moved = requireNotNull(args.getString("moved"))
        val cancelled = requireNotNull(args.getString("cancelled"))
        CurrentUi(screen).login(args)
        val classes = Classes(inst.targetContext)
        val sync = ClassSync(classes)
        val original = classes.automaticRecording
        val dir = File(inst.targetContext.cacheDir,"schedule-$moved").apply { mkdirs() }
        fun shown() = classes.manager.activeNotifications.filter { it.id==1 && it.tag in listOf(moved,cancelled) }
        try {
            classes.automaticRecording = false
            sync.sync()
            val earlier = requireNotNull(classes.lesson(moved)).getLong("starts")
            check(classes.lesson(cancelled) != null)
            File(dir,"armed").writeText(earlier.toString())
            screen.waitUntil(30_000) { File(dir,"changed").exists() }
            sync.sync()
            val later = requireNotNull(classes.lesson(moved)).getLong("starts")
            check(later>earlier && classes.lesson(cancelled)==null)
            while (System.currentTimeMillis()<later*1000) {
                check(shown().isEmpty()) { "旧时间或已取消课仍然提醒了" }
                SystemClock.sleep(120)
            }
            screen.waitUntil(15_000) { shown().any { it.tag==moved } }
            val notification = shown().single()
            val post = notification.postTime
            check(notification.tag==moved && Recorder.captureState.value.phase==CapturePhase.IDLE)
            classes.manager.cancel(moved,1)
            sync.sync()
            SystemClock.sleep(1500)
            check(shown().isEmpty())
            File(dir,"result.json").writeText(JSONObject().put("old_at",earlier).put("moved_at",later)
                .put("posted_ms",post).put("cancelled",cancelled).put("cancelled_posted",false)
                .put("reposted_after_sync",false).put("microphone_without_confirmation",false).toString())
        } finally { classes.automaticRecording=original }
    }
}
