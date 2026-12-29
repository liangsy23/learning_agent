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

/** Real account and production chat/reader UI. Only the synthetic turn and note use local responses. */
class StudyReceiptFlowTest {
    @get:Rule val screen=createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)
    private val cid=UUID.randomUUID().toString()
    private val id=UUID.randomUUID().toString()
    private val asset=UUID.randomUUID().toString()
    private val deletes=CopyOnWriteArrayList<String>()
    @Volatile private var revision=1
    @Volatile private var removed=false
    private val message=JSONObject().put("id",UUID.randomUUID().toString()).put("ordinal",1)
        .put("role","assistant").put("text","已记在原页。")
        .put("data",JSONObject().put("receipts",JSONArray().put(JSONObject()
            .put("kind","note").put("note_id",id).put("page",18).put("revision",1).put("created",true))))

    private fun respond(chain:Interceptor.Chain):Response {
        val request=chain.request()
        val path=request.url.encodedPath
        val note="/api/workspace/notes/$id"
        var code=200
        val json=when {
            path=="/api/agent/current" || path=="/api/agent/conversations/$cid" ->
                JSONObject().put("id",cid).put("messages",JSONArray().put(message))
            path=="/api/workspace/reading-state" -> JSONObject()
            path==note && request.method=="GET" && !removed -> JSONObject().put("id",id)
                .put("title","本页结论").put("revision",revision)
                .put("content",if(revision==1)"最初的结论" else "后来自己补写")
                .put("source",JSONObject().put("asset_id",asset).put("course","隔离物理课").put("page",18))
            path==note && request.method=="DELETE" -> {
                val expected=request.url.queryParameter("expected_revision").orEmpty()
                deletes.add(expected)
                if(expected!=revision.toString()){
                    code=409
                    JSONObject().put("detail","另一端已修改，未删除笔记。")
                }else{
                    removed=true
                    code=204
                    null
                }
            }
            path=="$note/undelete" && request.method=="POST" && removed -> {
                removed=false
                JSONObject().put("id",id)
            }
            path.startsWith(note) -> {code=404;JSONObject()}
            else -> return chain.proceed(request)
        }
        return Response.Builder().protocol(Protocol.HTTP_1_1).request(request).code(code).message("fixture")
            .body((json?.toString()?:"").toResponseBody("application/json".toMediaType())).build()
    }

    private fun click(text:String){
        val buttons=screen.onAllNodes(hasText(text) and hasClickAction())
        screen.waitUntil(15000){buttons.fetchSemanticsNodes().isNotEmpty()}
        buttons.onFirst().performClick()
    }
    private fun loaded(){
        screen.waitUntil(15000){screen.onAllNodesWithContentDescription("笔记选项").fetchSemanticsNodes().isNotEmpty()}
        screen.onNodeWithText("隔离物理课").assertExists()
    }

    @Test fun openAndUndoFromMessage(){
        val args=InstrumentationRegistry.getArguments()
        require(screen.activity.packageName.endsWith(".alanqa13"))
        require(args.getString("origin")?.startsWith("http://127.0.0.1:")==true)
        ui.login(args)
        ui.chat()
        val client=screen.runOnIdle{ViewModelProvider(screen.activity)[Client::class.java]}
        screen.waitUntil(20000){client.chatLoaded&&!client.chatBusy&&!client.restoring}
        // Keep the QA account as-is. Swap just this activity's transports and restore both in finally.
        val old=listOf("http","workspaceHttp").associate { name ->
            val field=Client::class.java.getDeclaredField(name+"\$delegate").apply{isAccessible=true}
            field to (field.get(client) as Lazy<*>).also{it.value}
        }
        try{
            old.forEach{(field,holder)->
                val transport=(holder.value as OkHttpClient).newBuilder().addInterceptor { respond(it) }.build()
                field.set(client,lazyOf(transport))
            }
            screen.runOnUiThread{runBlocking {client.chooseConversation(cid)}}
            val receipt="查看已保存的笔记 · 第 18 页"
            val undo="已保存 · 撤销本次写入"
            click(receipt)
            loaded()
            click(undo)
            screen.waitUntil(12000){screen.onAllNodesWithText("笔记已移到回收站").fetchSemanticsNodes().isNotEmpty()}
            check(removed && deletes.toList()==listOf("1"))
            click("撤销删除")
            screen.waitUntil(12000){!removed && screen.onAllNodesWithText("撤销删除").fetchSemanticsNodes().isEmpty()}
            ui.back()
            click(receipt)
            loaded()
            screen.onNodeWithText(undo).assertExists()
            revision=2
            click(undo)
            screen.waitUntil(12000){screen.onAllNodesWithText("另一端已修改，未删除笔记。").fetchSemanticsNodes().isNotEmpty()}
            check(!removed && deletes.toList()==listOf("1","1"))
            ui.back()
            click(receipt)
            loaded()
            screen.onNodeWithText(undo).assertDoesNotExist()
            click("编辑")
            screen.onNodeWithText("后来自己补写").assertExists()
        }finally{
            old.forEach{(field,holder)->field.set(client,holder)}
        }
    }
}
