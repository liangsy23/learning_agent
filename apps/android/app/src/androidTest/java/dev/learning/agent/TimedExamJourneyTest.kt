package dev.learning.agent

import android.graphics.Bitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Rule
import org.junit.Test

class TimedExamJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun resumeAndGradeAtDeadline() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        val label = requireNotNull(args.getString("examTag"))
        val topic = "$label 欧姆定律。只出这一题：电流 3 A 通过 2 Ω 的电阻，求两端电压并写出关系式。"
        val work = "U = I × R = 3 × 2 = 6 V。"
        fun shot(name: String) {
            val bitmap = checkNotNull(inst.uiAutomation.takeScreenshot())
            File(inst.targetContext.cacheDir, "$label-$name.png").outputStream().use {
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)
            }
            bitmap.recycle()
        }
        fun awaitText(value: String, ms: Long = 90_000) = screen.waitUntil(ms) {
            screen.onAllNodes(hasText(value, substring = true)).fetchSemanticsNodes().isNotEmpty()
        }
        ui.login(args)
        ui.chat()
        ui.click("学习")
        ui.icon("更多")
        ui.click("限时模拟考")
        ui.click("新建")
        screen.onNode(hasText("考查内容") and hasSetTextAction()).performTextReplacement(topic)
        screen.onNode(hasText("时长（分钟）") and hasSetTextAction()).performTextReplacement("1")
        ui.click("开始考试")
        awaitText("剩余")
        check(screen.onAllNodes(hasText("得分", substring = true)).fetchSemanticsNodes().isEmpty())
        screen.onNode(hasText("第 1 题答案") and hasSetTextAction()).performTextReplacement(work)
        awaitText("答案已同步")
        shot("draft")
        ui.icon("返回")
        ui.click(topic)
        awaitText("剩余")
        screen.onNode(hasText(work) and hasSetTextAction()).assertExists()
        shot("resume")
        awaitText("得分", 150_000)
        check(screen.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().isEmpty())
        awaitText(work)
        shot("graded")
        ui.click("补充老师的批改")
        screen.onNode(hasText("老师的实际反馈") and hasSetTextAction()).performTextReplacement("老师给满分；公式和最终单位都是对的。")
        ui.click("核对差异")
        awaitText("核对老师批改")
        shot("teacher")
    }
}
