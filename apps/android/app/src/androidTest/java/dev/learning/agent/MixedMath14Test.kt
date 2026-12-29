package dev.learning.agent

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.foundation.layout.width
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Rule
import org.junit.Test
import java.util.concurrent.ConcurrentHashMap

class MixedMath14Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private fun browsers(view: View): List<WebView> = when (view) {
        is WebView -> listOf(view)
        is ViewGroup -> (0 until view.childCount).flatMap { browsers(view.getChildAt(it)) }
        else -> emptyList()
    }
    @Test fun inlineListAndScrollableDisplay() {
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13"))
        val math = "\\frac{1+\\Gamma}{1-\\Gamma}+".repeat(14)+"1"
        val example = "- 上半平面 \$x>0\$ 为感性，下半平面为容性，绕圆一圈为 \$\\lambda/2\$，再比较 \$Z_{in}\$ 和 \$\\Gamma\$。\n\n\$\$\n$math\n\$\$\n\n|项目|参数|说明|波形|边界|计算结果|驻波比|末列|\n|---|---|---|---|---|---|---|---|\n|反射|负载|短路|反相|终端|负一|无穷|记号|"
        val phase=androidx.compose.runtime.mutableIntStateOf(0)
        val row=(1..9).joinToString("&"){"Z_{in,$it}+1"}
        val matrix="\\begin{bmatrix}$row\\\\$row\\end{bmatrix}"
        screen.runOnUiThread {
            screen.activity.setContent {
                MaterialTheme {
                    androidx.compose.runtime.key(phase.intValue==2) {
                        LearningText(if(phase.intValue==2)example.replace(math,matrix) else example,
                          Modifier.width(302.dp), streaming=phase.intValue==0)
                    }
                }
            }
        }
        val js = """
            (() => {
              const f = document.querySelector('#formula');
              if(!f || !f.querySelector('.katex')) return '';
              if (f.querySelector('.katex-display')) {
                f.scrollLeft = f.scrollWidth;
                return f.scrollWidth > f.clientWidth && f.scrollLeft > 0 && f.scrollWidth-f.clientWidth-f.scrollLeft < 2 && document.documentElement.scrollWidth <= innerWidth+1 ? 'wide' : '';
              }
              const walk = document.createTreeWalker(f,NodeFilter.SHOW_TEXT);
              while(walk.nextNode()) {
                const t=walk.currentNode, i=t.data.indexOf('上');
                if(i<0)continue;
                const r=document.createRange(); r.setStart(t,i); r.setEnd(t,i+1);
                const b=r.getBoundingClientRect(), k=f.querySelector('.katex').getBoundingClientRect();
                if (b.width>=16 && b.height>=16 && Math.abs((b.top+b.bottom-k.top-k.bottom)/2)<5 &&
                  f.scrollWidth <= f.clientWidth+1 && f.clientHeight>40 && Math.abs(innerWidth-f.clientWidth)<2)
                  return 'han';
              }
              return '';
            })()
        """.trimIndent()
        for (i in 0..2) {
          val good = ConcurrentHashMap.newKeySet<String>()
          screen.runOnIdle { phase.intValue=i }
          screen.waitForIdle()
          screen.waitUntil(15000) {
            screen.runOnUiThread {
                browsers(screen.activity.window.decorView).forEach { it.evaluateJavascript(js) { s -> good.add(s) } }
            }
            "\"han\"" in good && "\"wide\"" in good
          }
        }
        val table=screen.onAllNodes(hasScrollAction() and SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsProperties.HorizontalScrollAxisRange)).onFirst()
        repeat(4){table.performTouchInput { swipeLeft() };screen.waitForIdle()}
        screen.waitForIdle()
        val range=table.fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsProperties.HorizontalScrollAxisRange]
        check(range.value()>0 && range.value()>=range.maxValue()-1)
    }
}
