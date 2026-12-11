package dev.learning.agent

import android.graphics.Bitmap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.AnnotatedString
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import androidx.lifecycle.ViewModelProvider
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.json.JSONArray
import org.json.JSONTokener
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Rule
import org.junit.Test

/** Real isolated backend, with a real native learning attempt prepared on Web. */
class AgentConversationAcceptanceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    /** Uses a previously graded course exercise in the isolated QA account. */
    @Test fun followCourseRecommendation() {
        val args = InstrumentationRegistry.getArguments()
        val action = requireNotNull(args.getString("reviewAction"))
        val id = requireNotNull(args.getString("reviewId"))
        val ui = CurrentUi(screen)
        ui.login(args); ui.chat()
        val client = ViewModelProvider(screen.activity)[Client::class.java]
        val previous = client.conversationId
        val draft = "这条草稿属于主对话"
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextReplacement(draft)
        hideKeyboard()
        ui.click("跟进")
        val review = hasTestTag("review-$id")
        if (action != "history" && !action.startsWith("scheduled-")) {
            screen.waitUntil(30_000) { screen.onAllNodes(review).fetchSemanticsNodes().isNotEmpty() }
            capture("alan-review-offer.png")
        }
        when (action) {
            "history" -> {
                ui.click("练过的题")
                screen.onNodeWithTag("review-history-$id").performClick()
                ui.waitText(requireNotNull(args.getString("expectedGrade")))
                ui.waitText("我的作答")
                capture("alan-review-history.png")
                ui.back()
            }
            "ignore", "schedule" -> {
                screen.onNodeWithTag("review-options-$id").performClick()
                if (action == "schedule") {
                    ui.click("提醒我再练")
                    capture("alan-review-reservation.png")
                    ui.click("保存提醒")
                } else ui.click("忽略这条推荐")
                screen.waitUntil(30_000) { screen.onAllNodes(review).fetchSemanticsNodes().isEmpty() }
            }
            "open", "answer", "scheduled-open", "scheduled-answer" -> {
                if (action == "open" && screen.onAllNodesWithTag("review-options-$id").fetchSemanticsNodes().isNotEmpty()) {
                    screen.onNodeWithTag("review-options-$id").performClick()
                    ui.click("提醒我再练")
                    ui.waitText("保存提醒")
                    capture("alan-review-reservation.png")
                    ui.click("关闭")
                }
                if (action.startsWith("scheduled-")) {
                    val scheduled = hasTestTag("scheduled-review-$id")
                    screen.onAllNodes(hasScrollAction()).onFirst().performScrollToNode(scheduled)
                    screen.onNode(scheduled).performClick()
                    ui.click("开始练习")
                } else screen.onNode(review).performClick()
                val input = hasSetTextAction() and hasText("写下答案或思路…")
                screen.waitUntil(180_000) { screen.onAllNodes(input).fetchSemanticsNodes().isNotEmpty() }
                capture("alan-review-question.png")
                if (action.endsWith("answer")) {
                    val answer = requireNotNull(args.getString("reviewAnswer"))
                    screen.onNode(input).performTextReplacement(answer)
                    hideKeyboard()
                    screen.onNode(hasText("提交答案") and hasClickAction() and isEnabled()).performScrollTo().performClick()
                    ui.waitText(requireNotNull(args.getString("expectedGrade")))
                    capture("alan-review-grade.png")
                }
                ui.back()
            }
            else -> error("Unknown recommendation action")
        }
        ui.click("对话")
        check(client.conversationId == previous) { "Opening the exercise switched the main conversation" }
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString(draft)))
    }
    @Test fun readSelectedAgentResult() {
        val args=InstrumentationRegistry.getArguments()
        val ui=CurrentUi(screen);ui.login(args);ui.chat()
        for(name in listOf("expectedText","expectedSecond")){
            val expected=requireNotNull(args.getString(name))
            screen.waitUntil(60_000){screen.onAllNodes(hasText(expected,substring=true) or hasContentDescription(expected,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        }
        screen.onAllNodesWithContentDescription("停止生成").assertCountEquals(0)
        screen.waitUntil(30_000){screen.onAllNodes(hasStateDescription("公式正在排版")).fetchSemanticsNodes().isEmpty()}
        capture("alan-subagents-android.png")
        args.getString("expectedArtifact")?.let { name ->
            screen.onAllNodes(hasText(name) and hasClickAction()).onLast().assertExists()
            capture("alan-child-artifact-android.png")
            if(args.getString("openArtifact")=="true"){
                screen.onAllNodes(hasText(name) and hasClickAction()).onLast().performClick()
                val body=requireNotNull(args.getString("artifactBody"))
                screen.waitUntil(30_000){screen.onAllNodes(hasText(body,substring=true) or hasContentDescription(body,substring=true)).fetchSemanticsNodes().isNotEmpty()}
                capture("alan-child-artifact-open-android.png")
            }
        }
        if(args.getString("inspectTable")=="true"){
            captureMathLayout()
            // A long answer is one LazyColumn item. Scroll the actual viewport,
            // rather than performScrollTo(), which only aligns the whole item.
            screen.onAllNodes(hasScrollAction()).onFirst().performTouchInput {
                swipe(start = center, end = center.copy(y = center.y + height * .34f), durationMillis = 650)
            }
            screen.waitUntil(30_000){screen.onAllNodes(hasStateDescription("公式正在排版")).fetchSemanticsNodes().isEmpty()}
            capture("alan-subagents-android-table.png")
        }
    }
    @Test fun answerPendingNativeQuestion() {
        val args=InstrumentationRegistry.getArguments()
        val ui=CurrentUi(screen);ui.login(args);ui.chat()
        val values=JSONArray(requireNotNull(args.getString("answerValues")))
        if(args.getString("readbackOnly")!="true"){
        try{screen.waitUntil(60_000){screen.onAllNodes(hasSetTextAction() and hasText("也可以直接写…")).fetchSemanticsNodes().size==values.length()}}
        catch(error:Exception){
            capture("alan-clarification-android-live-failure.png")
            File(screen.activity.cacheDir,"alan-clarification-tree.txt").writeText(screen.onRoot(useUnmergedTree=true).printToString())
            throw error
        }
        capture("alan-clarification-android-before.png")
        for(index in 0 until values.length()){
            screen.onAllNodes(hasSetTextAction() and hasText("也可以直接写…")).onFirst().performScrollTo().performTextReplacement(values.getString(index))
        }
        screen.onNode(hasText("继续") and hasClickAction()).performScrollTo().performClick()
        }
        val expected=requireNotNull(args.getString("expectedText"))
        screen.waitUntil(120_000){screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription(expected,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.waitUntil(30_000){screen.onAllNodesWithContentDescription("停止生成").fetchSemanticsNodes().isEmpty()}
        capture("alan-clarification-android-after.png")
        screen.onAllNodes(hasSetTextAction() and hasText("也可以直接写…")).assertCountEquals(0)
    }
    @Test fun continueWebMasteryFromAndroid() {
        val ui = CurrentUi(screen); ui.login(InstrumentationRegistry.getArguments()); ui.chat()
        screen.waitUntil(60_000) { screen.onAllNodesWithContentDescription("对话记录").fetchSemanticsNodes().isNotEmpty() }
        val input = screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
        input.performTextReplacement("[阿蓝验收 J02 跨端续问] 接着刚才RC单位换算：我现在知道100 nF等于0.1 µF。请确认这一步，并算R=4.7 kΩ、C=100 nF时的时间常数。简洁回答，不创建新题、文件或任务。")
        ui.icon("发送")
        input.assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString("")))
        screen.waitUntil(90_000) { screen.onAllNodes(hasText("470", substring = true) or hasContentDescription("470", substring = true)).fetchSemanticsNodes().isNotEmpty() }
        completeAndCapture("alan-agent-android-J02.png")
    }
    @Test fun readConversationAfterProcessRestart() {
        val ui = CurrentUi(screen); ui.login(InstrumentationRegistry.getArguments()); ui.chat()
        screen.waitUntil(60_000) { screen.onAllNodes(hasText("470", substring = true) or hasContentDescription("470", substring = true)).fetchSemanticsNodes().isNotEmpty() }
        completeAndCapture("alan-agent-android-restored.png")
    }
    @Test fun readLatestMCPResult(){
        val ui=CurrentUi(screen);ui.login(InstrumentationRegistry.getArguments());ui.chat()
        screen.waitUntil(60_000){screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription("2.0",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodesWithContentDescription("停止生成").assertCountEquals(0)
        capture("alan-agent-android-mcp.png")
    }
    @Test fun readSelectedRecallResult(){
        val args=InstrumentationRegistry.getArguments()
        val ui=CurrentUi(screen);ui.login(args);ui.chat()
        val expected=requireNotNull(args.getString("expectedText"))
        val original=requireNotNull(args.getString("expectedOriginalAnswer"))
        screen.waitUntil(60_000){screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription(expected,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.waitUntil(30_000){screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription(original,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodesWithContentDescription("停止生成").assertCountEquals(0)
        captureMathLayout()
        capture("alan-agent-android-recall.png")
    }
    @Test fun openSavedNativeVisualization() {
        val ui = CurrentUi(screen);ui.login(InstrumentationRegistry.getArguments());ui.chat()
        screen.waitUntil(60_000) { screen.onAllNodes(hasText("打开交互图", substring = true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(hasText("打开交互图", substring = true) and hasClickAction()).onFirst().performClick()
        screen.waitUntil(30_000) { screen.onAllNodes(hasStateDescription("可视化已载入")).fetchSemanticsNodes().isNotEmpty() }
        screen.waitForIdle()
        val inst = InstrumentationRegistry.getInstrumentation()
        var bitmap: Bitmap? = null
        screen.waitUntil(30_000) {
            bitmap?.recycle();bitmap=inst.uiAutomation.takeScreenshot()
            val image=bitmap ?: return@waitUntil false
            val colors=mutableSetOf<Int>()
            for(y in image.height/5 until image.height*4/5 step 20)for(x in 20 until image.width-20 step 20)colors.add(image.getPixel(x,y))
            colors.size>80
        }
        File(inst.targetContext.cacheDir,"alan-agent-android-visual.png").outputStream().use { check(checkNotNull(bitmap).compress(Bitmap.CompressFormat.PNG,100,it)) };bitmap?.recycle()
    }
    @Test fun continueSelectedWebKnowledge() {
        val args=InstrumentationRegistry.getArguments()
        val ui=CurrentUi(screen);ui.login(args);ui.chat()
        val title=requireNotNull(args.getString("knowledgeTitle"))
        ui.icon("添加");ui.click("选择学习资料")
        screen.waitUntil(30_000){screen.onAllNodesWithContentDescription("学习资料："+title).fetchSemanticsNodes().isNotEmpty()}
        screen.onNodeWithContentDescription("学习资料："+title).assertIsOn()
        capture("alan-agent-android-knowledge-selector.png")
        ui.click("关闭")
        val input=screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
        input.performTextReplacement("接着所选讲义，输入改为1 V时实际输出多少？请一并说出验收标签，简短回答，不修改资料或建立任务。")
        ui.icon("发送")
        input.assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText,AnnotatedString("")))
        screen.waitUntil(120_000){screen.onAllNodesWithContentDescription("停止生成").fetchSemanticsNodes().isEmpty() && screen.onAllNodes(hasText("青栎",substring=true) or hasContentDescription("青栎",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        capture("alan-agent-android-knowledge.png")
    }
    @Test fun openSavedNativeResearchReport(){
        val ui=CurrentUi(screen);ui.login(InstrumentationRegistry.getArguments());ui.chat()
        screen.waitUntil(60_000){screen.onAllNodes(hasText("打开研究报告") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onNode(hasText("打开研究报告") and hasClickAction()).performClick()
        try{screen.waitUntil(60_000){screen.onAllNodes(hasStateDescription("报告已排版")).fetchSemanticsNodes().isNotEmpty()}}
        catch(e:Exception){capture("alan-agent-android-research-failure.png");screen.onRoot(useUnmergedTree=true).printToLog("ALAN_REPORT_TEST");throw e}
        capture("alan-agent-android-research.png")
    }
    @Test fun pauseTaskCreatedOnWeb(){
        val args=InstrumentationRegistry.getArguments();val ui=CurrentUi(screen)
        ui.login(args);ui.chat()
        screen.onNode(hasText("跟进") and hasClickAction()).performClick()
        val title=requireNotNull(args.getString("taskTitle"))
        screen.waitUntil(30_000){screen.onAllNodes(hasText(title) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onNode(hasText(title) and hasClickAction()).performScrollTo().performClick()
        screen.onNode(hasText("暂停后续执行") and hasClickAction()).performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText("暂停后续执行")).fetchSemanticsNodes().isEmpty()}
        screen.waitUntil(30_000){screen.onAllNodes(hasText(title) and hasText("已暂停",substring=true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onNode(hasText(title) and hasText("已暂停",substring=true) and hasClickAction()).performScrollTo()
        // Semantics update before the bottom-sheet window has finished its
        // exit animation. Wait for that actual window before taking pixels.
        screen.mainClock.advanceTimeBy(600)
        if(android.os.Build.VERSION.SDK_INT>=29)screen.waitUntil(10_000){
            android.view.inspector.WindowInspector.getGlobalWindowViews().count { it.isShown } == 1
        }
        InstrumentationRegistry.getInstrumentation().waitForIdleSync()
        InstrumentationRegistry.getInstrumentation().uiAutomation.waitForIdle(500,5_000)
        capture("alan-agent-android-task-paused.png")
    }
    @Test fun readSavedNoteAndPreserveConflictingDraft(){
        val args=InstrumentationRegistry.getArguments();val ui=CurrentUi(screen)
        ui.login(args);ui.chat()
        val title=requireNotNull(args.getString("noteTitle"));val noteId=requireNotNull(args.getString("noteId"))
        screen.onNode(hasText("学习") and hasClickAction()).performClick()
        ui.icon("搜索课程与资料")
        screen.onNode(hasSetTextAction() and hasText("搜索课程、笔记或资料…")).performTextReplacement(title)
        screen.waitUntil(30_000){screen.onAllNodes(hasText(title) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasText(title) and hasClickAction()).onLast().performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText("输出：2.25 V。",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        capture("alan-agent-android-note-readback.png")
        screen.onNode(hasText("编辑") and hasClickAction()).performClick()
        val body=screen.onNode(hasText("正文") and hasSetTextAction())
        val client=ViewModelProvider(screen.activity)[Client::class.java]
        val before=runBlocking{client.workspace("notes/$noteId") as JSONObject}
        val local=before.getString("content")+"\n手机尚未保存的草稿。\n"
        body.performTextReplacement(local)
        // A second client updates the server while this editor keeps its base.
        val remote=before.getString("content")+"\n另一端已保存的更正。\n"
        runBlocking{client.workspace("notes/$noteId","PUT",JSONObject().put("revision",before.getInt("revision")).put("title",title).put("content",remote))}
        screen.onNode(hasText("保存") and hasClickAction()).performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText("另一端已修改，草稿已保留，请先读取最新版本",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        body.assertTextContains(local)
        capture("alan-agent-android-note-conflict.png")
        screen.onNode(hasText("对照最新版本") and hasClickAction()).performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText("另一端已保存的更正。",substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.onNode(hasText("返回草稿") and hasClickAction()).performClick()
        screen.onNode(hasText("另存为新笔记") and hasClickAction()).performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText(title+" · 草稿副本")).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasText("Only the original",substring=true)).assertCountEquals(0)
        screen.onAllNodes(hasText("重试") and hasClickAction()).assertCountEquals(0)
        val after=runBlocking{client.workspace("notes/$noteId") as JSONObject}
        check(after.getString("content")==remote){"A stale mobile draft overwrote the other client's change"}
        capture("alan-agent-android-note-copy.png")
    }
    @Test fun readSavedLearningResult(){
        val args=InstrumentationRegistry.getArguments();val ui=CurrentUi(screen)
        ui.login(args);ui.chat()
        val title=requireNotNull(args.getString("noteTitle"));val noteId=requireNotNull(args.getString("noteId"))
        val expected=requireNotNull(args.getString("expectedText"));val shot=requireNotNull(args.getString("screenshotName"))
        check(shot.matches(Regex("alan-agent-android-[a-z-]+\\.png")))
        screen.onNode(hasText("学习") and hasClickAction()).performClick()
        ui.icon("搜索课程与资料")
        screen.onNode(hasSetTextAction() and hasText("搜索课程、笔记或资料…")).performTextReplacement(title)
        screen.waitUntil(30_000){screen.onAllNodes(hasText(title) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasText(title) and hasClickAction()).onLast().performClick()
        screen.waitUntil(30_000){screen.onAllNodes(hasText(expected,substring=true) or hasContentDescription(expected,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        screen.waitUntil(30_000){screen.onAllNodes(hasText("编辑") and hasClickAction() and isEnabled()).fetchSemanticsNodes().isNotEmpty()}
        screen.onAllNodes(hasText("重试") and hasClickAction()).assertCountEquals(0)
        val client=ViewModelProvider(screen.activity)[Client::class.java]
        val note=runBlocking{client.workspace("notes/$noteId") as JSONObject}
        check(note.getString("title")==title && note.getString("content").contains(expected))
        capture(shot)
    }
    @Test fun switchScreensWhileFormulasRender(){
        val ui=CurrentUi(screen);ui.login(InstrumentationRegistry.getArguments());ui.chat()
        repeat(5){
            screen.onNode(hasText("学习") and hasClickAction()).performClick()
            screen.waitUntil(30_000){screen.onAllNodesWithContentDescription("搜索课程与资料").fetchSemanticsNodes().isNotEmpty()}
            screen.onNode(hasText("对话") and hasClickAction()).performClick()
            screen.waitUntil(30_000){screen.onAllNodesWithContentDescription("向阿蓝提问").fetchSemanticsNodes().isNotEmpty()}
        }
        screen.waitUntil(30_000){screen.onAllNodes(hasStateDescription("公式已排版")).fetchSemanticsNodes().isNotEmpty()}
        capture("alan-agent-android-formula-navigation.png")
    }
    @Test fun showsCheckedTeachingAnswer() {
        val arguments = InstrumentationRegistry.getArguments()
        val receipt = requireNotNull(arguments.getString("fixture"))
        check(receipt.matches(Regex("[0-9a-f]{8}")))
        val ui = CurrentUi(screen)
        ui.login(arguments)
        ui.chat()
        val client = ViewModelProvider(screen.activity)[Client::class.java]
        runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { client.chooseConversation() } }
        val question = "均温物体热阻为 2 K/W，热容为 15 J/K，求时间常数，用一行单独排版的公式写出单位相消。拿本人做过的一题来说明；没有相似的记录就直接算这道题。"
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextReplacement(question)
        ui.icon("发送")
        screen.waitUntil(120_000) {
            screen.onAllNodesWithText("正在核对推导…").fetchSemanticsNodes().isNotEmpty() &&
                screen.onAllNodesWithText(question).fetchSemanticsNodes().isNotEmpty()
        }
        capture("alan-transfer-$receipt-checking.png")
        screen.waitUntil(100_000) {
            !client.chatBusy && client.messages.any { it.text.contains("30") && it.text != question }
        }
        check(client.messages.last { it.text != question }.text.contains("30"))
        screen.waitUntil(30_000) {
            screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription("30", substring = true)).fetchSemanticsNodes().isNotEmpty() &&
                screen.onAllNodes(hasStateDescription("公式正在排版")).fetchSemanticsNodes().isEmpty()
        }
        capture("alan-transfer-$receipt-answer.png")
    }

    @Test fun wrapsLongCheckedFormulaOnReadback() {
        val args = InstrumentationRegistry.getArguments()
        val receipt = requireNotNull(args.getString("fixture"))
        val conversation = requireNotNull(args.getString("conversation"))
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val client = ViewModelProvider(screen.activity)[Client::class.java]
        runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { client.chooseConversation(conversation) } }
        screen.waitUntil(30_000) {
            screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription("30", substring = true)).fetchSemanticsNodes().isNotEmpty() &&
                screen.onAllNodes(hasStateDescription("公式正在排版")).fetchSemanticsNodes().isEmpty()
        }
        val display = captureMathLayout().objects().single { it.getBoolean("display") }
        check(display.getInt("contentWidth") <= display.getInt("clientWidth")) { "Display formula extends beyond the viewport" }
        capture("alan-transfer-$receipt-answer.png")
    }

    private fun hideKeyboard() = screen.activityRule.scenario.onActivity { activity ->
        androidx.core.view.WindowCompat.getInsetsController(activity.window, activity.window.decorView)
            .hide(androidx.core.view.WindowInsetsCompat.Type.ime())
    }

    private fun capture(name:String){
        if (name.startsWith("alan-review-"))
            screen.waitUntil(30_000) { screen.onAllNodes(hasStateDescription("公式正在排版")).fetchSemanticsNodes().isEmpty() }
        screen.waitForIdle()
        val inst=InstrumentationRegistry.getInstrumentation()
        val bitmap=checkNotNull(inst.uiAutomation.takeScreenshot())
        File(inst.targetContext.cacheDir,name).outputStream().use{check(bitmap.compress(Bitmap.CompressFormat.PNG,100,it))};bitmap.recycle()
    }
    private fun captureMathLayout():JSONArray{
        val inst=InstrumentationRegistry.getInstrumentation();val views=mutableListOf<WebView>()
        val tree=StringBuilder()
        fun visit(view:View){tree.append(view.javaClass.name).append(" ").append(view.width).append("x").append(view.height).append("\n");if(view is WebView)views.add(view);if(view is ViewGroup)for(i in 0 until view.childCount)visit(view.getChildAt(i))}
        inst.runOnMainSync{visit(screen.activity.window.decorView)}
        File(inst.targetContext.cacheDir,"alan-math-native-tree.txt").writeText(tree.toString())
        val results=JSONArray();val latch=CountDownLatch(views.size)
        inst.runOnMainSync{for(view in views)view.evaluateJavascript("JSON.stringify({text:document.getElementById('formula').textContent.slice(0,100),width:innerWidth,height:innerHeight,contentHeight:document.getElementById('formula').scrollHeight,contentWidth:document.getElementById('formula').scrollWidth,clientWidth:document.getElementById('formula').clientWidth,display:!!document.querySelector('.katex-display'),rootFont:getComputedStyle(document.getElementById('formula')).fontSize,mathFont:document.querySelector('.katex')&&getComputedStyle(document.querySelector('.katex')).fontSize,mathHeight:document.querySelector('.katex')&&document.querySelector('.katex').getBoundingClientRect().height,dpr:devicePixelRatio})"){value->
            val item=JSONObject(JSONTokener(value).nextValue() as String)
            item.put("nativeWidth",view.width);item.put("nativeHeight",view.height);item.put("density",view.resources.displayMetrics.density)
            item.put("scrollX",view.scrollX);item.put("scrollY",view.scrollY);item.put("webContentHeight",view.contentHeight);item.put("webScale",view.scale.toDouble());item.put("url",view.url)
            results.put(item);latch.countDown()
        }}
        check(latch.await(10,TimeUnit.SECONDS)){"Formula layout inspection timed out"}
        File(inst.targetContext.cacheDir,"alan-math-layout.json").writeText(results.toString(2))
        check(results.length()>0){"No actual formula views inspected"}
        for(i in 0 until results.length()){
            val item=results.getJSONObject(i)
            check(item.getDouble("height")+1>=item.getDouble("contentHeight")+16){"Formula paragraph exceeds its native viewport"}
        }
        return results
    }
    private fun completeAndCapture(name: String) {
        screen.waitUntil(90_000) {
            screen.onAllNodesWithContentDescription("停止生成").fetchSemanticsNodes().isEmpty() &&
                screen.onAllNodesWithContentDescription("添加").fetchSemanticsNodes().isNotEmpty()
        }
        screen.waitUntil(30_000) {
            screen.onAllNodes(hasStateDescription("公式已排版") and hasContentDescription("470", substring = true)).fetchSemanticsNodes().isNotEmpty()
        }
        screen.waitForIdle()
        val inst = InstrumentationRegistry.getInstrumentation()
        val bitmap = checkNotNull(inst.uiAutomation.takeScreenshot())
        File(inst.targetContext.cacheDir, name).outputStream().use { check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)) }
        bitmap.recycle()
    }
}
