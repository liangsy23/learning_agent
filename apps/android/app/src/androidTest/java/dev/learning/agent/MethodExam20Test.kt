package dev.learning.agent

import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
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
import java.util.concurrent.TimeUnit

/** Real elapsed time on the foreground activity. Only the exam HTTP requests are
 * intercepted. No model, new exam record, clock adjustment or device setting. */
class MethodExam20Test {
    companion object {
        private const val ROOT = "/api/workspace/exams"
        private const val TOPIC = "电路基础，1 道多选，1 道简答，1 道单选，1 分钟"
        private const val RUBRIC = "评分点仅在交卷后公布"
        private const val HINT = "先分清电压、电流和电阻的单位"
        @JvmStatic @BeforeClass fun requireIsolatedProfile() {
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            val args = InstrumentationRegistry.getArguments()
            require(context.packageName == "dev.learning.agent.alanqa13")
            val origin = "http://127.0.0.1:17613"
            require(args.getString("origin")?.trimEnd('/') == origin)
            val account = requireNotNull(args.getString("account"))
            require(account.startsWith("qa-") && account.length > 3)
            Classes(context).rememberedSession()?.let { require(it.origin == origin && it.account == account) }
        }
    }

    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private val events = CopyOnWriteArrayList<String>()
    private val releaseHint = CountDownLatch(1)
    private val ids = List(3) { UUID.randomUUID().toString() }
    private val expected = listOf("A、C", "", "B")
    private val questions = listOf("哪些是无源元件？", "简述欧姆定律。", "电阻的单位是什么？")
    private val choices = listOf(listOf("电阻","独立电压源","电容"), emptyList(), listOf("伏特","欧姆"))
    private val paper = JSONObject().put("topic", TOPIC).put("minutes", 1)
        .put("questions", JSONArray(questions.map { JSONObject().put("prompt",it).put("points",2) }))
        .put("question_data",JSONArray(ids.mapIndexed { i,id ->
            JSONObject().put("id",id).put("multiple",i==0).put("options",JSONArray(choices[i]))
                .put("ink_revision",0).put("strokes",JSONArray()).put("help",JSONObject())
        }))
        .put("answers",JSONArray(listOf("","",""))).put("revision",0).put("state","active")
    @Volatile private var start = 0L
    @Volatile private var saved = emptyList<String>()
    private var epoch = 0L
    private fun elapsed() = SystemClock.elapsedRealtime() - start

    private fun fixture(chain:Interceptor.Chain):Response {
        val request = chain.request()
        val path = request.url.encodedPath
        if (path!=ROOT && !path.startsWith("$ROOT/")) return chain.proceed(request)
        fun payload():JSONObject {
            val buffer = Buffer()
            requireNotNull(request.body).writeTo(buffer)
            return JSONObject(buffer.readUtf8())
        }
        fun respond(body:Any,code:Int=200) = Response.Builder().request(request)
            .protocol(Protocol.HTTP_1_1).code(code).message("QA20")
            .body(body.toString().toResponseBody("application/json".toMediaType())).build()
        fun view() = respond(paper.put("server_now",epoch + elapsed()/1000.0))
        val exam = ROOT + "/" + paper.optString("id")
        return when (request.method+" "+path) {
            "GET $ROOT" -> respond(JSONArray())
            "POST $ROOT" -> {
                val data = payload()
                events.add("create")
                check(data.getInt("minutes")==1 && data.getString("topic")==TOPIC)
                start = SystemClock.elapsedRealtime()
                epoch = System.currentTimeMillis()/1000L
                paper.put("id", data.getString("id")).put("started_at",epoch).put("ends_at",epoch+60)
                view()
            }
            "GET $exam" -> view()
            "PUT $exam/draft" -> {
                events.add("draft")
                val body = payload()
                if (elapsed()>=60_000 || body.getInt("revision")!=paper.getInt("revision")) {
                    events.add("rejected")
                    return respond(JSONObject().put("detail","已封卷或版本不符"),409)
                }
                val answers = body.getJSONArray("answers")
                paper.put("answers",answers).put("revision",paper.getInt("revision")+1)
                saved = List(answers.length()) { answers.getString(it) }
                view()
            }
            "POST $exam/questions/" + ids[2] + "/help" -> {
                check(payload().getString("kind")=="hint" && elapsed()<60_000)
                events.add("hint")
                // Server accepted the hint before expiry, but the response is
                // deliberately held until the UI has locked all three answers.
                check(releaseHint.await(30,TimeUnit.SECONDS))
                val question = paper.getJSONArray("question_data").getJSONObject(2)
                question.put("help",JSONObject().put("hint",HINT))
                events.add("released")
                respond(question)
            }
            "POST $exam/submit" -> {
                events.add("submit")
                val grades = JSONArray(ids.mapIndexed { i,id ->
                    JSONObject().put("question_id",id).put("assisted",i==2).put("max_points",2)
                        .put("points",if(i==1)0 else 2).put("feedback",if(i==1)"未作答" else "选项正确")
                        .put("explanation",if(i==0)RUBRIC else "")
                })
                paper.put("state","graded").put("result",JSONObject().put("items",grades)
                    .put("total",4).put("max_points",6).put("next_step","复习欧姆定律"))
                view()
            }
            else -> {
                events.add("unexpected")
                respond(JSONObject().put("detail","未预期的考试请求"),404)
            }
        }
    }

    private fun report(value:String) = InstrumentationRegistry.getInstrumentation().sendStatus(2,
        Bundle().apply { putString("stream","\n$value\n") })

    private fun setup() {
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextReplacement(TOPIC)
        ui.icon("学习方法")
        ui.click("模拟考试")
        ui.waitText("题量计划 · 3 题 · 多选 1 题、简答 1 题、单选 1 题 · 1 分钟")
        val startButton = screen.onNode(hasText("开始考试") and hasClickAction())
        startButton.assertIsEnabled()
        val timer = hasText("剩余 ",substring=true)
        screen.onAllNodes(timer).assertCountEquals(0)
        val entered = SystemClock.elapsedRealtime()
        report("M48 setup ready, waiting 60 real seconds")
        Thread.sleep(60_000)
        check(SystemClock.elapsedRealtime()-entered>=60_000 && events.isEmpty())
        screen.runOnIdle { check(screen.activity.lifecycle.currentState==Lifecycle.State.RESUMED) }
        screen.onAllNodes(timer).assertCountEquals(0)
        screen.onNode(hasText(TOPIC) and hasSetTextAction()).assertExists()
        startButton.assertIsEnabled().performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(12_000) { screen.onAllNodes(timer).fetchSemanticsNodes().isNotEmpty() }
        val digits = screen.onNode(timer).fetchSemanticsNode().config[SemanticsProperties.Text]
            .first().text.substringAfter("剩余 ").split(':')
        val remaining = digits[0].toInt()*60+digits[1].toInt()
        check(events.toList()==listOf("create") && remaining in 55..60)
        screen.onAllNodes(hasText(RUBRIC,substring=true)).assertCountEquals(0)
        screen.onAllNodes(hasText(HINT,substring=true)).assertCountEquals(0)
        report("M48 no creation or timer during setup, $remaining seconds left after start")
    }

    private fun choicesAndTimeout() {
        ui.click("C · 电容")
        ui.click("A · 电阻")
        ui.click("✓ C · 电容")
        screen.onNodeWithText("C · 电容").assertExists()
        ui.click("C · 电容")
        screen.onNodeWithText("✓ A · 电阻").assertExists()
        screen.onNodeWithText("✓ C · 电容").assertExists()
        screen.onNode(hasText("第 1 题答案") and hasSetTextAction()).assertTextContains("A、C")
        screen.onNodeWithText("1 已答").assertExists()
        screen.onNodeWithText("2 未答").assertExists()
        val third = screen.onNodeWithText("B · 欧姆")
        third.assertIsNotDisplayed()
        ui.click("3 未答")
        screen.waitForIdle()
        third.assertIsDisplayed().performClick()
        ui.waitText("3 已答")
        screen.waitUntil(10_000) { saved==expected }
        ui.waitText("答案已同步")
        check("rejected" !in events)
        val drafts = events.count { it=="draft" }
        report("M49 C+A, remove/reselect C, jump to Q3, A+C/blank/B synchronized")
        Thread.sleep((48_000-elapsed()).coerceAtLeast(0))
        val help = screen.onAllNodes(hasText("提示本题") and hasClickAction())
        help.assertCountEquals(3)
        help[2].assertIsEnabled().performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(4_000) { "hint" in events }
        report("M54 Q3 hint accepted after "+elapsed()+"ms, holding reply across timeout")
        screen.waitUntil(20_000) {
            screen.onAllNodes(hasText("已到时，按限时内保存的答案批改")).fetchSemanticsNodes().isNotEmpty()
        }
        screen.runOnIdle { check(screen.activity.lifecycle.currentState==Lifecycle.State.RESUMED) }
        check(elapsed()>=60_000 && events.last()=="hint" && "submit" !in events)
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
        screen.onAllNodes(hasText("交卷")).assertCountEquals(0)
        screen.onNodeWithText("✓ B · 欧姆").assertIsNotEnabled()
        screen.onNodeWithText("处理中…").assertIsNotEnabled()
        releaseHint.countDown()
        ui.waitText("得分 4 / 6")
        ui.waitText(HINT)
        ui.waitText(RUBRIC)
        ui.waitText("受助完成")
        screen.onAllNodes(hasText("独立作答")).assertCountEquals(2)
        screen.onAllNodes(hasSetTextAction()).assertCountEquals(0)
        screen.onAllNodes(hasText("查看批改")).assertCountEquals(0)
        screen.onAllNodes(hasText("返回补答")).assertCountEquals(0)
        screen.onNodeWithText("✓ A · 电阻").assertIsNotEnabled()
        screen.onNodeWithText("✓ C · 电容").assertIsNotEnabled()
        screen.onNodeWithText("✓ B · 欧姆").assertIsNotEnabled()
        check(saved==expected && events.count { it=="draft" }==drafts)
        check(events.filter { it!="draft" }==listOf("create","hint","released","submit"))
        report("M54 foreground sealed before hint reply, one submit, immutable answers and assisted result")
    }

    @Test fun idleSetupChooseMultipleAndExpireDuringHint() {
        ui.login(InstrumentationRegistry.getArguments())
        ui.chat()
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        screen.waitUntil(20_000) { client.chatLoaded && !client.chatBusy && !client.restoring }
        val previous = screen.runOnIdle { client.chatDraft }
        val field = Client::class.java.getDeclaredField("workspaceHttp\$delegate").apply { isAccessible=true }
        val original = field.get(client) as Lazy<*>
        val intercepted = (original.value as OkHttpClient).newBuilder().addInterceptor { fixture(it) }.build()
        val keep = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
        val kept = screen.runOnIdle { (screen.activity.window.attributes.flags and keep)!=0 }
        try {
            screen.runOnUiThread { screen.activity.window.addFlags(keep) }
            field.set(client,lazyOf(intercepted))
            setup()
            choicesAndTimeout()
        } finally {
            releaseHint.countDown()
            field.set(client,original)
            screen.runOnUiThread {
                client.chatDraft = previous
                if (!kept) screen.activity.window.clearFlags(keep)
            }
        }
    }
}
