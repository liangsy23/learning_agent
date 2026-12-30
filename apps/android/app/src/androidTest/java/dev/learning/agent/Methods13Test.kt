package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.util.concurrent.CountDownLatch
import org.junit.Rule
import org.junit.Test

/** Isolated account only. The timed paper fixture has two questions. No model calls. */
class Methods13Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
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
    private fun ready(test:String) {
        val until=android.os.SystemClock.elapsedRealtime()+30000
        while(javascript("Boolean("+test+")")!="true"){
            check(android.os.SystemClock.elapsedRealtime()<until){
                "WebView check failed: "+test+" state="+javascript("""
                  JSON.stringify({state:document.readyState,hub:typeof window.AlanHub,assignment:typeof window.Assignment,
                    buttons:document.querySelectorAll('[data-sh=new]').length,
                    boot:document.getElementById('boot')?.hidden,bodyWidth:document.body?.clientWidth,
                    visible:window.AlanHub?.visible(),title:document.querySelector('.sh-head h1')?.textContent,
                    savedStatus:document.querySelector('#save span')?.textContent})
                """)
            }
            Thread.sleep(100)
        }
    }
    private fun tap(selector:String) {
        ready("document.querySelector(\""+selector+"\")?.offsetWidth")
        // A click can synchronously switch the embedded view or open a native
        // dialog. Return the evaluation callback before that transition.
        javascript("setTimeout(()=>document.querySelector(\""+selector+"\")?.click(),0)")
    }
    private fun openShelf(){
        ui.login(InstrumentationRegistry.getArguments())
        ui.click("作业本")
        // Advance the Compose test clock before handing control to WebView.
        // A plain JS poll cannot apply pending recompositions by itself.
        screen.waitForIdle()
        screen.waitUntil(15_000) {
            var mounted=false
            screen.runOnUiThread { mounted=editor(screen.activity.window.decorView)!=null }
            mounted
        }
        ready("window.Assignment?.initialized && !AlanHub.switching")
        if(javascript("AlanHub.visible()")=="false")tap("#books")
        ready("window.AlanHub?.visible() && document.querySelector('[data-sh=new]')?.offsetWidth")
        screen.waitForIdle()
        ui.waitText("跟进")
    }
    private fun selectMethod(label:String) {
        ui.icon("学习方法")
        ui.click(label)
        ui.waitText(label+" ▾")
    }
    @Test fun writingAndWave() {
        openShelf()
        ui.captureReview("A01-workbook")
        javascript("document.querySelector('[data-sh=growth]')?.scrollIntoView({block:'end'})")
        ready("document.querySelector('[data-sh=growth]')?.getBoundingClientRect().bottom<=innerHeight+1")
        ui.captureReview("A01-footer")
        javascript("document.querySelector('[data-sh=new]')?.scrollIntoView({block:'start'})")
        tap("[data-sh=new]")
        ready("document.querySelector('#emptyBook')?.offsetWidth || !AlanHub.visible()")
        javascript("document.querySelector('#emptyBook')?.click()")
        ready("!AlanHub.visible() && !AlanHub.switching")
        screen.waitForIdle()
        screen.waitUntil(10000){screen.onAllNodesWithContentDescription("搜索").fetchSemanticsNodes().isEmpty()}
        ui.captureReview("A05-writing")
        tap("#assignmentTitle")
        ready("document.querySelector('#taskNo')")
        javascript("""
          document.querySelector('#taskNo').value='第 8 题';
          document.querySelector('#taskText').value='特性阻抗 50 Ω，负载 50 Ω，入射电压 3 V';
          document.querySelector('#taskChange').value='负载改为 75 Ω';
        """)
        tap("#submit")
        ready("document.querySelector('#assignmentTitle').textContent.includes('75 Ω')")
        javascript("""
          (()=>{
            const el=document.querySelector('#right'),r=el.getBoundingClientRect(),capture=el.setPointerCapture;
            try {
              el.setPointerCapture=()=>{};
              for(const [type,d,p] of [['pointerdown',0,.2],['pointermove',25,.7],['pointerup',30,0]])
                el.dispatchEvent(new PointerEvent(type,{pointerType:'pen',pointerId:20,
                  clientX:r.x+r.width/2+d,clientY:r.y+r.height/2+d,pressure:p,button:0}));
            } finally { el.setPointerCapture=capture }
          })()
        """)
        ready("page().strokes.length===1 && page().strokes[0].points[0][2]===.2")
        tap("#undo")
        ready("page().strokes.length===0")
        tap("#redo")
        ready("page().strokes.length===1")
        tap("#assignmentTitle")
        tap("#taskPlot")
        ui.waitText("反射电压 0.6 V")
        ui.captureReview("A06-wave")
        val load=screen.onNode(hasText("负载 0–1000 Ω") and hasSetTextAction())
        load.performTextReplacement("1100")
        ui.waitText("请补齐参数并核对范围")
        load.performTextReplacement("0")
        ui.waitText("反射电压 -3.0 V")
        ui.click("复位")
        ui.waitText("反射电压 0.6 V")
        ui.click("播放")
        ui.click("暂停")
        ui.click("返回原稿")
        screen.waitForIdle()
        ready("page().strokes.length===1 && book.assignment.number==='第 8 题'")
        tap("#assignmentTitle")
        tap("#taskCopy")
        ready("book.derivedFrom && page().strokes.length===0 && book.assignment.number==='第 8 题'")
        tap("#books")
        ready("AlanHub.visible() && document.querySelectorAll('[data-book]').length>=2")
        screen.waitForIdle()
        ui.waitText("跟进")
    }

    @Test fun reopenPagesAndUndo() {
        openShelf()
        tap("[data-sh=new]")
        ready("document.querySelector('#emptyBook')?.offsetWidth || !AlanHub.visible()")
        javascript("document.querySelector('#emptyBook')?.click()")
        ready("!AlanHub.visible() && !AlanHub.switching")
        javascript("window.qaSavedBook=book.id")
        tap("#add")
        ready("book.at===1 && book.pages.length===2")
        tap("#add")
        ready("book.at===2 && book.pages.length===3")
        javascript("""
          (()=>{
            const el=document.querySelector('#right'),r=el.getBoundingClientRect(),capture=el.setPointerCapture;
            try {
              el.setPointerCapture=()=>{};
              for(const [type,d,p] of [['pointerdown',0,.4],['pointermove',15,.7],['pointerup',26,0]])
                el.dispatchEvent(new PointerEvent(type,{pointerType:'pen',pointerId:42,
                  clientX:r.x+r.width/2+d,clientY:r.y+r.height/2+d,pressure:p,button:0}));
            } finally { el.setPointerCapture=capture }
            Assignment.select([[.25,.15],[.75,.6]],'box');
          })()
        """)
        ready("page().strokes.length===1 && document.querySelector('#range').textContent.includes('选区')")
        tap("#books")
        ready("AlanHub.visible() && document.querySelector('[data-sh=new]')?.offsetWidth")
        tap("[data-sh=new]")
        tap("#emptyBook")
        ready("!AlanHub.visible() && !AlanHub.switching && book.id!==window.qaSavedBook && page().strokes.length===0")
        tap("#books")
        ready("Array.from(document.querySelectorAll('[data-book]')).some(b=>b.dataset.book===window.qaSavedBook)")
        javascript("Array.from(document.querySelectorAll('[data-book]')).find(b=>b.dataset.book===window.qaSavedBook).querySelector('.sh-open').click()")
        ready("!AlanHub.switching && book.id===window.qaSavedBook && book.at===2 && page().strokes.length===1")
        ready("document.querySelector('#range').textContent.includes('选区')")
        tap("#range")
        tap("#undo")
        ready("page().strokes.length===0")
        tap("#redo")
        ready("page().strokes.length===1")
        tap("#books")
        ready("AlanHub.visible()")
        ui.waitText("跟进")
    }

    @Test fun methodsAndResearchScope(){
        ui.login(InstrumentationRegistry.getArguments())
        selectMethod("深度研究")
        ui.waitText("先拟定提纲")
        if(screen.onAllNodes(hasText("只用本课资料")).fetchSemanticsNodes().isNotEmpty())ui.click("只用本课资料")
        ui.waitText("✓ 只用本课资料")
        ui.click("扩展联网检索")
        ui.waitText("✓ 扩展联网检索")
        ui.icon("返回普通对话")
        selectMethod("费曼学习")
        ui.waitText("转写手写讲述")
        ui.waitText("第 1 轮")
        ui.icon("返回普通对话")
        selectMethod("苏格拉底式引导")
        ui.waitText("第 1 轮")
        ui.icon("返回普通对话")
        selectMethod("交互可视化")
        ui.click("打开反射波试算")
        ui.waitText("请补齐参数并核对范围")
        for((label,value) in listOf("特性阻抗 1–1000 Ω" to "50","负载 0–1000 Ω" to "25","入射电压 −50–50 V" to "3")){
            screen.onNode(hasText(label) and hasSetTextAction()).performTextReplacement(value)
        }
        ui.waitText("反射电压 -1.0 V")
        ui.click("带回对话继续问")
        ui.waitText("试算 25.0 Ω")
        ui.icon("返回普通对话")
        ui.waitText("方法 ▾")
    }

    @Test fun timedExamDraft(){
        openShelf()
        ui.click("模拟考试")
        ui.waitText("自测记录")
        ui.click("新建")
        ui.waitText("考查内容")
        ui.click("题型与题量")
        screen.onAllNodes(hasText("+") and hasClickAction()).onFirst().performClick()
        ui.click("应用")
        ui.waitText("题量计划 · 1 题 · 单选 1 题")
        ui.click("题型与题量")
        screen.onAllNodes(hasText("−") and hasClickAction()).onFirst().performClick()
        ui.click("应用")
        val topic=screen.onNode(hasText("考查内容") and hasSetTextAction())
        topic.performTextReplacement("参考第 8 题，单选 2 题，三道计算")
        ui.waitText("5 题 · 单选 2 题、计算 3 题")
        topic.performTextReplacement("反射系数 2 道计算题")
        ui.waitText("2 题 · 计算")
        ui.back()
        ui.click("模拟测验")
        ui.waitText("剩余")
        ui.click("A · 同相")
        ui.waitText("✓ A · 同相")
        ui.waitText("答案已同步")
        ui.click("交卷")
        ui.waitText("第 2 题未作答")
        ui.click("返回补答")
        ui.click("2 未答")
        screen.onAllNodes(hasText("提示本题") and hasClickAction()).onLast().performSemanticsAction(SemanticsActions.OnClick)
        ui.waitText("分母取两阻抗之和")
        ui.click("手写步骤 · 0 笔")
        val canvas=screen.onNodeWithContentDescription("本题手写纸")
        canvas.performScrollTo().performTouchInput{swipe(centerLeft,centerRight,420)}
        ui.waitText("手写步骤 · 1 笔")
        ui.waitText("2 已答")
        ui.back()
        ui.waitText("自测记录")
        ui.click("模拟测验")
        ui.waitText("✓ A · 同相")
        ui.waitText("分母取两阻抗之和")
        ui.waitText("手写步骤 · 1 笔")
        check(screen.onAllNodes(hasText("提示本题")).fetchSemanticsNodes().size==1)
        ui.back()
    }
}
