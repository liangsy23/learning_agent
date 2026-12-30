package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** The local workspace fixture has no timetable and has pending work from a different screen. */
class WorkspaceNavigation19Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private fun visible(label: String) {
        screen.waitUntil(12_000) {
            screen.onAllNodes(hasText(label, substring=true)).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onAllNodes(hasText(label, substring=true)).onFirst().assertIsDisplayed()
    }
    private fun tabs(present: Boolean = true) {
        listOf("对话","学习","作业本","跟进").forEach { name ->
            val items = screen.onAllNodes(hasText(name) and hasClickAction())
            items.assertCountEquals(if(present) 1 else 0)
            if (present) items.onFirst().assertIsDisplayed()
        }
    }
    @Test fun noScheduleMenuAndFollowQueue() {
        val args=InstrumentationRegistry.getArguments()
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        require(args.getString("origin")=="http://127.0.0.1:17613")
        require(args.getString("account")?.startsWith("qa-")==true)
        ui.login(args)
        ui.chat()
        tabs()
        ui.icon("更多")
        ui.click("本机录音与云端原声")
        visible("本机占用")
        ui.icon("关闭")
        visible("我的笔记")
        ui.click("我的笔记")
        visible("我的笔记")
        ui.icon("返回")
        visible("本机录音")
        ui.click("提醒偏好")
        visible("提醒设置")
        ui.icon("关闭")
        tabs()

        ui.click("学习")
        visible("还没有课表")
        visible("我的课程")
        screen.onAllNodesWithText("管理课程资料").assertCountEquals(1)
        screen.onAllNodesWithText("资料库").assertCountEquals(0)
        screen.onAllNodesWithText("待跟进").assertCountEquals(0)
        tabs()
        ui.click("管理课程资料")
        visible("课件与教材")
        tabs(false)
        ui.back()
        visible("我的课程")
        tabs()
        ui.click("作业本")
        screen.waitForIdle()
        tabs()
        ui.click("跟进")
        visible("待跟进")
        tabs()
        screen.onAllNodesWithText("我的课程").assertCountEquals(0)
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
        ui.icon("添加跟进")
        visible("明晚八点提醒")
        val input=screen.onNode(hasSetTextAction())
        input.assertIsDisplayed().performTextReplacement("周四复习课堂记录")
        ui.icon("收起添加")
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
        ui.icon("添加跟进")
        input.assertIsDisplayed().assertTextContains("周四复习课堂记录")
        ui.icon("收起添加")
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
    }
}
