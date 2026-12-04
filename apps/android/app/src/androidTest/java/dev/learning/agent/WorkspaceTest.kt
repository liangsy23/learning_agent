package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class WorkspaceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    @Test fun createAndReadSharedNote() {
        val args = InstrumentationRegistry.getArguments(); val ui = CurrentUi(screen); ui.login(args)
        if (args.getString("mode") == "read") {
            ui.click("学习"); ui.icon("搜索课程与资料")
            screen.onNode(hasSetTextAction()).performTextReplacement("手机课堂笔记")
            ui.click("手机课堂笔记"); ui.waitText("网页续写：核对推导")
            return
        }
        ui.icon("更多"); ui.click("课堂建议"); ui.click("开始学习")
        ui.waitText("看课件"); ui.click("记笔记")
        screen.onNode(hasText("笔记标题") and hasSetTextAction()).performTextReplacement("手机课堂笔记")
        screen.onNode(hasText("笔记正文") and hasSetTextAction()).performTextReplacement("手机记录的课堂原句")
        ui.click("保存笔记"); ui.waitText("笔记已保存")
    }
}
