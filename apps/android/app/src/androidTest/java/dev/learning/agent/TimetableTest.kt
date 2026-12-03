package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class TimetableTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test
    fun displaysImportedLessons() {
        val args = InstrumentationRegistry.getArguments()
        for ((label, key) in listOf("服务地址" to "origin", "账号" to "account", "密码" to "password")) {
            screen
                .onNode(hasText(label) and hasSetTextAction())
                .performTextReplacement(args.getString(key)!!)
        }
        screen.onNodeWithText("登录").performSemanticsAction(SemanticsActions.OnClick)
        val sync = hasText("课程") and isEnabled()
        screen.waitUntil(30000) { screen.onAllNodes(sync).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(sync).performSemanticsAction(SemanticsActions.OnClick)
        screen.onNodeWithText("本周").assertExists()
        val history = hasText("课程历史") and isEnabled()
        screen.waitUntil(30000) { screen.onAllNodes(history).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(history).performSemanticsAction(SemanticsActions.OnClick)
        screen.onNodeWithText("实验课 · 2027春").performSemanticsAction(SemanticsActions.OnClick)
        val details =
            hasText("第 2 教学周（双周）", substring = true) and
                hasText("教师 周老师", substring = true) and
                hasText("地点 东楼302", substring = true)
        screen.waitUntil(30000) { screen.onAllNodes(details).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(details).assertIsDisplayed()
        screen.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() }
        screen.onNodeWithText("向学习助手提问").assertExists()
    }
}
