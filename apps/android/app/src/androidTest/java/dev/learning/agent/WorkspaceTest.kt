package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class WorkspaceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test
    fun createNoteFromAdvice() {
        val args = InstrumentationRegistry.getArguments()
        fun fill(label: String, value: String) {
            screen.onNode(hasText(label) and hasSetTextAction()).performTextReplacement(value)
        }
        fun click(label: String) {
            screen.onNodeWithText(label).performSemanticsAction(SemanticsActions.OnClick)
        }
        fun waitText(label: String) {
            screen.waitUntil(30000) {
                screen.onAllNodesWithText(label).fetchSemanticsNodes().isNotEmpty()
            }
        }
        fill("服务地址", args.getString("origin")!!)
        fill("账号", args.getString("account")!!)
        fill("密码", args.getString("password")!!)
        click("登录")
        screen.waitUntil(30000) {
            screen.onAllNodesWithContentDescription("更多").fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithContentDescription("更多").performSemanticsAction(SemanticsActions.OnClick)
        if (args.getString("mode") == "read") {
            click("学习工作空间")
            click("笔记")
            waitText("手机课堂笔记")
            click("手机课堂笔记")
            waitText("网页续写：核对推导")
            return
        }
        click("学习建议")
        waitText("在工作空间学习")
        click("在工作空间学习")
        waitText("下一页")
        click("查看原页")
        screen.waitUntil(120000) {
            screen.onAllNodesWithContentDescription("第 2 页原图").fetchSemanticsNodes().isNotEmpty()
        }
        click("笔记")
        waitText("保存笔记")
        fill("笔记标题", "手机课堂笔记")
        fill("笔记正文", "手机记录的课堂原句")
        click("保存笔记")
        waitText("笔记已保存")
    }
}
