package dev.learning.agent

import android.os.Bundle
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Rule
import org.junit.Test

/** Only a disposable emulator with adb reverse to the isolated demo service. */
class ProductivityJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    private fun login(): CurrentUi {
        val args = Bundle(InstrumentationRegistry.getArguments())
        require(args.getString("origin") == "http://127.0.0.1:8010")
        require(args.getString("account")?.startsWith("demo-") == true)
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val file = File(ctx.cacheDir, "demo-session-once")
        if (file.isFile) {
            args.putString("password", file.readText().trim())
            check(file.delete())
        }
        return CurrentUi(screen).also { it.login(args) }
    }

    private fun tapPart(label: String) {
        val match = hasText(label, substring = true) and hasClickAction()
        screen.waitUntil(90_000) { screen.onAllNodes(match).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(match).onLast().performSemanticsAction(SemanticsActions.OnClick)
    }

    @Test fun verifyEarlierReasonAndReturnToNewCourse() {
        val ui = login()
        ui.chat()
        ui.waitText("从变化处开始")
        ui.click("为什么从这里开始")
        ui.waitText("共同步骤")
        tapPart("看原答 · ")
        ui.waitText("先找等电阻圆")
        ui.click("回到当前题目")
        screen.waitUntil(90_000) {
            screen.onAllNodes(hasContentDescription("课件第 1 页")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test fun openDesktopMarkAndReturnToTextbook() {
        val ui = login()
        ui.click("学习")
        ui.icon("课堂录音")
        ui.click("课堂疑点与补读")
        ui.waitText("课次 · ")
        if (screen.onAllNodes(hasText("课次 · 请选择", substring = true)).fetchSemanticsNodes().isNotEmpty()) {
            tapPart("课次 · 请选择")
            tapPart("微波技术")
        }
        ui.waitText("回听原声 · 0:59")
        ui.waitText("归一化阻抗")
        ui.waitText("返回 印页 89 · PDF 89")
        ui.click("印页 143 · PDF 155")
        screen.waitUntil(90_000) { screen.onAllNodes(hasContentDescription("课件第 155 页")).fetchSemanticsNodes().isNotEmpty() }
        ui.click("回到补读")
        ui.click("返回 印页 89 · PDF 89")
        screen.waitUntil(90_000) { screen.onAllNodes(hasContentDescription("课件第 89 页")).fetchSemanticsNodes().isNotEmpty() }
    }
}
