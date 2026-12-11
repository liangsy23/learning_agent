package dev.learning.agent

import android.graphics.Bitmap
import android.view.View
import android.view.ViewGroup
import android.view.inspector.WindowInspector
import android.webkit.WebView
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicReference
import org.junit.Rule
import org.junit.Test

class ProjectReportJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun openProjectReportAtSectionFour() {
        val args = InstrumentationRegistry.getArguments()
        val inst = InstrumentationRegistry.getInstrumentation()
        val ui = CurrentUi(screen)
        val title = requireNotNull(args.getString("reportTitle"))
        val dest = File(inst.targetContext.cacheDir, "project-report-"+requireNotNull(args.getString("fixture"))).apply { mkdirs() }
        fun shot(name: String) {
            val bitmap = checkNotNull(inst.uiAutomation.takeScreenshot())
            File(dest, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }
            bitmap.recycle()
        }
        fun inspect(js: String): String {
            fun find(view: View): WebView? {
                if (view is WebView && view.isShown && view.url?.contains("/report/") == true) return view
                if (view is ViewGroup) for (i in 0 until view.childCount) find(view.getChildAt(i))?.let { return it }
                return null
            }
            val value = AtomicReference<String>()
            inst.runOnMainSync {
                val web = WindowInspector.getGlobalWindowViews().firstNotNullOfOrNull(::find)
                checkNotNull(web).evaluateJavascript(js) { value.set(it) }
            }
            screen.waitUntil(8000) { value.get() != null }
            return value.get()
        }
        ui.login(args); ui.waitText("跟进"); ui.chat(); ui.icon("对话记录")
        screen.waitUntil(20_000) { screen.onAllNodes(hasText("归档") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(hasScrollToIndexAction()).onLast().performScrollToNode(hasText(title))
        ui.click(title)
        val open = hasText("打开研究报告") and hasClickAction()
        screen.onAllNodes(hasScrollToIndexAction()).onFirst().performScrollToNode(open)
        screen.onAllNodes(open).onFirst().performClick()
        screen.waitUntil(60_000) { screen.onAllNodes(hasStateDescription("报告已排版")).fetchSemanticsNodes().isNotEmpty() }
        ui.waitText("部分研究未完成")
        shot("warning")
        val data = JSONObject(inspect("""(()=>{const h=[...document.querySelectorAll('h1,h2,h3,h4')];return {headings:h.map(x=>x.textContent),tables:document.querySelectorAll('table').length,formula:document.querySelectorAll('.katex,math').length,width:document.documentElement.scrollWidth,viewport:innerWidth,hasA17:document.body.innerText.includes('A17'),hasB22:document.body.innerText.includes('B22')}})()"""))
        File(dest,"layout.json").writeText(data.toString())
        check(data.getBoolean("hasA17") && data.getBoolean("hasB22"))
        check(data.getInt("width") <= data.getInt("viewport") + 2)
        check(data.getInt("tables") > 0 || data.getInt("formula") > 0)
        val headings = data.getJSONArray("headings")
        val selected = (0 until headings.length()).map { headings.getString(it) }
            .firstOrNull { Regex("""^\s*(?:第?四[章节、.：]|4(?:[.．、：\s]|$)|第\s*4\s*[章节])""").containsMatchIn(it) }
        checkNotNull(selected) { "未找到第四节标题" }
        inspect("(()=>{const e=[...document.querySelectorAll('h1,h2,h3,h4')].find(v=>v.textContent==="+JSONObject.quote(selected)+");e.scrollIntoView({behavior:'instant'});return e.getBoundingClientRect().top})()")
        screen.waitUntil(4000) { inspect("Math.round([...document.querySelectorAll('h1,h2,h3,h4')].find(v=>v.textContent==="+JSONObject.quote(selected)+").getBoundingClientRect().top)").toInt() in -6..16 }
        android.os.SystemClock.sleep(800)
        shot("section4")
        val visible = JSONArray(inspect("""[...document.querySelectorAll('h1,h2,h3,h4,p,li,td')].filter(x=>{const r=x.getBoundingClientRect();return r.top>=0&&r.top<innerHeight}).slice(0,20).map(x=>x.innerText)"""))
        File(dest,"visible.json").writeText(visible.toString())
        check(visible.length()>0)
    }
}
