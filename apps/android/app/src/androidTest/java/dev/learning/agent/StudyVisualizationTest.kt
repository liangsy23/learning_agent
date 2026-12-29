package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.view.inspector.WindowInspector
import android.webkit.WebView
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import org.json.JSONObject
import org.junit.Assume
import org.junit.Rule
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Offline fixtures only. The viewer receives native gestures, JS just reports the resulting state. */
class StudyVisualizationTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ready = hasStateDescription("可视化已载入")
    private val html = """
        <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=4">
        <style>
          body{margin:0;padding:40px 10vw}
          #track{position:relative;height:96px;background:#eff5ff;touch-action:none;user-select:none}
          #track:before{content:'';position:absolute;top:47px;width:100%;height:2px;background:#899ab0}
          #point{position:absolute;left:25%;top:50%;transform:translate(-50%,-50%);
                 width:32px;height:32px;background:#1975da;border-radius:50%}
        </style>
        <div id="track"><div id="point"></div></div>
        <p>负载电阻 <output id="load" data-moves="0">25</output> Ω</p>
        <script>
          const track = document.querySelector('#track'), load = document.querySelector('#load');
          track.onpointerdown = e => track.setPointerCapture(e.pointerId);
          track.onpointermove = e => {
            if (!track.hasPointerCapture(e.pointerId)) return;
            const box = track.getBoundingClientRect();
            const value = Math.max(0, Math.min(100, Math.round(100 * (e.clientX-box.left) / box.width)));
            document.querySelector('#point').style.left = value + '%';
            load.textContent = String(value);
            load.dataset.moves = String(Number(load.dataset.moves) + 1);
          };
        </script>
    """.trimIndent()

    private fun sample(type: String, title: String, data: String) = JSONObject()
        .put("render_type", type).put("presentation", JSONObject().put("title", title))
        .put("payload", JSONObject().put("data", data))

    private fun viewer(node: View): WebView? {
        if (node is WebView && node.isShown && node.tag == html) return node
        if (node is ViewGroup) for (i in 0 until node.childCount) viewer(node.getChildAt(i))?.let { return it }
        return null
    }

    private fun inspect(): JSONObject {
        val done = CountDownLatch(1)
        var result: String? = null
        screen.runOnUiThread {
            val web = checkNotNull(WindowInspector.getGlobalWindowViews().firstNotNullOfOrNull(::viewer))
            with(web.settings) {
                check(javaScriptEnabled && !javaScriptCanOpenWindowsAutomatically)
                check(blockNetworkLoads && !allowFileAccess && !allowContentAccess && !domStorageEnabled)
            }
            web.evaluateJavascript("""
                (() => {
                  const box = document.querySelector('#track').getBoundingClientRect();
                  const out = document.querySelector('#load');
                  return { value:Number(out.textContent), moves:Number(out.dataset.moves),
                    x:(box.left+box.width/4)/innerWidth, y:(box.top+box.height/2)/innerHeight,
                    end:(box.left+box.width*0.75)/innerWidth, scale:visualViewport.scale,
                    isolated:['AlanMath','AlanNote','LearningSchool','Android'].every(k=>typeof window[k]==='undefined'),
                    policy:document.querySelector('meta[http-equiv="Content-Security-Policy"]').content };
                })()
            """.trimIndent()) { result = it; done.countDown() }
        }
        check(done.await(5, TimeUnit.SECONDS))
        return JSONObject(checkNotNull(result)).also {
            check(it.getBoolean("isolated"))
            val policy = it.getString("policy")
            check("default-src 'none'" in policy && "form-action 'none'" in policy && "base-uri 'none'" in policy)
        }
    }

    private fun initial(): JSONObject {
        screen.waitUntil(15000) { screen.onAllNodes(ready).fetchSemanticsNodes().isNotEmpty() }
        return inspect().also { check(it.getInt("value") == 25 && it.getInt("moves") == 0) }
    }

    @Test fun dragResetReopenAndCheckViewerIsolation() {
        Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13") && android.os.Build.VERSION.SDK_INT >= 29)
        val diagram = sample("svg", "线路", """<svg viewBox="0 0 200 80"><path d="M10 40H190" stroke="blue"/></svg>""")
        val chart = sample("html", "负载", html)
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()) {
                AgentVisualization(diagram)
                AgentVisualization(chart)
            } } }
        }
        screen.onNodeWithText("打开静态示意图 · 线路").assertIsDisplayed()
        val open = "打开交互图 · 负载"
        screen.onNodeWithText(open).assertIsDisplayed().performClick()
        val start = initial()
        screen.onNode(ready).performTouchInput {
            val y = height * start.getDouble("y").toFloat()
            swipe(Offset(width * start.getDouble("x").toFloat(), y),
                Offset(width * start.getDouble("end").toFloat(), y), durationMillis = 650)
        }
        screen.waitUntil(5000) { inspect().let { it.getInt("moves") > 0 && it.getInt("value") in 65..80 } }
        screen.onNodeWithText("放大").performClick()
        screen.waitUntil(5000) { inspect().getDouble("scale") > start.getDouble("scale") + 0.01 }
        screen.onNodeWithText("复位").performClick()
        val reset = initial()
        check(kotlin.math.abs(reset.getDouble("scale") - start.getDouble("scale")) < 0.01)
        screen.onNodeWithText("关闭").performClick()
        screen.onNode(ready).assertDoesNotExist()
        screen.onNodeWithText(open).performClick()
        initial()
        screen.onNodeWithText("关闭").performClick()
        screen.onNodeWithText(open).assertIsDisplayed()
    }
}
