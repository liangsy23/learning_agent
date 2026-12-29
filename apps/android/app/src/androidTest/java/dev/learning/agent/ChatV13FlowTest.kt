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
import okhttp3.ResponseBody.Companion.toResponseBody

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

    private fun editLoadedNote() {
        val edit = hasClickAction() and hasText("编辑") and isEnabled()
        screen.waitUntil(12000) { screen.onAllNodes(edit).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(edit).assertIsDisplayed().performClick()
    }

    /** Run alongside recent-cross.spec.mjs on the loopback-only workspace fixture.
     * A browser records both a document and a note, then reads our new page. */
    @Test fun recentMaterialAndNoteAcrossClients() = inFreshChat {
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        check(InstrumentationRegistry.getArguments().getString("origin")=="http://127.0.0.1:17613")
        send("打开最近课件")
        ui.waitText("7 / 19")
        screen.onNodeWithText("7 / 19").assertIsDisplayed()
        // A detail page gives the whole bottom edge to the document.
        listOf("对话","学习","作业本","跟进").forEach {
            screen.onAllNodes(hasText(it) and hasClickAction()).assertCountEquals(0)
        }
        // Wait for the reader's first position (not just an early page counter).
        fun savedAt(n:Int):Boolean {
            val entry=runBlocking { client.apiCall("workspace/reading-state") as? JSONObject }
            return entry?.optJSONObject("source")?.optInt("page")==n
        }
        screen.waitUntil(15000){ savedAt(7) }
        ui.click("7 / 19")
        screen.onNode(hasSetTextAction() and hasText("页码（1 ~ 19）")).performTextReplacement("16")
        ui.click("跳转")
        ui.waitText("16 / 19")
        screen.waitUntil(15000){ savedAt(16) }
        ui.back()
        ui.waitText("自动帮助")
        send("打开最近笔记")
        editLoadedNote()
        screen.waitUntil(12000) {
            screen.onAllNodes(hasText("第二篇", substring=true) and hasSetTextAction()).fetchSemanticsNodes().isNotEmpty()
        }
        val title = screen.onNode(hasText("第二篇", substring=true) and hasSetTextAction())
        title.assertIsDisplayed().performTextReplacement("第二篇 · 第16页 " + UUID.randomUUID().toString().take(8))
        // Hold the real response until after Back to reproduce a slow connection.
        val slot = Client::class.java.getDeclaredField("workspaceHttp\$delegate").apply { isAccessible = true }
        val transport = slot.get(client) as Lazy<*>
        val arrived = CountDownLatch(1)
        val release = CountDownLatch(1)
        val delayed = (transport.value as OkHttpClient).newBuilder().addInterceptor { chain ->
            val req = chain.request()
            chain.proceed(req).also {
                if (req.method=="PUT" && req.url.encodedPath.contains("/workspace/notes/")) {
                    arrived.countDown()
                    release.await(12, TimeUnit.SECONDS)
                }
            }
        }.build()
        try {
            slot.set(client, lazyOf(delayed))
            ui.click("保存")
            check(arrived.await(10, TimeUnit.SECONDS))
            ui.back()
            screen.onAllNodesWithText("有未保存的内容").assertCountEquals(0)
            release.countDown()
            ui.waitText("自动帮助")
            field.assertIsDisplayed()
        } finally {
            release.countDown()
            slot.set(client, transport)
        }
    }


    @Test fun sameActionDeliveredTwiceAfterLeavingAndEditWhileSaving() = replayAfterLeaving(false)
    @Test fun focusReturnsBeforeOldActionArrives() = replayAfterLeaving(true)

    private fun replayAfterLeaving(temporaryWindow:Boolean) = inFreshChat {
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        require(InstrumentationRegistry.getArguments().getString("origin")=="http://127.0.0.1:17613")
        val note=runBlocking { client.apiCall("workspace/notes","POST",JSONObject()
            .put("id",UUID.randomUUID().toString()).put("title","离开对话测试").put("content","本机测试正文")) as JSONObject }
        val key=note.getString("id")
        runBlocking { client.apiCall("workspace/reading-state","PUT",JSONObject().put("source",JSONObject().put("note_id",key))) }
        val deliver = CountDownLatch(1)
        val waiting = CountDownLatch(1)
        val holdSave = CountDownLatch(1)
        val saved = CountDownLatch(1)
        val receipts = java.util.concurrent.CopyOnWriteArrayList<String>()
        fun slot(name:String)=Client::class.java.getDeclaredField(name+"\$delegate").apply{ isAccessible=true }
        val httpSlot=slot("http")
        val workSlot=slot("workspaceHttp")
        val http=httpSlot.get(client) as Lazy<*>
        val work=workSlot.get(client) as Lazy<*>
        val delayed=(http.value as OkHttpClient).newBuilder().addInterceptor { chain ->
            val req=chain.request()
            val path=req.url.encodedPath
            val response=chain.proceed(req)
            if (path.endsWith("/ack")) {
                val body=okio.Buffer().also { req.body!!.writeTo(it) }
                receipts.add(JSONObject(body.readUtf8()).getString("status"))
            }
            if (path.endsWith("/events") && response.isSuccessful) {
                val stream=response.body!!
                val lines=stream.string().lineSequence().filter { it.isNotBlank() }.toList()
                val replay=lines.flatMap { line ->
                    val event=JSONObject(line)
                    if(event.optString("event")=="workspace_action"){
                        waiting.countDown()
                        deliver.await(15, TimeUnit.SECONDS)
                        listOf(line,event.put("id",0).toString())
                    }else listOf(line)
                }.joinToString("\n",postfix="\n")
                response.newBuilder().body(replay.toResponseBody(stream.contentType())).build()
            } else response
        }.build()
        val delayedSave=(work.value as OkHttpClient).newBuilder().addInterceptor { chain ->
            val req=chain.request()
            chain.proceed(req).also {
                if(req.method=="PUT" && req.url.encodedPath.endsWith("/notes/$key")){
                    check(it.isSuccessful) { "note save HTTP ${it.code}" }
                    saved.countDown()
                    holdSave.await(12, TimeUnit.SECONDS)
                }
            }
        }.build()
        try {
            httpSlot.set(client,lazyOf(delayed))
            workSlot.set(client,lazyOf(delayedSave))
            field.performTextReplacement("打开最近笔记")
            ui.icon("发送")
            check(waiting.await(15,TimeUnit.SECONDS)) { "expected a real navigation event" }
            if (temporaryWindow) {
                // Move actual input focus to a different window, then return before the response.
                val other=screen.runOnIdle { android.app.Dialog(screen.activity).also { it.show() } }
                try {
                    screen.waitUntil(5000) { screen.runOnIdle { !screen.activity.hasWindowFocus() } }
                } finally { screen.runOnIdle { other.dismiss() } }
                screen.waitUntil(5000) { screen.runOnIdle { screen.activity.hasWindowFocus() } }
            } else {
                ui.click("学习")
                ui.waitText("我的课程")
            }
            deliver.countDown()
            waitFor { !client.chatBusy && receipts.isNotEmpty() }
            check(receipts.toList()==listOf("deferred")) { "unexpected receipts $receipts" }
            if (!temporaryWindow) {
                screen.onNodeWithText("我的课程").assertIsDisplayed()
                ui.click("对话")
            }
            ui.waitText("查看笔记")
            ui.click("查看笔记")
            editLoadedNote()
            val title=screen.onNode(hasSetTextAction() and hasText("标题"))
            title.performTextReplacement("先发出的标题")
            ui.click("保存")
            check(saved.await(10,TimeUnit.SECONDS))
            title.performTextReplacement("保存时继续输入")
            holdSave.countDown()
            screen.waitUntil(10000) { screen.onAllNodes(hasText("保存") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
            title.assertTextContains("保存时继续输入")
            ui.click("保存")
            screen.waitUntil(10000) { screen.onAllNodes(hasText("编辑") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
            val updated=runBlocking { client.apiCall("workspace/notes/$key") as JSONObject }
            check(updated.getString("title")=="保存时继续输入" && updated.getInt("revision")==note.getInt("revision")+2)
            ui.back()
            field.assertIsDisplayed()
            check(receipts.toList()==listOf("deferred")) { "unexpected receipts $receipts" }
        } finally {
            deliver.countDown()
            holdSave.countDown()
            httpSlot.set(client,http)
            workSlot.set(client,work)
        }
    }

    @Test fun noteIdentityHistoryAndConcurrentEditor() = inFreshChat {
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        require(InstrumentationRegistry.getArguments().getString("origin")=="http://127.0.0.1:17613")
        fun request(path:String, method:String="GET",body:JSONObject?=null)=runBlocking { client.apiCall(path,method,body) }
        fun create(label:String, source:JSONObject) = request("workspace/notes","POST",JSONObject()
            .put("id",UUID.randomUUID().toString()).put("title",label).put("source",source).put("content","课堂原稿")) as JSONObject
        fun enabled(label:String) {
            val match=hasClickAction() and hasText(label) and isEnabled()
            screen.waitUntil(10000) { screen.onAllNodes(match).fetchSemanticsNodes().isNotEmpty() }
            screen.onAllNodes(match).onLast().performClick()
        }
        fun waitClosed(label:String) {
            screen.waitUntil(10000) { screen.onAllNodes(hasText(label)).fetchSemanticsNodes().isEmpty() }
        }
        val file=(request("files") as org.json.JSONArray).objects().first{it.optString("name")=="lesson13.pdf"}
        val source=JSONObject().put("asset_id",file.getString("id")).put("page",7)
        val first=create("课堂草稿甲",source)
        val original=first.getInt("revision")
        val key=first.getString("id")
        val path="workspace/notes/$key"
        fun current()=request(path) as JSONObject
        request("workspace/reading-state","PUT",JSONObject().put("source",JSONObject().put("note_id",key)))
        send("打开最近笔记")
        editLoadedNote()
        val title = screen.onNode(hasText("标题") and hasSetTextAction())
        title.performTextReplacement("甲第二版")
        val other=create("课堂草稿乙",JSONObject())
        val refreshed=(request("workspace/notes") as org.json.JSONArray).objects()
        check(refreshed.any{it.getString("id")==other.getString("id")})
        enabled("保存")
        waitClosed("取消编辑")
        check(current().getString("title")=="甲第二版")
        val unchanged=request("workspace/notes/"+other.getString("id")) as JSONObject
        check(unchanged.getString("title")=="课堂草稿乙" && unchanged.getInt("revision")==other.getInt("revision"))
        ui.icon("笔记选项")
        enabled("历史版本")
        enabled("课堂草稿甲 · 版本 $original")
        enabled("恢复此版本")
        waitClosed("恢复此版本")
        check(current().getString("title")=="课堂草稿甲" && current().getInt("revision")==original+2)
        try {
            request("$path/restore","POST",JSONObject().put("revision",original+1).put("expected_revision",original+1))
            error("stale restore succeeded")
        } catch (e:ApiRequestRejected) { check(e.status==409) }
        ui.icon("笔记选项")
        enabled("删除笔记")
        enabled("删除")
        ui.waitText("撤销删除")
        check((request("workspace/notes") as org.json.JSONArray).objects().none{it.getString("id")==key})
        enabled("撤销删除")
        waitClosed("撤销删除")
        val restored=current()
        check(restored.getInt("revision")==original+2 && restored.getString("content")=="课堂原稿")
        check(restored.getJSONObject("source").getInt("page")==7 &&
            restored.getJSONObject("source").getString("asset_id")==source.getString("asset_id"))
        editLoadedNote()
        title.performTextReplacement("保留本机稿")
        request(path,"PUT",JSONObject().put("title","另一端先保存").put("content","外部改动").put("revision",original+2))
        enabled("保存")
        enabled("对照最新版本")
        screen.waitUntil(12000) { screen.onNodeWithText("外部改动").isDisplayed() }
        screen.onNodeWithText("外部改动").assertIsDisplayed()
        val returnButton=screen.onNodeWithText("返回草稿")
        returnButton.assertIsDisplayed().assertIsEnabled().performClick()
        title.assertTextContains("保留本机稿")
        check(current().getString("title")=="另一端先保存")
        ui.back()
        enabled("保留草稿并离开")
        screen.waitUntil(10000) { field.isDisplayed() }
        field.assertIsDisplayed()
    }

    @Test fun compareWithBrowserWrite() = inFreshChat {
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        require(InstrumentationRegistry.getArguments().getString("origin")=="http://127.0.0.1:17613")
        val initial=runBlocking { client.workspace("reading-state") as JSONObject }
        val key=initial.getJSONObject("source").getString("note_id")
        fun read()=runBlocking { client.workspace("notes/$key") as JSONObject }
        fun signal(value:String) {
            InstrumentationRegistry.getInstrumentation().sendStatus(2, android.os.Bundle().apply {putString("stream",value)})
        }
        check(read().getString("title")=="双端对照原稿")
        send("打开最近笔记")
        editLoadedNote()
        val title=screen.onNode(hasSetTextAction() and hasText("标题"))
        title.assertTextContains("双端对照原稿")
        title.performTextReplacement("手机没有提交的标题")
        signal("ANDROID_DRAFT_READY")
        screen.waitUntil(25000) { read().getString("content")=="网页保存的正文" }
        screen.onNodeWithText("保存").assertIsEnabled().performClick()
        screen.waitUntil(12000) { screen.onNodeWithText("对照最新版本").isDisplayed() }
        screen.onNodeWithText("对照最新版本").performClick()
        screen.waitUntil(12000) { screen.onNodeWithText("网页保存的正文").isDisplayed() }
        screen.onNodeWithText("返回草稿").assertIsDisplayed().performClick()
        title.assertTextContains("手机没有提交的标题")
        check(read().getString("title")=="双端对照原稿")
        signal("ANDROID_KEPT_BOTH")
        ui.back()
        ui.click("保留草稿并离开")
        screen.waitUntil(10000){field.isDisplayed()}
    }

    @Test fun readerOpensLastPageAndPreviousFileFromHome() = inFreshChat {
        require(screen.activity.packageName=="dev.learning.agent.alanqa13")
        require(InstrumentationRegistry.getArguments().getString("origin")=="http://127.0.0.1:17613")
        fun request(path:String, method:String="GET",body:JSONObject?=null)=runBlocking { client.apiCall(path,method,body) }
        val files=(request("files") as org.json.JSONArray).objects()
        val previous=files.first { it.getString("name").startsWith("example-") && it.getString("name").endsWith(".pdf") }
        val document=files.first { it.getString("name")=="lesson13.pdf" }
        fun rememberPage(file:JSONObject) {
            val source=JSONObject().put("asset_id",file.getString("id")).put("page",1).put("name",file.getString("name"))
            request("workspace/reading-state","PUT",JSONObject().put("source",source).put("title",file.getString("name")))
        }
        fun saved(page:Int,id:String):Boolean {
            val source=(request("workspace/reading-state") as JSONObject).getJSONObject("source")
            return source.optInt("page")==page && source.optString("asset_id")==id
        }
        fun shown(text:String) {
            screen.waitUntil(12000){screen.onAllNodes(hasText(text,substring=true)).fetchSemanticsNodes().isNotEmpty()}
        }
        fun pageVisible(page:Int) {
            val image=screen.onNodeWithContentDescription("课件第 $page 页")
            screen.waitUntil(12000){ image.isDisplayed() }
            image.assertIsDisplayed()
        }
        rememberPage(previous)
        ui.click("学习")
        shown(previous.getString("name"))
        ui.click("继续阅读")
        pageVisible(1)
        ui.back()
        shown("继续阅读")
        ui.click("对话")
        rememberPage(document)
        ui.click("学习")
        shown("lesson13.pdf")
        ui.click("继续阅读")
        pageVisible(1)
        ui.click("1 / 19")
        screen.onNode(hasSetTextAction() and hasText("页码（1 ~ 19）")).performTextReplacement("18")
        ui.click("跳转")
        pageVisible(18)
        screen.waitUntil(15000){saved(18,document.getString("id"))}
        ui.back()
        shown("第 18 页")
        screen.onNode(hasText("继续阅读") and hasText("lesson13.pdf") and hasText("第 18 页",substring=true)).performClick()
        pageVisible(18)
        screen.onNodeWithText("18 / 19").assertIsDisplayed()
        ui.back()
        shown("最近查看")
        screen.onNode(hasText("最近查看") and hasText(previous.getString("name"))).performClick()
        pageVisible(1)
        screen.waitUntil(15000){saved(1,previous.getString("id"))}
        ui.back()
        shown("最近笔记")
        val note=(request("workspace/notes") as org.json.JSONArray).objects().first()
        screen.onNode(hasText("最近笔记") and hasText(note.getString("title"))).performClick()
        editLoadedNote()
        screen.onNode(hasSetTextAction() and hasText("标题")).assertTextContains(note.getString("title"))
        ui.back()
        screen.waitUntil(10000){screen.onAllNodes(hasClickAction() and hasText("对话")).fetchSemanticsNodes().isNotEmpty()}
        ui.chat()
    }
}
