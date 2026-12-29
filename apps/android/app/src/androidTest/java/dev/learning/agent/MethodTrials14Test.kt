package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test
import java.util.UUID
import kotlin.math.abs

/** Only for the isolated QA account. Saves a trial, never sends a chat or generates an exam. */
class MethodTrials14Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private val client get() = ViewModelProvider(screen.activity)[Client::class.java]
    private fun open(topic:String, method:String){
        ui.login(InstrumentationRegistry.getArguments())
        ui.chat()
        screen.waitUntil(30_000){screen.runOnIdle{client.chatLoaded && client.conversationId.isNotBlank()}}
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextReplacement(topic)
        ui.icon("学习方法")
        ui.click(method)
    }
    private fun slide(label:String, value:Float){
        screen.onNodeWithContentDescription(label).performSemanticsAction(SemanticsActions.SetProgress){it(value)}
        screen.waitForIdle()
    }
    @Test fun adjustAndReopenSavedWave(){
        val question="第 8 题 "+UUID.randomUUID().toString().take(6)
        val topic="$question · Z₀ 50 Ω，负载 75 Ω，V⁺ 3 V"
        open(topic,"交互可视化")
        ui.click("打开反射波试算")
        ui.waitText("反射电压 0.6 V")
        for((load,voltage) in listOf(100f to "1.0",75f to "0.6",50f to "0.0",25f to "-1.0")){
            slide("试算负载，单位欧姆",load)
            ui.waitText("反射电压 $voltage V")
        }
        ui.click("播放")
        ui.click("暂停")
        slide("传播进度",.23f)
        ui.click("复位")
        ui.waitText("反射电压 0.6 V")
        slide("试算负载，单位欧姆",25f)
        slide("传播进度",.63f)
        ui.click("另存试算")
        ui.waitText("已另存试算")
        val conversation=screen.runOnIdle{client.conversationId}
        ui.waitText("打开 $question")
        ui.click("返回对话")
        screen.waitUntil(10_000){screen.onAllNodes(hasText("电压反射试算")).fetchSemanticsNodes().isEmpty()}
        ui.waitText("打开反射波试算")
        ui.click("打开反射波试算")
        ui.waitText("反射电压 0.6 V")
        screen.runOnIdle{check(client.conversationId==conversation)}
        val saved=hasText("打开 $question",substring=true) and hasClickAction()
        try{
            screen.waitUntil(15_000){screen.onAllNodes(saved).fetchSemanticsNodes().isNotEmpty()}
        }catch(e:AssertionError){
            val failed=screen.onAllNodes(hasText("暂时无法读取试算历史")).fetchSemanticsNodes().isNotEmpty()
            val available=screen.onAllNodes(hasText("打开 ",substring=true) and hasClickAction()).fetchSemanticsNodes().size
            error("Trial history not restored: readError=$failed visibleCount=$available")
        }
        screen.onAllNodes(hasText("打开 $question",substring=true) and hasClickAction()).onFirst()
            .performSemanticsAction(SemanticsActions.OnClick)
        ui.waitText("反射电压 -1.0 V")
        ui.click("带回对话继续问")
        screen.runOnIdle{
            val trial=checkNotNull(client.wave)
            check(trial.zl==25.0&&trial.reflected == -1.0&&abs(trial.phase-.63)<.001)
            check(trial.origin.contains(question)&&client.chatDraft==topic)
        }
        ui.icon("返回普通对话")
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextClearance()
    }

    @Test fun mixedPlanInheritsDraftWithoutStartingClock(){
        val topic="期末第九章，参考第 8 题，单选 2 题，三道计算，15 分钟"
        open(topic,"模拟考试")
        ui.waitText("题量计划 · 5 题 · 单选 2 题、计算 3 题 · 15 分钟")
        screen.onNode(hasText(topic) and hasSetTextAction()).assertExists()
        screen.onNode(hasText("15") and hasSetTextAction()).assertExists()
        screen.onAllNodes(hasText("剩余",substring=true)).assertCountEquals(0)
        ui.back()
        ui.waitText("方法 ▾")
        screen.runOnIdle{check(client.chatDraft==topic)}
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextClearance()
    }
}
