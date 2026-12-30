package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import java.util.concurrent.CountDownLatch
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class Search14Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private fun editor(view:View):WebView? {
        if(view is WebView && view.tag=="alan-workbook")return view
        if(view is ViewGroup)for(i in 0 until view.childCount)editor(view.getChildAt(i))?.let{return it}
        return null
    }
    private fun javascript(script:String):String? {
        val latch=CountDownLatch(1)
        var result:String?=null
        screen.runOnUiThread {
            val web=editor(screen.activity.window.decorView)
            if(web==null)latch.countDown() else web.evaluateJavascript(script){result=it;latch.countDown()}
        }
        screen.waitUntil(20_000){latch.count==0L}
        return result
    }
    private fun begin() {
        val args = InstrumentationRegistry.getArguments()
        require(args.getString("origin")?.startsWith("http://127.0.0.1:")==true)
        ui.login(args)
    }
    private fun search() {
        ui.icon("搜索")
        ui.waitText("搜索对话、资料")
    }
    private fun expectIcon(label:String) {
        screen.waitUntil(10000) { screen.onAllNodesWithContentDescription(label).fetchSemanticsNodes().isNotEmpty() }
    }
    @Test fun examFromFollowup() {
        begin()
        ui.click("跟进")
        ui.waitText("回到考试")
        screen.onAllNodes(hasText("回到考试") and hasClickAction()).onFirst().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)
        screen.waitUntil(12000){screen.onAllNodes(hasText("负载 75 Ω",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        ui.back()
        expectIcon("添加跟进")
    }
    @Test fun originalAfterReview() {
        begin()
        ui.click("跟进")
        ui.waitText("已处理与稍后")
        screen.onAllNodes(hasText("已处理与稍后",substring=true) and hasClickAction()).onFirst().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)
        ui.click("查看作答")
        ui.waitText("你的理由")
        check(screen.onAllNodes(hasText("你的理由",substring=true)).fetchSemanticsNodes().size==2)
        screen.onAllNodes(hasText("回到原稿") and hasClickAction()).onLast().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)
        screen.waitUntil(25000) {
            javascript("Boolean(window.AlanHub && !AlanHub.visible() && book?.name==='微波实验' && !openBusy)")=="true"
        }
    }
    @Test fun choiceAndKeyboard() {
        begin()
        expectIcon("添加附件")
        ui.captureReview("A04-chat")
        ui.icon("AI 帮助程度")
        ui.waitText("中度 · 补一步")
        screen.onNodeWithText("中度 · 补一步",substring=true).performClick()
        ui.waitText("中度 ▾")
        check(screen.onAllNodes(hasText("深度 · 讲解")).fetchSemanticsNodes().isEmpty())
        ui.icon("思考投入")
        ui.waitText("深度思考")
        screen.onAllNodes(hasText("✓ 自动思考",substring=true)).onFirst().performClick()
        val input=screen.onNodeWithContentDescription("向阿蓝提问")
        input.performClick()
        input.performTextReplacement("帮我看第 2 页\n上半平面为感性\n下半平面为容性\n为什么这里要取负号")
        fun keyboardOpen():Boolean = screen.activity.window.decorView.rootWindowInsets?.isVisible(android.view.WindowInsets.Type.ime())==true
        screen.waitUntil(8000){keyboardOpen() && screen.onAllNodes(hasText("跟进") and hasClickAction()).fetchSemanticsNodes().isEmpty()}
        val send=screen.onNodeWithContentDescription("发送").assertIsDisplayed()
        ui.captureReview("A04-keyboard")
        input.assertIsDisplayed().assertTextContains("为什么这里要取负号",substring=true)
        val decor=screen.activity.window.decorView
        val limit=decor.height-decor.rootWindowInsets.getInsets(android.view.WindowInsets.Type.ime()).bottom
        check(send.fetchSemanticsNode().boundsInWindow.bottom<=limit+2 && input.fetchSemanticsNode().boundsInWindow.bottom<=limit+2)
        InstrumentationRegistry.getInstrumentation().sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK)
        screen.waitUntil(8000){!keyboardOpen() && screen.onAllNodes(hasText("跟进") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        input.assertTextContains("为什么这里要取负号",substring=true)
        input.performTextClearance()
    }
    @Test fun tenPageJumps() {
        begin()
        search()
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("QA15-reflection")
        ui.click("资料")
        screen.waitUntil(10000){screen.onAllNodes(hasText("QA15-reflection.pdf",substring=true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasText("QA15-reflection.pdf",substring=true) and hasClickAction()).onFirst().performClick()
        screen.waitUntil(15000){screen.onAllNodes(hasText("/ 19",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        for(i in 2..11){
            screen.onAllNodes(hasText("/ 19",substring=true)).onFirst().performClick()
            ui.waitText("跳到页码")
            screen.onAllNodes(hasSetTextAction()).onLast().performTextReplacement(i.toString())
            ui.click("跳转")
            screen.waitUntil(5000){screen.onAllNodes(hasText("$i / 19")).fetchSemanticsNodes().isNotEmpty()}
        }
        ui.back()
        screen.waitUntil(8000){screen.onAllNodes(hasSetTextAction() and hasText("QA15-reflection")).fetchSemanticsNodes().isNotEmpty()}
        ui.icon("返回")
        expectIcon("对话记录")
    }
    @Test fun everyHomeAndReturn() {
        begin()
        listOf("对话" to "对话记录","学习" to "课表","跟进" to "添加跟进","作业本" to "搜索").forEach { (tab,icon)->
            if(tab!="对话")ui.click(tab)
            expectIcon(icon)
            search()
            ui.icon("返回")
            expectIcon(icon)
            if(tab=="作业本")ui.waitText("作业本")
        }
    }
    @Test fun recordingAtHitAndReturn() {
        begin()
        search()
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("分子")
        ui.click("录音")
        ui.waitText("反射系数的分子")
        ui.captureReview("A03-search")
        screen.onAllNodes(hasText("反射系数的分子",substring=true) and hasClickAction()).onFirst().performClick()
        ui.waitText("课堂原声 · 01:01")
        ui.click("播放")
        screen.waitUntil(15000) {
            screen.onAllNodes(hasText("01:02 / 01:",substring=true) or hasText("01:03 / 01:",substring=true)).fetchSemanticsNodes().isNotEmpty()
        }
        ui.click("暂停")
        ui.captureReview("audio")
        ui.click("返回搜索结果")
        ui.waitText("反射系数的分子")
        screen.onAllNodes(hasSetTextAction()).onFirst().assertTextContains("分子")
        ui.icon("返回")
        expectIcon("对话记录")
    }
    @Test fun workbookAndReturn() {
        begin()
        ui.click("跟进")
        search()
        screen.onAllNodes(hasSetTextAction()).onFirst().performTextReplacement("微波")
        ui.click("作业本")
        ui.waitText("继续书写")
        ui.captureReview("A03-books")
        // A sync conflict can add a newer "微波实验 · 本机稿" alongside the original.
        screen.onAllNodes(hasText("微波实验") and hasText("继续书写",substring=true) and hasClickAction()).onFirst().performClick()
        screen.waitUntil(12000){screen.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().isEmpty()}
        screen.waitUntil(25000) {
            javascript("Boolean(window.AlanHub && !AlanHub.visible() && book?.name==='微波实验' && !openBusy)")=="true"
        }
        ui.captureReview("A05-from-search")
        if (InstrumentationRegistry.getArguments().getString("crossInk")=="1") {
            check(javascript("book.pages[0].strokes.some(s=>s.id==='probeweb')")=="true")
            javascript("""(()=>{const p=book.pages[0];
                p.strokes=p.strokes.filter(s=>s.id!=='probeandroid');
                p.strokes.push({id:'probeandroid',color:'#126638',width:3,points:[[10,30,0.2],[80,90,0.7]],mark:false});
                save();return true})()""")
            screen.waitUntil(20000) { javascript("document.querySelector('#save span')?.textContent==='已同步'")=="true" }
        }
        screen.waitForIdle()
        screen.runOnUiThread { screen.activity.onBackPressedDispatcher.onBackPressed() }
        screen.waitUntil(10000) {
            screen.onAllNodes(hasText("返回搜索",substring=true) or hasSetTextAction()).fetchSemanticsNodes().isNotEmpty()
        }
        if(screen.onAllNodes(hasText("返回搜索",substring=true)).fetchSemanticsNodes().isNotEmpty())
            screen.onAllNodes(hasText("返回搜索",substring=true)).onFirst().performClick()
        screen.waitUntil(12000) { screen.onAllNodes(hasText("继续书写",substring=true)).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(hasSetTextAction()).onFirst().assertTextContains("微波")
        ui.icon("返回")
        expectIcon("添加跟进")
    }
}
