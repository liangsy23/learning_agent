package dev.learning.agent

import android.graphics.Bitmap
import android.graphics.pdf.PdfDocument
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.core.content.FileProvider
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import okhttp3.OkHttpClient
import okhttp3.Request

/** Dedicated local QA only. Uses a real server and its worker, with the model boundary stubbed. */
class ChatV13FlowTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private val client get() = ViewModelProvider(screen.activity)[Client::class.java]
    private val field get() = screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())

    private fun waitFor(check: () -> Boolean) {
        screen.waitUntil(45_000) { screen.runOnIdle(check) }
    }
    private fun switchTo(id:String?=null) {
        runBlocking { withContext(Dispatchers.Main) { client.chooseConversation(id) } }
    }
    private fun inFreshChat(test:()->Unit) {
        val args=InstrumentationRegistry.getArguments()
        check(args.getString("account")?.startsWith("qachat-")==true)
        check(args.getString("origin")?.startsWith("http://127.0.0.1:")==true)
        ui.login(args)
        ui.chat()
        waitFor { client.chatLoaded && !client.chatBusy }
        val old = screen.runOnIdle { client.conversationId }
        switchTo()
        ui.waitText("自动帮助")
        try { test() } finally { switchTo(old) }
    }
    private fun send(question:String) {
        field.performTextReplacement(question)
        ui.icon("发送")
        waitFor { !client.chatBusy && client.chatNotice.isNotEmpty() ||
            (!client.chatBusy && client.messages.lastOrNull()?.role=="assistant" && client.messages.any { it.text==question }) }
        screen.runOnIdle { check(client.messages.any { it.text==question }) { client.chatNotice } }
    }

    @Test fun openByNameAndKeepDraftDuringQuickExplanation() = inFreshChat {
        send("打开 lesson13 第7页")
        ui.waitText("问阿蓝")
        ui.click("问阿蓝 ↗")
        ui.waitText("讲解这里")
        waitFor { client.chatContext?.optInt("page")==7 }
        field.performTextReplacement("我的原稿")
        ui.icon("添加附件")
        ui.click("已有资料")
        ui.click("lesson13.pdf")
        ui.icon("学习方法")
        ui.click("苏格拉底式引导")
        screen.onAllNodesWithContentDescription("引用").onFirst().performClick()
        val original = screen.runOnIdle {
            check(client.chatAttachmentIds.size==1 && client.quote!=null)
            client.chatContext!!.getString("workspace_ref")
        }
        ui.click("讲解这里")
        waitFor { !client.chatBusy && client.messages.any { it.text=="请帮我讲解这里的内容。" } }
        screen.runOnIdle {
            val sent=client.messages.last { it.role=="user" }
            val ctx=sent.data.getJSONObject("context")
            check(ctx.getString("workspace_ref")==original)
            check(!ctx.has("quoted_message_id") && !ctx.has("method") && !sent.data.has("files"))
            check(client.quote!=null && client.chatAttachmentIds.size==1)
            check(client.chatDraft=="我的原稿" && client.mode==LearningMode.Socratic)
        }
        ui.click("展开为对话")
        ui.waitText("我的原稿")
        ui.icon("移除引用")
        ui.icon("移除当前关联上下文")
        ui.icon("从消息移除附件")
        screen.runOnIdle {
            check(client.quote==null && client.chatContext==null && client.chatAttachmentIds.isEmpty())
            check(client.chatDraft=="我的原稿" && client.mode==LearningMode.Socratic)
        }
    }

    @Test fun noteReopensSameReplyAfterSecondNote() = inFreshChat {
        send("请提供这节课的一个例子")
        val path=screen.runOnIdle { "agent/conversations/"+client.conversationId+"/messages/"+client.messages.last().id+"/collect" }
        ui.icon("存入笔记")
        ui.waitText("撤销本次写入")
        ui.click("保留")
        // Preview prose is inside a WebView. The editor exposes the saved title.
        ui.click("编辑")
        ui.waitText("An answer to the original question")
        ui.click("取消编辑")
        ui.back()
        val tracked=runBlocking { client.apiCall(path,"POST",JSONObject()) as JSONObject }
        check(!tracked.optBoolean("created"))
        val other=runBlocking { client.apiCall("workspace/notes","POST",JSONObject().put("id",UUID.randomUUID().toString())
            .put("title","第二篇").put("content","另一份无关联笔记")) as JSONObject }
        check(other.getString("id")!=tracked.getString("id"))
        ui.icon("存入笔记")
        // Preview prose is inside a WebView. The editor exposes the saved title.
        ui.click("编辑")
        ui.waitText("An answer to the original question")
        ui.click("取消编辑")
        screen.onAllNodes(hasText("撤销本次写入",substring=true)).assertCountEquals(0)
        val again=runBlocking { client.apiCall(path,"POST",JSONObject()) as JSONObject }
        check(again.getString("id")==tracked.getString("id") && !again.optBoolean("created"))
        ui.back()
    }

    @Test fun restoreFailedQuestionProtectsContextAndPreferences() = inFreshChat {
        val old = JSONObject().put("course_id",UUID.randomUUID().toString())
        val current = JSONObject().put("asset_id",UUID.randomUUID().toString()).put("page",18)
        val quoted = UUID.randomUUID().toString()
        val session = UUID.randomUUID().toString()
        val saved = JSONObject().put("source",old).put("help_level","light").put("reasoning_effort","high")
            .put("method","feynman").put("quoted_message_id",quoted)
            .put("method_state",JSONObject().put("kind","feynman").put("session_id",session).put("step",2))
        fun question(context:JSONObject)=ChatMessage("user","请继续这道题",data=JSONObject()
            .put("can_restore",true).put("context",context))
        screen.runOnIdle {
            client.chatContext=current
            client.restoreQuestion(question(saved))
            check(client.chatContext===current && client.chatDraft.isEmpty())
            check(client.chatNotice.contains("已保留当前关联"))
            client.chatContext=null
            client.restoreQuestion(question(saved))
            check(client.chatDraft=="请继续这道题" && client.quote?.id==quoted)
            check(client.chatContext?.getString("course_id")==old.getString("course_id"))
            check(client.helpLevel=="light" && client.reasoningEffort=="high")
            check(client.teaching?.id==session && client.teaching?.step==2)
            client.chatDraft=""; client.chatContext=null; client.quote=null
            client.restoreQuestion(question(JSONObject().put("method","research")))
            check(client.researchScope=="course" && client.mode==LearningMode.Research)
            client.chatDraft=""
            client.restoreQuestion(question(JSONObject()))
            check(client.mode==LearningMode.Auto && client.helpLevel=="auto" && client.reasoningEffort=="auto")
            check(client.chatContext==null && client.quote==null)
            client.chatDraft=""
        }
    }

    @Test fun cancelRunningUploadAndRetryOnlyThatFile() = inFreshChat {
        // Verify cancellation reaches the real blocking OkHttp call. The
        // interceptor stops before DNS and never sends a packet.
        val started=CountDownLatch(1)
        val release=CountDownLatch(1)
        val http=OkHttpClient.Builder().addInterceptor {
            started.countDown()
            release.await(5,TimeUnit.SECONDS)
            throw java.io.IOException("cancelled test request")
        }.build()
        val call=http.newCall(Request.Builder().url("http://127.0.0.1:1/").build())
        val transfer=UploadTransfer("one")
        transfer.call=call
        transfer.job=kotlinx.coroutines.Job()
        val worker=Thread { runCatching { call.execute().close() } }
        worker.start()
        try {
            check(started.await(3,TimeUnit.SECONDS))
            transfer.cancel()
            check(call.isCanceled() && transfer.job?.isCancelled==true)
        } finally {
            release.countDown()
            worker.join(5000)
        }
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val folder=File(context.cacheDir,"study-photos").apply { mkdirs() }
        val files=List(3) { File(folder,"cancel-"+UUID.randomUUID()+".txt").apply { writeText("单件上传测试") } }
        try {
            val uris=files.map { FileProvider.getUriForFile(context,context.packageName+".studyphotos",it) }
            field.performTextReplacement("取消不影响别的文件")
            val ids=screen.runOnIdle {
                client.attachToChat(context.contentResolver,uris)
                val attached=client.chatAttachmentIds
                check(attached.size==3 && client.fileUploads.first().state==FileUploadState.UPLOADING)
                client.cancelChatUpload(attached[0])
                client.removeChatAttachment(attached[2])
                check(client.chatAttachmentIds==attached.take(2))
                attached
            }
            waitFor { client.fileUploads.singleOrNull()?.error=="已取消上传" && client.files.any { it.id==ids[1] } }
            screen.runOnIdle {
                check(!client.canSendChatDraft && client.files.none { it.id==ids[0] || it.id==ids[2] })
                check(client.chatDraft=="取消不影响别的文件")
            }
            screen.onAllNodesWithText("重试").onLast().performClick()
            waitFor { client.fileUploads.isEmpty() }
            screen.runOnIdle {
                check(client.canSendChatDraft && client.chatAttachmentIds==ids.take(2))
                check(client.files.count { it.id in ids }==2 && client.files.none { it.id==ids[2] })
                client.chatAttachmentIds.forEach { client.removeChatAttachment(it) }
                client.chatDraft=""
            }
        } finally { files.forEach { it.delete() } }
    }

    @Test fun sixFilesRetryOneAndSendImageAndPdf() = inFreshChat {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val folder=File(context.cacheDir,"study-photos").apply { mkdirs() }
        val batch=UUID.randomUUID().toString().take(8)
        val names=listOf("retry-$batch.txt","scan-$batch.png","example-$batch.pdf","a-$batch.txt","b-$batch.txt","extra-$batch.txt")
        val files=names.map { File(folder,it) }
        try {
            for (file in files.drop(3))file.writeText("只发这一条。")
            val image=Bitmap.createBitmap(200,100,Bitmap.Config.ARGB_8888)
            files[1].outputStream().use { image.compress(Bitmap.CompressFormat.PNG,100,it) }
            image.recycle()
            val pdf=PdfDocument()
            pdf.finishPage(pdf.startPage(PdfDocument.PageInfo.Builder(400,640,1).create()))
            files[2].outputStream().use(pdf::writeTo)
            pdf.close()
            val uris=files.map { FileProvider.getUriForFile(context,context.packageName+".studyphotos",it) }
            field.performTextReplacement("正文不要丢")
            screen.runOnIdle { client.attachToChat(context.contentResolver,uris) }
            ui.waitText(names.last())
            waitFor { client.fileUploads.size==1 && client.fileUploads.single().state==FileUploadState.FAILED }
            val before = screen.runOnIdle {
                check(client.chatAttachmentIds.size==5)
                check(client.chatDraft=="正文不要丢")
                client.chatAttachmentIds
            }
            files.first().writeText("恢复这一件。")
            screen.onAllNodesWithText("重试").onLast().performClick()
            waitFor { client.fileUploads.isEmpty() }
            screen.runOnIdle {
                check(client.chatAttachmentIds==before && client.chatDraft=="正文不要丢")
                check(client.files.count { it.name in names }==5)
                for (i in listOf(0,3,4))client.removeChatAttachment(before[i])
                check(client.chatAttachmentIds.size==2)
            }
            ui.icon("发送")
            waitFor { !client.chatBusy && client.messages.any { it.text=="正文不要丢" && it.ordinal>0 } }
            screen.runOnIdle {
                val sent=client.messages.last { it.role=="user" }
                val namesSeen=sent.data.getJSONArray("files").objects().map { it.getString("name") }
                check(namesSeen.toSet()==names.slice(1..2).toSet())
            }
        } finally {
            files.forEach { it.delete() }
        }
    }
}
