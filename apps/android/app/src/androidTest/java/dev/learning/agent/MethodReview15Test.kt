package dev.learning.agent

import android.os.SystemClock
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import kotlin.math.abs

/**
 * Requires seed-methods15.py and the QA13 instance. Both papers contain ONLY ink.
 * No typed answer, model grading, chat send, calibration or new real study record.
 */
class MethodReview15Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private lateinit var client:Client
    private val conversation = "05bb13a7-835a-41cb-9102-7cf64114d7aa"
    private fun signIn() {
        val args = InstrumentationRegistry.getArguments()
        check(args.getString("origin")?.trimEnd('/') == "http://127.0.0.1:17613")
        ui.login(args)
        ui.chat()
        client=screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        screen.waitUntil(20_000) { screen.runOnIdle { client.chatLoaded && client.conversationId.isNotBlank() } }
    }
    private fun count(text:String) = screen.onAllNodes(hasText(text)).fetchSemanticsNodes().size
    private fun press(text:String,index:Int=0) {
        val buttons=screen.onAllNodes(hasText(text) and hasClickAction() and isEnabled())
        try {screen.waitUntil(20_000){buttons.fetchSemanticsNodes().size>index}}
        catch (e:AssertionError) { error("Missing enabled action $text at index $index") }
        buttons[index].performSemanticsAction(SemanticsActions.OnClick)
    }
    private fun returnFromPage(page:Int,action:String){
        ui.waitText("$page / 19")
        // Page count arrives before the PDF renderer delivers its first frame.
        // Await the reader's persisted location before disposing its BackHandler.
        screen.waitUntil(15_000) {
            Thread.sleep(150)
            val last=runBlocking{client.apiCall("workspace/reading-state") as? JSONObject}
            val source=last?.optJSONObject("source")
            source?.optInt("page")==page && source?.optString("name")=="QA15-reflection.pdf"
        }
        screen.waitForIdle()
        press(action)
        screen.waitForIdle()
    }
    private fun exam(id:String) = runBlocking { client.workspace("exams/$id") as JSONObject }
    private fun paper(topic:String,expired:Boolean):String {
        signIn()
        val items=runBlocking { (client.workspace("exams") as JSONArray).objects() }
        val id=items.single { it.getString("topic")==topic }.getString("id")
        val initial=exam(id)
        check(initial.getString("state")==if(expired)"expired" else "active"){"Reseed the QA15 paper before each run"}
        check(initial.getJSONArray("answers").toString()==JSONArray(listOf("","")).toString())
        check(initial.getJSONArray("question_data").getJSONObject(0).getJSONArray("strokes").length()==1)
        check(initial.getJSONArray("question_data").getJSONObject(1).getJSONArray("strokes").length()==0)
        if(screen.onAllNodesWithContentDescription("更多").fetchSemanticsNodes().isNotEmpty())ui.icon("更多")
        else ui.icon("账号和设置")
        press("自测记录")
        press(topic)
        return id
    }
    private fun remaining():Int {
        val timer=hasText("剩余 ",substring=true)
        screen.waitUntil(15_000){screen.onAllNodes(timer).fetchSemanticsNodes().isNotEmpty()}
        val digits=screen.onNode(timer).fetchSemanticsNode().config[SemanticsProperties.Text].first().text
            .substringAfter("剩余 ").split(':')
        return digits[0].toInt()*60+digits[1].toInt()
    }

    @Test fun submitInkReviewAndReturnToQuestion() {
        val topic="手写复盘 QA15"
        val id=paper(topic,false)
        val first=remaining()
        val started=SystemClock.elapsedRealtime()
        check(first>60)
        ui.waitText("2 未答")
        check(count("极性判断")==0 && count("先求系数，再乘入射电压，结果为负一伏。")==0)
        ui.back()
        ui.waitText("自测记录")
        Thread.sleep(20_000)
        press(topic)
        val second=remaining()
        val elapsed=(SystemClock.elapsedRealtime()-started)/1000.0
        check(abs(first-second-elapsed)<2.5){"Remaining time diverged from elapsed time"}
        press("交卷")
        ui.waitText("第 2 题未作答")
        press("返回补答")
        press("2 未答")
        press("提示本题",1)
        ui.waitText("先列反射系数")
        press("查看解答并标记受助",1)
        ui.waitText("先求系数，再乘入射电压，结果为负一伏。")
        press("手写步骤 · 0 笔")
        screen.onNodeWithContentDescription("本题手写纸").performScrollTo()
            .performTouchInput{swipe(centerLeft,centerRight,460)}
        ui.waitText("2 已答")
        val saved=exam(id)
        check(saved.getJSONArray("answers").toString()==JSONArray(listOf("","")).toString())
        val q=saved.getJSONArray("question_data").getJSONObject(1)
        check(q.getJSONArray("strokes").length()==1 && q.getJSONObject("help").length()==2)
        press("交卷")
        ui.waitText("得分 0 / 7")
        ui.waitText("独立作答 · 待复核")
        ui.waitText("受助完成 · 待复核")
        ui.waitText("○ 极性判断 · 4 分")
        check(count("手写稿待复核。")==2)
        check(count("返回补答")==0 && count("交卷")==0)
        val result=exam(id).getJSONObject("result")
        val grades=result.getJSONArray("items")
        check(!grades.getJSONObject(0).getBoolean("assisted"))
        check(grades.getJSONObject(1).getBoolean("assisted"))
        check(grades.getJSONObject(1).getString("question_id")==q.getString("id"))
        val duplicate=runBlocking {client.workspace("exams/$id/submit","POST",JSONObject()) as JSONObject}
        check(duplicate.getJSONObject("result").toString()==result.toString())
        ui.back()
        ui.waitText("自测记录")
        press(topic)
        ui.waitText("得分 0 / 7")
        check(count("手写步骤 · 1 笔")==2)
        press("用本题的波形验证")
        ui.waitText("反射电压 -1.0 V")
        press("返回第 2 题")
        ui.waitText("受助完成 · 待复核")
        for((index,page) in listOf(2,6).withIndex()){
            press("回看本题原页",index)
            returnFromPage(page,"返回考试")
            ui.waitText("得分 0 / 7")
            ui.waitText("受助完成 · 待复核")
        }
        press("只问这一题",1)
        ui.waitText("只讲第 2 题")
        screen.runOnIdle {
            val draft=client.chatDraft
            check(draft.contains("负载 25 Ω") && draft.contains("手写稿待复核") && !draft.contains("画入射脉冲"))
            client.chatDraft=""
        }
    }

    @Test fun expiredPaperSealsOnOpen() {
        val id=paper("离线到时 QA15",true)
        ui.waitText("得分 0 / 7")
        ui.waitText("独立作答 · 待复核")
        ui.waitText("未作答。")
        check(count("交卷")==0 && count("查看批改")==0)
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
        check(exam(id).getString("state")=="graded")
    }

    private fun fixture(test:()->Unit) {
        signIn()
        val prior=screen.runOnIdle{client.conversationId}
        fun select(id:String){
            runBlocking {withContext(Dispatchers.Main) {client.chooseConversation(id)}}
            screen.waitForIdle()
            screen.runOnIdle {check(client.conversationId==id)}
        }
        try {select(conversation);test()} finally {select(prior)}
    }
    @Test fun resumeTeachingAndCompareBothSources() = fixture {
        val first="第一稿说向左就一定为负。"
        val second="修订稿把传播方向与电压极性分开。"
        fun resume(mode:String,text:String) {
            ui.icon("学习方法")
            press(mode)
            press("继续上次")
            val button=hasText("接着第 2 轮继续",substring=true) and hasClickAction()
            try{screen.waitUntil(15_000){screen.onAllNodes(button).fetchSemanticsNodes().isNotEmpty()}}
            catch (e:AssertionError){
                val own=screen.runOnIdle{client.conversationId==conversation}
                val state=listOf("换个话题","暂时无法读取讨论记录","这段对话还没有讨论记录","正在查找这段对话","接着第","我的第一轮")
                    .filter{screen.onAllNodes(hasText(it,substring=true)).fetchSemanticsNodes().isNotEmpty()}
                error("Expected two rounds in $mode, fixture=$own, sheet=$state")
            }
            screen.onNode(button).performSemanticsAction(SemanticsActions.OnClick)
            ui.waitText("第 3 轮")
            screen.runOnIdle{check(client.teaching?.first==text && client.teaching?.step==2)}
        }
        resume("苏格拉底式引导","我的判断从传播方向出发。")
        press("对照与续学")
        press("换个话题")
        ui.waitText("第 1 轮")
        screen.runOnIdle{check(client.teaching?.step==0)}
        ui.icon("返回普通对话")
        resume("费曼学习",first)
        screen.runOnIdle{check(client.teaching?.latest==second)}
        for((index,page) in listOf(18,19).withIndex()) {
            press("对照与续学")
            ui.waitText("我的第一轮")
            ui.waitText("我的第 2 轮")
            ui.waitText(first)
            ui.waitText(second)
            screen.waitUntil(15_000){count("回看本轮依据")==2}
            press("回看本轮依据",index)
            returnFromPage(page,"返回对话")
            ui.waitText("对照与续学")
            screen.runOnIdle { check(client.teaching?.first==first && client.teaching?.latest==second) }
        }
        ui.icon("返回普通对话")
    }

    @Test fun reopenThreeMessageWaves() = fixture {
        for((load,voltage) in listOf(100 to "1.0",25 to "-1.0",50 to "0.0")) {
            val label="放大交互图 · $load.0 Ω"
            screen.onNodeWithTag("chat-messages").performScrollToNode(hasText(label))
            press(label)
            ui.waitText("反射电压 $voltage V")
            ui.waitText("第八题原始负载 75 Ω")
            press("返回消息")
            screen.waitUntil(8_000){count("返回消息")==0}
        }
    }
}
