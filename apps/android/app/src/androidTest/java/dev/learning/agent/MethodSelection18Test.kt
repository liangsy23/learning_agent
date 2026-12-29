package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Isolated QA17 PDF. Inject extracted text, then exercise the real workbook and reader. */
class MethodSelection18Test {
    @get:Rule val screen=createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
    private fun find(view:View):WebView?{
        if(view is WebView && view.tag=="alan-workbook")return view
        if(view is ViewGroup)for(i in 0 until view.childCount)find(view.getChildAt(i))?.let{return it}
        return null
    }
    private fun js(script:String):String? {
        val latch=CountDownLatch(1)
        var answer:String?=null
        screen.runOnUiThread{
            val web=find(screen.activity.window.decorView)
            if(web==null)latch.countDown() else web.evaluateJavascript(script){answer=it;latch.countDown()}
        }
        check(latch.await(5,TimeUnit.SECONDS))
        return answer
    }
    private fun ready(condition:String){
        screen.waitUntil(20_000){js("Boolean("+condition+")")=="true"}
    }
    private fun click(id:String){
        // openWork paints the page before persisting the workspace. During that
        // interval hub.show() intentionally ignores navigation.
        ready("!AlanHub.switching && document.querySelector('$id')?.offsetWidth")
        js("setTimeout(()=>document.querySelector('$id').click(),0)")
    }
    @Test fun openExcerptCompareSelectionAndReturnToPage(){
        val args=InstrumentationRegistry.getArguments()
        check(args.getString("origin")?.trimEnd('/')=="http://127.0.0.1:17613")
        ui.login(args)
        val client=screen.runOnIdle{ViewModelProvider(screen.activity)[Client::class.java]}
        val source=runBlocking {
            val row=(client.workspace("exams") as JSONArray).objects().single{it.getString("topic")=="双端手写 QA17"}
            (client.workspace("exams/"+row.getString("id")) as JSONObject).getJSONObject("source")
        }
        val text="Line reflection - QA page 18"
        val region=PdfRegion(18,.05f,.15f,.7f,.1f)
        val selection=region.selection().put("kind","text").put("text",text)
        val input=workbookSelection(source.getString("asset_id"),source.getString("name"),18,null,selection)
        ui.click("作业本")
        screen.waitForIdle()
        ready("window.Assignment?.initialized && !AlanHub.switching")
        js("Assignment.open(JSON.parse("+JSONObject.quote(input.toString())+"))")
        ready("!AlanHub.switching&&!AlanHub.visible()&&book.assignment?.question==='Line reflection - QA page 18'&&book.sources[0].page===18")
        js("""
            window.selectionTestId=book.id;
            const sample18={id:crypto.randomUUID(),width:4,color:'#183352',points:[[180,250,.5],[310,300,.8]]};
            page().strokes.push(sample18);save();drawInk();
            Assignment.select([[.05,.05],[.6,.45]],'box');
        """)
        ready("document.querySelector('#range').textContent.includes('选区')")
        click("#assignmentTitle")
        ready("document.querySelector('#taskText')?.value==='Line reflection - QA page 18'")
        js("document.querySelector('#taskChange').value='特性阻抗 50 Ω，负载 75 Ω，入射电压 3 V'")
        click("#taskPlot")
        ui.waitText("反射电压 0.6 V")
        screen.onNodeWithContentDescription("本次作答选区").assertExists()
        ui.click("返回原稿")
        ready("book.id===window.selectionTestId&&page().strokes.length===1&&document.querySelector('#range').textContent.includes('选区')")
        click("#bookSources button")
        click("#linked button")
        ui.waitText("18 / 19")
        ui.waitText("第 18 页选区")
        ui.click("查看作业选文")
        ui.waitText(text)
        screen.waitUntil(15_000){
            Thread.sleep(150)
            val last=runBlocking {client.apiCall("workspace/reading-state") as? JSONObject}
            last?.optJSONObject("source")?.optInt("page")==18
        }
        ui.click("放进作业")
        screen.waitForIdle()
        ready("!AlanHub.switching&&!AlanHub.visible()&&book.id!==window.selectionTestId&&book.sources?.length===1&&book.sources[0].selection?.kind==='region'&&book.sources[0].page===18")
        ready("book.sources[0].selection.rects[0].length===4 && page().strokes.length===0")
        click("#books")
        ready("AlanHub.visible()")
    }
}
