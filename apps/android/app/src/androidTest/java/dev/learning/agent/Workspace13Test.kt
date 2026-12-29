package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class Workspace13Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
    private fun text(label:String)=screen.onAllNodes(hasText(label,substring=true)).fetchSemanticsNodes().size
    private fun hasIcon(label:String)=screen.onAllNodesWithContentDescription(label).fetchSemanticsNodes().isNotEmpty()
    @Test fun navigationAndResume() {
        ui.login(InstrumentationRegistry.getArguments())
        listOf("对话","学习","作业本","跟进").forEach{ui.waitText(it)}
        ui.waitText("自动帮助")
        check(!hasIcon("对话选项"))
        if(hasIcon("更多"))ui.icon("更多")else ui.icon("账号和设置")
        ui.waitText("我的笔记")
        ui.click("我的笔记")
        screen.waitUntil(15000){text("暂无笔记")+text("笔记暂时无法刷新")>0}
        ui.icon("返回")
        ui.waitText("本机录音")
        screen.runOnUiThread { screen.activity.onBackPressedDispatcher.onBackPressed() }
        ui.click("跟进")
        ui.waitText("微波实验 · 试两道变式")
        check(text("明晚八点提醒")==0)
        ui.icon("添加跟进")
        ui.waitText("明晚八点提醒")
        ui.icon("收起添加")
        check(text("明晚八点提醒")==0)
        check(text("已安排")==0)
        ui.waitText("回到考试")
        if(screen.onAllNodes(hasText("继续作答") and hasClickAction()).fetchSemanticsNodes().isNotEmpty())ui.click("继续作答")else ui.click("试两道新题")
        ui.waitText("负载为 150")
        ui.waitText("负载为 37.5")
        check(text("判断正确")==0)
        ui.click("学习")
        ui.icon("搜索")
        screen.waitUntil(10000){screen.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("反射系数")
        ui.waitText("反射系数的分子")
        ui.click("录音")
        ui.waitText("反射系数的分子")
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("微波")
        ui.click("作业本")
        ui.waitText("继续书写")
        ui.icon("返回")
        ui.click("作业本")
        screen.waitUntil(10000){hasIcon("搜索")}
    }
}