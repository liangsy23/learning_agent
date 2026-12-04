package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class CrossClientTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    @Test fun accountCanReadWebUpload() {
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen); ui.login(args)
        ui.icon("更多"); ui.click("管理课程资料")
        ui.waitText(requireNotNull(args.getString("file")))
        screen.onNodeWithText("课程资料").assertExists()
        ui.back(); ui.icon("更多"); ui.click("设置"); ui.click("退出登录")
        ui.waitText("登录")
    }
}
