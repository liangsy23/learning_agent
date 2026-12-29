package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.view.inspector.WindowInspector
import android.webkit.WebView
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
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
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.abs

/** Only for the local API 17613, Android API 29+, tests/fixtures/seed_method_reviews.py.
 * Exercises existing synthetic messages. Never submits or shares a report.
 */
class MethodReport16Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private lateinit var client:Client
    private val conversation="7f86e659-fa18-4c88-bb61-7bc24951a2ae"
    private fun fixture(test:()->Unit) {
        val args=InstrumentationRegistry.getArguments()
        check(args.getString("origin")?.trimEnd('/')=="http://127.0.0.1:17613")
        ui.login(args);ui.chat()
        client=screen.runOnIdle {ViewModelProvider(screen.activity)[Client::class.java]}
        screen.waitUntil(20_000){screen.runOnIdle{client.chatLoaded && client.conversationId.isNotBlank()}}
        val prior=screen.runOnIdle{client.conversationId}
        fun select(id:String){
            runBlocking {withContext(Dispatchers.Main) {client.chooseConversation(id)}}
            screen.waitForIdle()
            screen.runOnIdle{check(client.conversationId==id)}
        }
        try{select(conversation);test()}finally{select(prior)}
    }
    private fun press(text:String) {
        val buttons=screen.onAllNodes(hasText(text) and hasClickAction() and isEnabled())
        screen.waitUntil(15_000){buttons.fetchSemanticsNodes().isNotEmpty()}
        buttons.onLast().performSemanticsAction(SemanticsActions.OnClick)
    }
    private fun message(label:String){
        screen.onNodeWithTag("chat-messages").performScrollToNode(hasText(label))
        press(label)
    }
    private fun state(label:String){
        screen.waitUntil(20_000){screen.onAllNodes(hasStateDescription(label)).fetchSemanticsNodes().isNotEmpty()}
    }
    private fun locate(view:View,report:Boolean):WebView? {
        if(view is WebView && view.isShown && view.settings.javaScriptEnabled){
            // loadDataWithBaseURL can expose about:blank as the history URL.
            // The full-screen viewer assigns the exact document to its tag.
            if(report && view.url?.startsWith("https://appassets.androidplatform.net/report/index.html")==true)return view
            val document=view.tag as? String
            if(!report&&document!=null&&("QA16 pulse" in document||"负载75Ω" in document))return view
        }
        if(view is ViewGroup)for(i in 0 until view.childCount)locate(view.getChildAt(i),report)?.let{return it}
        return null
    }
    private fun js(code:String,report:Boolean=false):String{
        val done=CountDownLatch(1)
        var value:String?=null
        var requested=false
        screen.waitUntil(5_000){
            screen.runOnUiThread{
                val view=WindowInspector.getGlobalWindowViews().firstNotNullOfOrNull{locate(it,report)}
                if(view!=null && !requested){
                    requested=true
                    view.evaluateJavascript(code){value=it;done.countDown()}
                }
            }
            requested
        }
        check(done.await(5,TimeUnit.SECONDS))
        return checkNotNull(value)
    }
    private fun touch(state:String,selector:String,report:Boolean=false) {
        val pair=JSONArray(js("(()=>{const r=document.querySelector('$selector').getBoundingClientRect();return [(r.x+r.width/2)/innerWidth,(r.y+r.height/2)/innerHeight]})()",report))
        val x=pair.getDouble(0).toFloat()
        val y=pair.getDouble(1).toFloat()
        check(x in 0f..1f && y in 0f..1f)
        screen.onNode(hasStateDescription(state)).performTouchInput{click(Offset(width*x,height*y))}
    }

    @Test fun distinguishStaticDrawingAndLiveButton() = fixture {
        val ready="可视化已载入"
        message("打开静态示意图 · 正脉冲 QA16")
        state(ready)
        check(js("document.querySelector('svg path').getTotalLength()>200")== "true")
        press("放大");press("复位");state(ready)
        press("关闭")
        message("打开交互图 · 负载按钮 QA16")
        state(ready)
        check(js("document.querySelector('#load').textContent").contains("75Ω"))
        touch(ready,"#load")
        screen.waitUntil(5_000){js("document.querySelector('#load').textContent").contains("25Ω")}
        press("复位")
        state(ready)
        screen.waitUntil(5_000){js("document.querySelector('#load').textContent").contains("75Ω")}
        press("关闭")
    }

    @Test fun adjustCancelAndVerifyReportWave() = fixture {
        message("材料与进度 · 整理报告 · 2 条记录")
        ui.waitText("模型请求高推理，各阶段实际采用档位未回传")
        ui.waitText("first.invalid · 成功")
        ui.waitText("second.invalid · 失败")
        ui.waitText("已选材料 · QA15-reflection.pdf")
        message("打开研究报告")
        state("报告已排版")
        val original=js("document.body.innerText",true)
        check(original.contains("反射方向与电压极性 QA16"))
        press("调整范围")
        press("扩展联网检索")
        ui.waitText("✓ 扩展联网检索")
        screen.onNode(hasText("补充材料与方向") and hasSetTextAction()).performTextReplacement("试验另一段记录")
        press("取消调整")
        check(js("document.body.innerText",true)==original)
        press("开波形")
        ui.waitText("反射电压 0.6 V")
        press("返回报告")
        state("报告已排版")
        check(js("document.body.innerText",true)==original)
        screen.runOnIdle{check(client.researchRun==null && !client.chatBusy)}
        press("关闭")
    }

    @Test fun returnFromReportParagraphToSamePlace() = fixture {
        message("打开研究报告")
        val ready="报告已排版"
        state(ready)
        val selector="a[href*=\"/report/material/0\"]"
        check(js("document.querySelectorAll('$selector').length",true)=="1")
        js("document.querySelector('$selector').scrollIntoView({block:'center'})",true)
        screen.waitUntil(5_000){js("scrollY",true).toDouble()>40}
        val before=js("scrollY",true).toDouble()
        touch(ready,selector,true)
        ui.waitText("6 / 19")
        screen.waitUntil(15_000){
            Thread.sleep(150)
            val latest=runBlocking{client.apiCall("workspace/reading-state") as? JSONObject}
            val source=latest?.optJSONObject("source")
            source?.optInt("page")==6 && source?.optString("name")=="QA15-reflection.pdf"
        }
        screen.waitForIdle()
        press("返回对话")
        state(ready)
        screen.waitUntil(8_000){abs(js("scrollY",true).toDouble()-before)<12.0}
        press("关闭")
    }
}
