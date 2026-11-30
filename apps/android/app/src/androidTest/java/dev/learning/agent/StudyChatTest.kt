package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class StudyChatTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test
    fun continueWebConversation() {
        val args = InstrumentationRegistry.getArguments()
        fun fill(label: String, value: String) {
            screen.onNode(hasText(label) and hasSetTextAction()).performTextReplacement(value)
        }
        fun click(label: String) {
            screen.onNodeWithText(label).performSemanticsAction(SemanticsActions.OnClick)
        }
        fun waitFor(text: String) {
            screen.waitUntil(120000) {
                screen
                    .onAllNodes(hasText(text, substring = true))
                    .fetchSemanticsNodes()
                    .isNotEmpty()
            }
        }
        fill("服务地址", args.getString("origin")!!)
        fill("账号", args.getString("account")!!)
        fill("密码", args.getString("password")!!)
        click("登录")
        waitFor("学习助手")
        screen.waitUntil(120000) {
            screen.onAllNodes(hasText("学习助手") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        click("学习助手")
        waitFor(args.getString("history")!!)
        fill("向学习助手提问", "我标记过哪些疑问？")
        click("发送")
        waitFor(args.getString("reply")!!)
    }
}
