package dev.learning.agent

import android.graphics.Bitmap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.AnnotatedString
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Rule
import org.junit.Test

/** Continue the explicitly prepared J01 web experiment in the same account. */
class ContinuousAcceptanceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun continueWebExperimentWithoutSaving() {
        val ui = CurrentUi(screen)
        ui.login(InstrumentationRegistry.getArguments()); ui.chat()
        // Reverse LazyColumn composes the newest items first. The first prompt
        // may be offscreen; verify the final web result that is actually visible.
        ui.waitText("2.25")
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
            .performTextReplacement("[阿蓝验收 J01 跨端续问] 继续刚才那个虚构电路实验，沿用更正后的增益与输出上限，输入改为 2 V。实际输出是多少？不要创建文件或任务。")
        ui.icon("发送"); ui.waitText("3.6")
        captureCompletedResult()
    }

    /** Read-only verification after the web-to-Android turn, without resending it. */
    @Test fun readSavedCrossDeviceResult() {
        val ui = CurrentUi(screen)
        ui.login(InstrumentationRegistry.getArguments()); ui.chat()
        ui.waitText("3.6")
        captureCompletedResult()
    }

    private fun captureCompletedResult() {
        screen.waitUntil(60_000) {
            screen.onAllNodesWithContentDescription("停止生成").fetchSemanticsNodes().isEmpty() &&
                screen.onAllNodesWithContentDescription("添加").fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString("")))
        screen.waitForIdle()
        val inst = InstrumentationRegistry.getInstrumentation()
        val screenshot = checkNotNull(inst.uiAutomation.takeScreenshot())
        File(inst.targetContext.cacheDir, "alan-parity-J01.png").outputStream().use {
            check(screenshot.compress(Bitmap.CompressFormat.PNG, 100, it))
        }
        screenshot.recycle()
    }
}
