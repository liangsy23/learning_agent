package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextReplacement
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class CrossClientTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test
    fun accountCanReadWebUpload() {
        val options = InstrumentationRegistry.getArguments()
        val name = requireNotNull(options.getString("account"))
        val password = requireNotNull(options.getString("password"))
        val expected = requireNotNull(options.getString("file"))
        val origin = options.getString("origin") ?: "http://127.0.0.1:8010"
        fun fill(label: String, value: String) {
            screen.onNode(hasText(label) and hasSetTextAction()).performTextReplacement(value)
        }
        fill("服务地址", origin)
        fill("账号", name)
        fill("密码", password)
        screen.onNodeWithText("登录").performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(timeoutMillis = 120_000) {
            screen.onAllNodes(hasText("资料")).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithText("资料").performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(timeoutMillis = 120_000) {
            screen.onAllNodes(hasText(expected, substring = true)).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithText("我的文件 · $name").assertExists()
        screen.onNodeWithContentDescription("更多").performSemanticsAction(SemanticsActions.OnClick)
        screen.onNodeWithText("设置").performSemanticsAction(SemanticsActions.OnClick)
        screen.onNodeWithText("退出").performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(timeoutMillis = 120_000) {
            screen.onAllNodes(hasText("登录")).fetchSemanticsNodes().isNotEmpty()
        }
    }
}
