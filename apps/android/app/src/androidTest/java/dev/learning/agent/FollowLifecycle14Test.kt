package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.semantics.SemanticsActions
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** The test account is disposable and contains exactly one pending two-part exercise. */
class FollowLifecycle14Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
    private fun count(text:String) = screen.onAllNodes(hasText(text,substring=true)).fetchSemanticsNodes().size
    private fun start() {
        val args = InstrumentationRegistry.getArguments()
        require(args.getString("origin")?.startsWith("http://127.0.0.1:")==true)
        ui.login(args)
        ui.click("跟进")
        ui.waitText("微波实验")
    }
    private fun locate(title:String) {
        screen.waitUntil(12000) {
            try {screen.onAllNodes(hasScrollToNodeAction()).onFirst().performScrollToNode(hasText(title));true}
            catch (_:AssertionError){false}
        }
        ui.waitText(title)
    }
    @Test fun practiceLaterIgnoreUndo() {
        start()
        for(label in listOf("明天再看","忽略")) {
            ui.waitText("试两道新题")
            val anchor=screen.onNodeWithText("试两道新题").fetchSemanticsNode().boundsInRoot.top
            val buttons=screen.onAllNodes(hasText(label) and hasClickAction())
            val nearest=buttons.fetchSemanticsNodes().withIndex()
                .filter{ it.value.boundsInRoot.top > anchor }
                .minBy{ it.value.boundsInRoot.top }.index
            buttons[nearest].performSemanticsAction(SemanticsActions.OnClick)
            ui.waitText("撤销上一步")
            check(count("试两道新题")==0)
            screen.onNodeWithText("撤销上一步").performSemanticsAction(SemanticsActions.OnClick)
            screen.waitUntil(12000){count("试两道新题")==1 && count("撤销上一步")==0}
        }
    }
    @Test fun followupDecisionUndo() {
        start()
        fun choose(label:String) {
            val button=hasText(label) and hasClickAction()
            screen.waitUntil(12000) { screen.onAllNodes(button).fetchSemanticsNodes().isNotEmpty() }
            screen.onAllNodes(button).onFirst().performSemanticsAction(SemanticsActions.OnClick)
        }
        ui.waitText("核对记录")
        for(action in listOf("明天再看","完成","忽略")) {
            check(count("核对记录")==1)
            choose(action)
            ui.waitText("撤销上一步")
            check(count("核对记录")==0)
            screen.onNodeWithText("撤销上一步").performSemanticsAction(SemanticsActions.OnClick)
            screen.waitUntil(12000){count("核对记录")==1 && count("撤销上一步")==0}
        }
        ui.click("对话")
        ui.click("跟进")
        ui.waitText("核对记录")
        check(count("核对记录")==1)
    }
    @Test fun reminderPreviewThenChangeState() {
        start()
        val title="检查课题报告"+System.currentTimeMillis().toString().takeLast(5)
        ui.icon("添加跟进")
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("明晚八点提醒我检查作业")
        ui.icon("查看安排")
        ui.waitText("确认安排")
        ui.click("修改原话")
        screen.onAllNodes(hasSetTextAction()).onLast().performTextReplacement("明晚九点提醒我"+title)
        ui.click("查看安排")
        ui.click("确认安排")
        screen.waitUntil(15000){ count("确认安排")==0 && count(title)>0 }
        screen.onNodeWithText(title).assertIsDisplayed()
        for (action in listOf("暂停提醒","继续提醒","完成事项","撤销完成","结束跟进")) {
            locate(title)
            ui.click(title)
            ui.waitText(action)
            ui.click(action)
            screen.waitUntil(10000){ count("结束跟进")==0 }
        }
        screen.waitUntil(10000){count(title)==0}
    }
    @Test fun reviewTwoReasonsAndReopen() {
        start()
        if(count("继续作答")>0)ui.click("继续作答")
        else if(count("试两道新题")>0)ui.click("试两道新题")
        else {
            screen.onAllNodes(hasText("已处理与稍后",substring=true) and hasClickAction()).onFirst().performSemanticsAction(SemanticsActions.OnClick)
            ui.click("查看作答")
        }
        if(count("你的理由")==0){
            ui.waitText("核对两题")
            for(n in 0..1){
                screen.onNodeWithText("核对两题").assertIsNotEnabled()
                screen.onNodeWithTag("practice-choice-$n-0").performSemanticsAction(SemanticsActions.OnClick)
                screen.onNodeWithText("核对两题").assertIsNotEnabled()
                screen.onNodeWithTag("practice-reason-$n").performTextReplacement("比较终端负载和特性阻抗，第"+(n+1)+"题")
            }
            ui.click("核对两题")
            ui.waitText("你的理由")
        }
        check(count("你的理由")==2)
        ui.click("对话")
        ui.click("跟进")
        ui.waitText("已处理与稍后")
        screen.onAllNodes(hasText("已处理与稍后",substring=true) and hasClickAction()).onFirst().performSemanticsAction(SemanticsActions.OnClick)
        ui.click("查看作答")
        ui.waitText("你的理由")
        check(count("你的理由")==2)
        ui.waitText("回到原稿")
    }
}
