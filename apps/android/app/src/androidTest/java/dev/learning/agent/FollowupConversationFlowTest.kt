package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import java.util.UUID
import java.util.concurrent.CopyOnWriteArrayList

class FollowupConversationFlowTest {
    @get:Rule val screen=createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
    private fun uuid()=UUID.randomUUID().toString()
    private val main=uuid()
    private val answer=uuid()
    private val task=uuid()
    private val result=uuid()
    private val requests=CopyOnWriteArrayList<String>()
    private val data=JSONObject()
    private var text="主对话中的入射波结论"
    private fun reply(chain:Interceptor.Chain):Response {
        val req=chain.request()
        val path=req.url.encodedPath
        requests.add(req.method+" "+path)
        val json=when(path){
            "/api/agent/current","/api/agent/conversations/$main" ->
                JSONObject().put("id",main).put("messages",JSONArray().put(JSONObject().put("id",answer)
                    .put("ordinal",1).put("role","assistant").put("text",text).put("data",data)))
            "/api/agent/conversations/$main/messages/$answer/collect" ->
                JSONObject().put("id",task).put("source",JSONObject())
            "/api/workspace/notes/$task" -> JSONObject().put("id",task).put("title","选项笔记")
                .put("content",data.optString("action_text")).put("revision",1).put("source",JSONObject())
            "/api/agent/schedules" -> JSONArray().put(JSONObject().put("id",task)
                .put("title","核对驻波比").put("text","计算驻波比").put("enabled",true)
                .put("conversation_id",result).put("state",JSONObject().put("last_status","success")))
            "/api/agent/conversations/$result" -> JSONObject().put("id",result).put("messages",JSONArray()
                .put(JSONObject().put("role","assistant").put("text","这次的驻波比为三")))
            "/api/workspace/continuations","/api/advice/recommendations" -> JSONArray()
            "/api/agent/study-now" -> JSONObject().put("muted",JSONArray())
            else -> return chain.proceed(req)
        }
        return Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(200).message("fixture")
            .body(json.toString().toResponseBody("application/json".toMediaType())).build()
    }
    private fun loggedIn():Client{
        val args=InstrumentationRegistry.getArguments()
        require(screen.activity.packageName.endsWith(".alanqa13"))
        require(args.getString("origin")?.startsWith("http://127.0.0.1:")==true)
        ui.login(args)
        ui.chat()
        val client=screen.runOnIdle{ViewModelProvider(screen.activity)[Client::class.java]}
        screen.waitUntil(20000){client.chatLoaded&&!client.chatBusy&&!client.restoring}
        return client
    }
    private fun inConversation(client:Client,checkScreen:()->Unit){
        val field=Client::class.java.getDeclaredField("http\$delegate").apply{isAccessible=true}
        val old=field.get(client) as Lazy<*>
        val http=(old.value as OkHttpClient).newBuilder().addInterceptor{reply(it)}.build()
        try{
            field.set(client,lazyOf(http))
            screen.runOnUiThread{runBlocking{client.chooseConversation(main)}}
            requests.clear()
            checkScreen()
        }finally{field.set(client,old)}
    }
    private fun click(label:String){
        val nodes=screen.onAllNodes(hasText(label) and hasClickAction())
        screen.waitUntil(15000){nodes.fetchSemanticsNodes().isNotEmpty()}
        nodes.onFirst().performClick()
    }
    @Test fun actionsBelowQuizWithoutProse() {
        val client=loggedIn()
        text=""
        val full="哪一个等式正确？\nA. x=1\nB. x=2"
        val choices=JSONArray().put(JSONObject().put("label","A").put("body","x=1"))
            .put(JSONObject().put("label","B").put("body","x=2"))
        val quiz=JSONObject().put("question_id",uuid()).put("prompt","哪一个等式正确？").put("options",choices)
        data.put("products",JSONArray().put(JSONObject().put("mastery_question",quiz)))
            .put("action_text",full).put("next_action",JSONObject().put("label","下一道变式").put("activity_id",uuid()))
        inConversation(client){
            ui.waitText("下一道变式")
            screen.onAllNodesWithText("下一道变式").assertCountEquals(1)
            for(label in listOf("复制","引用","存入笔记"))
                screen.onAllNodesWithContentDescription(label).assertCountEquals(1)
            ui.icon("复制")
            screen.runOnIdle {
                val c=screen.activity.getSystemService(android.content.ClipboardManager::class.java)
                check(c.primaryClip?.getItemAt(0)?.text.toString()==full)
            }
            ui.icon("引用")
            screen.runOnIdle { check(client.quote?.id==answer && client.quote?.text==full) }
            ui.icon("移除引用")
            ui.icon("存入笔记")
            screen.waitUntil(12000){ requests.contains("POST /api/agent/conversations/$main/messages/$answer/collect") }
        }
    }
    @Test fun taskResultKeepsConversationDraftAndQuote(){
        val client=loggedIn()
        inConversation(client){
            val draft="保留这段未发出的推导"
            screen.waitUntil(15000) { screen.onAllNodesWithContentDescription("引用").fetchSemanticsNodes().size==1 }
            val quoteTop=screen.onNodeWithContentDescription("引用").fetchSemanticsNode().boundsInRoot.top
            val bodyEnd=screen.onAllNodesWithText(text,substring=true).onFirst().fetchSemanticsNode().boundsInRoot.bottom
            check(quoteTop>=bodyEnd) { "操作栏必须在消息正文下方，实际 $quoteTop < $bodyEnd" }
            ui.icon("引用")
            val input=screen.onNodeWithContentDescription("向阿蓝提问")
            input.performClick()
            input.performTextReplacement(draft)
            // The bottom navigation is deliberately hidden while composing.
            fun keyboardOpen()=screen.activity.window.decorView.rootWindowInsets?.isVisible(android.view.WindowInsets.Type.ime())==true
            screen.waitUntil(8000){keyboardOpen()}
            InstrumentationRegistry.getInstrumentation().sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK)
            screen.waitUntil(6000){
                !keyboardOpen() && screen.onAllNodes(hasText("跟进") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()
            }
            fun original(){
                screen.runOnIdle{
                    check(client.conversationId==main && client.chatDraft==draft)
                    check(client.quote?.id==answer && client.quote?.text==text)
                }
                check("POST /api/agent/current" !in requests)
            }
            original()
            click("跟进")
            click("核对驻波比")
            click("查看对话与结果")
            screen.waitUntil(15000){screen.onAllNodes(hasText("这次的驻波比为三",substring=true)).fetchSemanticsNodes().isNotEmpty()}
            screen.onNodeWithText("委托结果").assertIsDisplayed()
            check(requests.count{it=="GET /api/agent/conversations/$result"}==1)
            original()
            click("返回跟进")
            ui.click("对话")
            screen.onNodeWithContentDescription("向阿蓝提问").assertTextContains(draft)
            screen.onNodeWithContentDescription("移除引用").assertExists()
            original()
        }
    }

    @Test fun reminderReceiptOpensMatchingGoal(){
        val client=loggedIn()
        val due=System.currentTimeMillis()/1000+7*86400L
        val title="复习传输线 "+uuid().take(6)
        val goal=runBlocking{client.apiCall("advice/goals","POST",JSONObject().put("title",title)
            .put("remind_at",due)) as JSONObject}
        val id=goal.getString("id")
        try{
            runBlocking{client.apiCall("advice/goals/$id","PATCH",JSONObject().put("paused",true))}
            val paused=runBlocking{client.apiCall("advice/goals",query="for_android" to "true") as JSONArray}
                .objects().single{it.optString("id")==id}
            check(paused.getString("title")==title && paused.getLong("remind_at")==due && paused.getBoolean("paused"))
            data.put("reminders",JSONArray().put(paused.put("goal_id",id)))
            inConversation(client){
                screen.waitUntil(15000){screen.onAllNodesWithTag("reminder-$id").fetchSemanticsNodes().isNotEmpty()}
                screen.onNodeWithText(title).assertExists()
                click("查看事项")
                screen.waitUntil(15000){screen.onAllNodesWithText("继续提醒").fetchSemanticsNodes().isNotEmpty()}
                screen.onNodeWithTag("reminder-$id").assertExists()
                click("修改事项")
                screen.onNode(hasSetTextAction() and hasText(title)).assertExists()
            }
        }finally{
            runBlocking{client.apiCall("advice/goals/$id","DELETE")}
        }
    }
}
