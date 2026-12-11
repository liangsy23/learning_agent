package dev.learning.agent

import android.graphics.Bitmap
import android.os.SystemClock
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.json.JSONObject
import org.junit.Test
import org.junit.Rule

class ClassroomGapJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun compareColdAndOpenPage() {
        val args = InstrumentationRegistry.getArguments()
        val inst = InstrumentationRegistry.getInstrumentation()
        val ui = CurrentUi(screen)
        val fileName = requireNotNull(args.getString("materialName"))
        val directory = File(inst.targetContext.cacheDir,"page-gap").apply { mkdirs() }
        val measured = JSONObject()
        fun shot(name: String) {
            val bitmap = checkNotNull(inst.uiAutomation.takeScreenshot())
            File(directory, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
            bitmap.recycle()
        }
        fun measure(label: String, number: Int, expected: String) {
            val click = requireNotNull(screen.onNode(hasText("这步没跟上") and hasClickAction())
                .fetchSemanticsNode().config[SemanticsActions.OnClick].action)
            val before = SystemClock.elapsedRealtime()
            screen.runOnUiThread { click() }
            screen.waitUntil(65_000) {
                val nodes = screen.onAllNodes(hasStateDescription("已显示本页补步") or hasStateDescription("缺少推导依据")).fetchSemanticsNodes()
                nodes.isNotEmpty()
            }
            measured.put(label,SystemClock.elapsedRealtime()-before)
            val prose = screen.onAllNodes(hasAnyAncestor(hasStateDescription(expected)),useUnmergedTree=true)
                .fetchSemanticsNodes().mapNotNull { node -> node.config.getOrNull(SemanticsProperties.Text)?.joinToString("") }
            measured.put(label+"_text",prose.joinToString("\n"))
            File(directory,"timing.json").writeText(measured.toString())
            inst.uiAutomation.waitForIdle(200,1500)
            shot(label)
            screen.onNode(hasStateDescription(expected)).assertExists()
            ui.click("回到课件")
            screen.waitUntil(15_000) {
                screen.onAllNodes(hasContentDescription("课件第 $number 页")).fetchSemanticsNodes().isNotEmpty()
            }
        }
        ui.login(args); ui.waitText("跟进"); ui.chat(); ui.icon("更多"); ui.click("课堂录音"); ui.click("开始")
        try {
            screen.waitUntil(8000) { Recorder.captureState.value.phase == CapturePhase.RECORDING }
            inst.uiAutomation.executeShellCommand("input keyevent 4").close()
            ui.click("学习"); ui.icon("搜索课程与资料")
            screen.onNode(hasSetTextAction() and hasText("搜索课程、笔记或资料…")).performTextReplacement(fileName)
            ui.click(fileName)
            ui.waitText("这步没跟上")
            measure("cold",1,"已显示本页补步")
            ui.click("下一页")
            ui.waitText("这步没跟上")
            // Simulate time already spent attending to the new page before losing track.
            screen.mainClock.advanceTimeBy(1000)
            SystemClock.sleep(13_000)
            measure("warm",2,"已显示本页补步")
            ui.click("下一页"); ui.waitText("这步没跟上")
            measure("missing",3,"缺少推导依据")
            check(Recorder.captureState.value.markCount==3)
            File(directory,"timing.json").writeText(measured.put("saved_marks",3).toString())
        } finally {
            if (Recorder.captureState.value.phase == CapturePhase.RECORDING)
                inst.targetContext.startService(Recorder.stopIntent(inst.targetContext))
        }
    }
}
