package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class TimetableTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    @Test fun displaysImportedLessons() {
        val ui = CurrentUi(screen)
        ui.login(InstrumentationRegistry.getArguments())
        ui.click("学习"); ui.click("本周课表")
        ui.waitText("本周"); ui.icon("课表选项"); ui.click("课程历史")
        ui.click("实验课 · 2027春")
        ui.waitText("周老师"); ui.waitText("东楼302")
        screen.onNodeWithText("返回本周").assertExists()
        ui.click("返回本周"); ui.waitText("本周"); ui.back(); ui.click("对话")
        screen.onNodeWithText("阿蓝").assertExists()
    }
}
