package dev.learning.agent

import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.view.inspector.WindowInspector
import android.webkit.WebView
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test
import java.util.UUID
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicInteger

/** The screen, lifecycle, foreground event stream and workbook bridge are real.
 * Research, chat and the extra unscheduled course use synthetic HTTP responses. */
class MethodContinuity19Test {
    companion object {
        private const val ORIGIN = "http://127.0.0.1:17613"
        @BeforeClass @JvmStatic fun requireIsolatedProfile() {
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            val args = InstrumentationRegistry.getArguments()
            require(context.packageName == "dev.learning.agent.alanqa13")
            require(args.getString("origin")?.trimEnd('/') == ORIGIN)
            val name = requireNotNull(args.getString("account"))
            require(name.startsWith("qa-") && name.length > 3)
            Classes(context).rememberedSession()?.let { require(it.origin == ORIGIN && it.account == name) }
        }
    }

    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private fun id() = UUID.randomUUID().toString()
    private val conversation = id()
    private val outline = id()
    private val course = id()
    private val turns = CopyOnWriteArrayList<JSONObject>()
    private val cancelled = CopyOnWriteArrayList<String>()
    private val reads = AtomicInteger()
    private val catalogueReads = AtomicInteger()
    private val topic = JSONArray().put(JSONObject().put("title","核对极性").put("overview","读两份材料"))
    private val progress = JSONObject().put("scope","course").put("stage","核对材料")
        .put("materials", JSONArray(listOf("讲义甲","讲义乙")))
        .put("tools",JSONArray().put(JSONObject().put("host","first.invalid").put("status","成功"))
            .put(JSONObject().put("host","second.invalid").put("status","成功")))
    private val messages = JSONArray().put(JSONObject().put("ordinal",1).put("id",outline)
        .put("role","assistant").put("text","提纲").put("data",JSONObject().put("products",JSONArray()
            .put(JSONObject().put("research_outline",JSONObject().put("sub_topics",topic)
                .put("progress",JSONObject().put("scope","course").put("stage","提纲")))))))
    private var research: JSONObject? = null
    private val ordinary = "普通问题的独立回答"
    private val draft = "已核对第一段，第二段待核实"
    private val finalText = "已用补充条件核对第二段"

    private fun add(run:String, role:String, text:String, data:JSONObject = JSONObject()) {
        messages.put(JSONObject().put("id",id()).put("ordinal",messages.length()+1)
            .put("role",role).put("text",text).put("data",data).put("run_id",run))
    }
    @Synchronized private fun finish(state:String,text:String) {
        val run = requireNotNull(research).getString("id")
        add(run,"assistant",text,JSONObject().put("research_from",outline).put("research_state",state)
            .put("research_outline_items",topic).put("research_progress",progress))
        research = null
    }
    @Synchronized private fun fixture(chain:Interceptor.Chain):Response {
        val req = chain.request()
        val path = req.url.encodedPath
        var mime = "application/json"
        val body = when {
            path == "/api/classroom/courses" -> {
                catalogueReads.incrementAndGet()
                JSONArray().put(JSONObject().put("id",course).put("name","未排课选修 QA19"))
            }
            path == "/api/agent/current" || path == "/api/agent/conversations/$conversation" -> {
                reads.incrementAndGet()
                JSONObject().put("id",conversation).put("messages",messages).put("research_run",research)
            }
            path == "/api/agent/conversations/$conversation/turns" -> {
                val buffer = Buffer()
                requireNotNull(req.body).writeTo(buffer)
                val turn = JSONObject(buffer.readUtf8())
                turns.add(turn)
                val run = turn.getString("id")
                add(run,"user",turn.getString("text"))
                val result = JSONObject().put("id",run).put("state","running")
                if (turn.optJSONObject("config")?.optBoolean("background_research")==true) {
                    research = result.put("background_research",true).put("research_progress",progress)
                } else add(run,"assistant",ordinary)
                result
            }
            path.endsWith("/events") -> {
                mime = "application/x-ndjson"
                val run = path.removeSuffix("/events").substringAfterLast('/')
                """{"event":"snapshot","data":{"id":"$run","state":"completed"}}""" + "\n"
            }
            path.endsWith("/cancel") -> {
                cancelled.add(path.removeSuffix("/cancel").substringAfterLast('/'))
                finish("cancelled",draft)
                JSONObject().put("accepted",true)
            }
            else -> JSONArray()
        }
        return Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(200).message("fixture")
            .body(body.toString().toResponseBody(mime.toMediaType())).build()
    }

    private fun report(label:String) = InstrumentationRegistry.getInstrumentation().sendStatus(2,
        Bundle().apply { putString("stream","\n$label\n") })
    private fun backgroundAndReturn(onStopped:()->Unit = {}) {
        val scenario = screen.activityRule.scenario
        scenario.moveToState(Lifecycle.State.CREATED)
        val before = reads.get()
        try { onStopped() } finally { scenario.moveToState(Lifecycle.State.RESUMED) }
        screen.waitUntil(15_000) { reads.get()>before }
        screen.waitForIdle()
    }
    private fun researchFlow(client:Client) {
        val supplement = "用第二份讲义的参考方向"
        val history = screen.onNodeWithTag("chat-messages")
        history.performScrollToNode(hasText("后台开始研究"))
        ui.click("后台开始研究")
        ui.waitText("后台研究 · 进行中")
        val original = turns.single()
        check(original.getString("research_from")==outline)
        val first = original.getString("id")
        screen.runOnIdle { check(client.mode==LearningMode.Auto && client.researchRun?.getString("id")==first) }
        screen.onNodeWithContentDescription("向阿蓝提问").performTextReplacement("另问一句，驻波是什么？")
        ui.icon("发送")
        ui.waitText(ordinary)
        val foreground = turns[1]
        check(foreground.getString("capability")=="chat" && foreground.getString("id")!=first)
        backgroundAndReturn()
        screen.runOnIdle {
            check(!client.chatBusy && client.researchRun?.getString("id")==first)
            check(client.messages.single { it.text==ordinary }.runId==foreground.getString("id"))
        }
        report("M40 foreground answer survived stop/resume with research running")
        ui.click("停止研究")
        ui.waitText("按新范围另做一份")
        check(cancelled.toList()==listOf(first))
        ui.click("材料与进度 · 核对材料 · 2 条记录")
        ui.waitText("已选材料 · 讲义甲、讲义乙")
        ui.waitText("first.invalid · 成功")
        ui.waitText("second.invalid · 成功")
        ui.click("材料与进度 · 核对材料 · 2 条记录")
        screen.onNode(hasText("补充材料与方向") and hasSetTextAction()).performTextReplacement(supplement)
        ui.click("按新范围另做一份")
        ui.waitText("后台研究 · 进行中")
        val resumed = turns[2]
        check(resumed.getString("research_from")==outline && resumed.getString("id")!=first)
        with(resumed.getJSONObject("config")) {
            check(getString("research_resume")==first && getString("research_supplement")==supplement)
            check(getString("research_scope")=="course" && getJSONArray("confirmed_outline").similarToTopic())
        }
        backgroundAndReturn { finish("completed",finalText) }
        screen.waitUntil(15_000) { client.messages.any { it.text==finalText } && client.researchRun==null }
        backgroundAndReturn()
        screen.runOnIdle {
            check(turns.size==3 && !client.chatBusy)
            for ((answer,run) in listOf(ordinary to foreground.getString("id"), draft to first, finalText to resumed.getString("id"))) {
                check(client.messages.single { it.role=="assistant" && it.runId==run }.text==answer)
            }
        }
        report("M40/M42 matching run IDs, retained draft, two sources, supplement and single final answer")
    }

    private fun JSONArray.similarToTopic() = length()==1 && getJSONObject(0).getString("title")=="核对极性"

    private fun webView(view:View,report:Boolean):WebView? {
        if (view is WebView && if(report)view.isShown && view.url?.startsWith("https://appassets.androidplatform.net/report/index.html")==true
            else view.tag=="alan-workbook") return view
        if (view is ViewGroup) for (i in 0 until view.childCount) webView(view.getChildAt(i),report)?.let { return it }
        return null
    }
    private fun js(script:String,report:Boolean=false):String? {
        val done = CountDownLatch(1)
        var result:String? = null
        screen.runOnUiThread {
            val view = if(report)WindowInspector.getGlobalWindowViews().firstNotNullOfOrNull { webView(it,true) }
                else webView(screen.activity.window.decorView,false)
            if (view==null) done.countDown() else view.evaluateJavascript(script) { result=it;done.countDown() }
        }
        screen.waitUntil(10_000) { done.count==0L }
        return result
    }
    private fun navigate(label:String) {
        // On HyperOS the supplement editor may regain its keyboard after resume.
        // Never dispatch Back here: the IME may already have closed by then.
        val ime = WindowInsetsCompat.Type.ime()
        var requested = false
        screen.waitUntil(12_000) {
            var visible = false
            screen.runOnUiThread {
                val window = screen.activity.window
                visible = ViewCompat.getRootWindowInsets(window.decorView)?.isVisible(ime)==true
                if (visible && !requested) {
                    WindowCompat.getInsetsController(window,window.decorView).hide(ime)
                    requested = true
                }
            }
            !visible && screen.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()
        }
        ui.click(label)
        screen.waitForIdle()
    }
    private fun courseFlow(client:Client) {
        screen.runOnIdle { check(client.timetable.none { it.optString("course_id")==course }) }
        navigate("作业本")
        screen.waitUntil(30_000) { js("!!window.Assignment?.initialized")=="true" }
        try {
            if (js("AlanHub.visible()")=="false") js("document.querySelector('#books').click()")
            screen.waitUntil(15_000) { js("!!document.querySelector('#taskCourse option[value=\"$course\"]')")=="true" }
            check(catalogueReads.get()>0)
            check(js("""(()=>{
                const menu=document.querySelector('#taskCourse');
                const ours=Array.from(menu.options).filter(c=>c.value==='$course');
                menu.value='$course';menu.dispatchEvent(new Event('change'));
                return ours.length===1 && ours[0].text==='未排课选修 QA19' &&
                    document.querySelector('#taskCourse').value==='$course' && !document.querySelector('[data-book]');
            })()""")=="true")
            report("M03 unscheduled course reached the real workbook course filter")
        } finally {
            // Remove only this test's synthetic catalogue entry, leave books untouched.
            js("""(()=>{
                const menu=document.querySelector('#taskCourse');
                if(menu){menu.value='';menu.dispatchEvent(new Event('change'))}
                cache.write('courses','$course',true).then(()=>window.qaCourseRemoved=true)
            })()""")
            screen.waitUntil(10_000) { js("!!window.qaCourseRemoved")=="true" }
        }
    }

    private fun choose(client:Client,id:String) = runBlocking { withContext(Dispatchers.Main) { client.chooseConversation(id) } }
    private fun isolated(extra:((Interceptor.Chain)->Response?)?=null, action:(Client)->Unit) {
        ui.login(InstrumentationRegistry.getArguments())
        ui.chat()
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        screen.waitUntil(20_000) { client.chatLoaded && !client.chatBusy && !client.restoring }
        val previous = screen.runOnIdle { client.conversationId }
        val priorDraft = screen.runOnIdle { client.chatDraft }
        val priorQuote = screen.runOnIdle { client.quote }
        val field = Client::class.java.getDeclaredField("http\$delegate").apply { isAccessible=true }
        val original = field.get(client) as Lazy<*>
        val transport = (original.value as OkHttpClient).newBuilder().addInterceptor { chain ->
            val path = chain.request().url.encodedPath
            extra?.invoke(chain) ?: if (path=="/api/classroom/courses" || path.startsWith("/api/agent/")) fixture(chain)
            else chain.proceed(chain.request())
        }.build()
        try {
            field.set(client,lazyOf(transport))
            choose(client,conversation)
            screen.waitForIdle()
            action(client)
        } finally {
            field.set(client,original)
            choose(client,previous)
            screen.runOnIdle { client.chatDraft=priorDraft; client.quote=priorQuote }
        }
    }
    @Test fun backgroundResearchAndUnscheduledCourse() = isolated { client ->
        researchFlow(client)
        courseFlow(client)
    }

    private fun verifyReportSource() {
        val ready = hasStateDescription("报告已排版")
        fun painted() = screen.waitUntil(15_000) { screen.onAllNodes(ready).fetchSemanticsNodes().isNotEmpty() }
        fun evaluate(script:String) = checkNotNull(js(script,true))
        painted()
        screen.onNodeWithText("返回跟进").assertIsDisplayed()
        check(evaluate("document.body.innerText.includes('核对结果 QA19')")=="true")
        val link = "document.querySelector('.course-reference')"
        evaluate("$link.scrollIntoView({block:'center'})")
        screen.waitUntil(5_000) { evaluate("scrollY").toDouble()>80 }
        val before = evaluate("scrollY").toDouble()
        val xy = JSONArray(evaluate("(()=>{const r=$link.getBoundingClientRect();return [(r.x+r.width/2)/innerWidth,(r.y+r.height/2)/innerHeight]})()"))
        val x = xy.getDouble(0).toFloat()
        val y = xy.getDouble(1).toFloat()
        check(x in 0f..1f && y in 0f..1f)
        screen.onNode(ready).performTouchInput { click(Offset(width*x,height*y)) }
        ui.waitText("6 / 19")
        screen.onAllNodes(ready).assertCountEquals(0)
        ui.click("返回研究报告")
        painted()
        screen.waitUntil(8_000) { kotlin.math.abs(evaluate("scrollY").toDouble()-before)<12.0 }
        ui.click("返回跟进")
        screen.waitUntil(8_000) { screen.onAllNodes(ready).fetchSemanticsNodes().isEmpty() }
        ui.waitText("打开研究报告")
        ui.click("打开研究报告")
        painted()
        InstrumentationRegistry.getInstrumentation().sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK)
        screen.waitUntil(8_000) { screen.onAllNodes(ready).fetchSemanticsNodes().isEmpty() }
        screen.onNodeWithText("打开研究报告").assertIsDisplayed()
    }

    /** Requires the existing QA15-reflection.pdf on the isolated account.
     * Directly opening the older conversation's report must leave the live chat alone. */
    @Test fun followResearchRetryAndReturn() {
        val current = id()
        val quote = id()
        val failed = id()
        val complete = id()
        val reportId = id()
        val ordinaryDraft = "这里还有一段没发出的普通问题"
        val ops = CopyOnWriteArrayList<String>()
        val inspected = CopyOnWriteArrayList<String>()
        val reports = CopyOnWriteArrayList<String>()
        val switches = AtomicInteger()
        var original = ""
        var pdf = ""
        fun key(run:String) = run.replace("-","").repeat(2)
        fun api(chain:Interceptor.Chain):Response? {
            if (original.isEmpty()) return null
            val request = chain.request()
            val path = request.url.encodedPath
            fun reply(data:Any,status:Int=200) = Response.Builder().request(request)
                .protocol(Protocol.HTTP_1_1).code(status).message("fixture")
                .body(data.toString().toResponseBody("application/json".toMediaType())).build()
            val queue = "/api/workspace/continuations"
            val run = when(ops.size) { 0,1 -> original; 2,3 -> failed; else -> complete }
            val state = when(ops.size) { 0 -> "running"; 1 -> "cancelled"; 2,3 -> "failed"; else -> "completed" }
            val reason = when(state) {
                "running" -> "正在研究"
                "cancelled" -> "已取消"
                "failed" -> "研究失败"
                else -> "报告已生成"
            }
            return when {
                path=="/api/agent/current" || path=="/api/agent/conversations/$current" -> {
                    if (path=="/api/agent/current") switches.incrementAndGet()
                    reply(JSONObject().put("id",current).put("messages",JSONArray().put(JSONObject()
                        .put("id",quote).put("ordinal",1).put("role","assistant").put("text","稍后继续核对普通问题"))))
                }
                path==queue -> {
                    val card = JSONObject().put("key",key(run)).put("run",run).put("state",state)
                        .put("kind","research").put("status","active").put("conversation",conversation)
                        .put("title","微波实验的匹配条件 QA19").put("reason",reason).put("updated",ops.size)
                    // Even a failed response has an assistant message, but it isn't a report.
                    if (state!="running") card.put("report",if(state=="completed")reportId else run)
                    reply(JSONArray().put(card))
                }
                path.startsWith("$queue/") -> {
                    val buffer = Buffer()
                    requireNotNull(request.body).writeTo(buffer)
                    val op = JSONObject(buffer.readUtf8()).getString("op")
                    ops.add(op+":"+path.substringAfterLast('/'))
                    if (ops.size==3) reply(JSONObject().put("detail","本次恢复请求受阻，请重试。"),503)
                    else reply(JSONObject().put("accepted",true))
                }
                path=="/api/agent/runs/$run" -> {
                    inspected.add(run)
                    if (inspected.size==1) return reply(JSONObject().put("detail","无法读取进度"),503)
                    val details = JSONObject(progress.toString())
                    val result = JSONObject().put("id",run).put("state",state).put("research_progress",details)
                    if (state=="failed") {
                        result.put("error","读取课件失败，请稍后重试。")
                        details.put("tools",JSONArray().put(JSONObject().put("name","rag_search").put("status","失败")))
                    }
                    reply(result)
                }
                path.endsWith("/report") -> {
                    reports.add(path)
                    val source = JSONObject().put("asset_id",pdf).put("name","QA15-reflection.pdf").put("page",6)
                    val material = JSONObject().put("source",source).put("label","讲义第 6 页").put("marker","【本课依据1】")
                    val text = "## 核对结果 QA19\n\n"+"核实负载条件。\n\n".repeat(28)+
                        "先确认参考方向。【本课依据1】\n\n"+"补充说明。\n\n".repeat(18)
                    reply(JSONObject().put("title","结果").put("markdown",text).put("references",JSONArray())
                        .put("private_materials",JSONArray().put(material)))
                }
                path=="/api/agent/study-now" -> reply(JSONObject().put("muted",JSONArray()))
                else -> null
            }
        }
        isolated(::api) { client ->
            pdf = runBlocking { (client.apiCall("files") as JSONArray).objects()
                .single { it.optString("name")=="QA15-reflection.pdf" }.getString("id") }
            screen.onNodeWithTag("chat-messages").performScrollToNode(hasText("后台开始研究"))
            ui.click("后台开始研究")
            ui.waitText("后台研究 · 进行中")
            check(turns.single().getString("research_from")==outline)
            original = turns.single().getString("id")
            choose(client,current)
            ui.waitText("稍后继续核对普通问题")
            ui.icon("引用")
            screen.onNodeWithContentDescription("向阿蓝提问").performTextReplacement(ordinaryDraft)
            navigate("跟进")
            fun preserved() {
                screen.runOnIdle {
                    check(client.conversationId==current && client.quote?.id==quote && client.chatDraft==ordinaryDraft)
                    check(switches.get()==1 && turns.size==1)
                }
            }
            ui.waitText("正在研究")
            ui.click("材料与进度")
            ui.click("进度暂不可用 · 重新读取")
            ui.waitText("已选材料 · 讲义甲、讲义乙")
            ui.waitText("核对材料")
            ui.waitText("first.invalid · 成功")
            check(inspected.take(2)==listOf(original,original))
            ui.click("取消研究")
            ui.waitText("已取消")
            screen.onAllNodesWithText("打开研究报告").assertCountEquals(0)
            ui.click("重试研究")
            ui.waitText("研究失败")
            screen.onAllNodesWithText("打开研究报告").assertCountEquals(0)
            ui.click("材料与进度")
            ui.waitText("读取课件失败，请稍后重试。")
            ui.waitText("rag_search · 失败")
            check(inspected.last()==failed)
            ui.click("重试研究")
            ui.waitText("本次恢复请求受阻，请重试。")
            ui.click("重试研究")
            ui.waitText("报告已生成")
            screen.onAllNodesWithText("重试研究").assertCountEquals(0)
            check(ops.toList()==listOf("cancel:"+key(original),"retry:"+key(original),"retry:"+key(failed),"retry:"+key(failed)))
            preserved()
            report("N44 progress recovery, cancellation and retries verified against changing task IDs")
            ui.click("打开研究报告")
            verifyReportSource()
            check(reports.toList()==List(2){"/api/agent/conversations/$conversation/messages/$reportId/report"})
            preserved()
            ui.click("对话")
            screen.onNodeWithContentDescription("向阿蓝提问").assertTextContains(ordinaryDraft)
            screen.onNodeWithContentDescription("移除引用").assertExists()
            preserved()
            report("N44 report to PDF page 6 to original paragraph, both returns, other chat quote and draft retained")
        }
    }
}
