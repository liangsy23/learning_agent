package dev.learning.agent

import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.foundation.layout.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class StudyHomeTest {
    @get:Rule val screen=createAndroidComposeRule<MainActivity>()
    @Test fun interdisciplinaryShelfAndActions(){
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".studyqa") || screen.activity.packageName.endsWith(".alanqa13"))
        val context=screen.activity.applicationContext
        val dir=java.io.File(context.cacheDir,"study-photos").apply{mkdirs()}
        val fixture=java.io.File.createTempFile("question-", ".jpg",dir)
        try{
            val uri=androidx.core.content.FileProvider.getUriForFile(context,context.packageName+".studyphotos",fixture)
            check(context.contentResolver.getType(uri)=="image/jpeg")
            context.contentResolver.openOutputStream(uri)!!.use{it.write(123)}
            context.contentResolver.openInputStream(uri)!!.use{check(it.read()==123)}
        }finally{fixture.delete()}
        val now=System.currentTimeMillis()/1000
        val names=listOf("电磁场与微波","中国古代文学（上）","世界历史","民法学 A","西方哲学史","大学英语 II","金融学","现代艺术设计","城市观察工作坊")
        val rows=JSONArray()
        names.forEachIndexed{i,name->
            rows.put(JSONObject().put("course_id","c$i").put("course",name).put("term","秋季").put("location","主楼 311")
              .put("starts",now-1800+i*86400).put("ends",now+2080+i*86400))
        }
        val client=Client(screen.activity.application)
        screen.waitUntil(20000){!client.restoring && !client.timetableBusy}
        client.origin="http://127.0.0.1:1"
        val note=JSONObject().put("id","n").put("title","唐诗中的意象").put("source",JSONObject().put("course_id","c1"))
        val recent=JSONObject().put("title","传输线上的驻波").put("source",JSONObject().put("asset_id","a").put("course",names.first()).put("page",12))
        val showActions=androidx.compose.runtime.mutableStateOf(false)
        val search=androidx.compose.runtime.mutableStateOf(false)
        val query=androidx.compose.runtime.mutableStateOf("")
        val drawer=androidx.compose.runtime.mutableStateOf(false)
        val skill=androidx.compose.runtime.mutableStateOf("")
        screen.runOnUiThread {
            Client::class.java.getDeclaredMethod("updateTimetable",JSONArray::class.java).apply { isAccessible=true }.invoke(client,rows)
            screen.activity.setContent {MaterialTheme { Box(Modifier.systemBarsPadding()){
                if(showActions.value)AnswerActions(client,ChatMessage("assistant","驻波的定义是…",ordinal=1,
                    data=JSONObject().put("next_action",JSONObject().put("label",if(skill.value=="review")"做记忆卡" else "试一道题"))),
                    false,{},{})
                else CalmLearning(client,listOf(note),recent,"",search.value,query.value,{query.value=it},{search.value=it},{},{},{},{},{})
                if(drawer.value)StudyDrawer(left=false,close={drawer.value=false}){androidx.compose.material3.Text("测试抽屉")}
            }}}
        }
        screen.waitForIdle()
        screen.runOnIdle { check(client.timetable.firstOrNull()?.optString("course_id")=="c0") }
        screen.onNodeWithText("正在上课").assertIsDisplayed()
        screen.onNodeWithText("下一节课",substring=true).assertIsDisplayed()
        screen.onNodeWithText(names[1]+" · 主楼 311").assertIsDisplayed()
        screen.onNodeWithText("紧凑").performScrollTo().performClick()
        screen.onNodeWithText("最近笔记").assertExists()
        screen.onNodeWithText("列表").performClick()
        screen.onNodeWithText("书架").performClick()
        screen.waitForIdle()
        val inst=androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
        android.os.SystemClock.sleep(350)
        val shot=inst.uiAutomation.takeScreenshot()
        inst.targetContext.openFileOutput("study-screen.png",0).use{shot.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it)}
        screen.runOnIdle { search.value=true }
        screen.onNodeWithText("课程").performScrollTo().performClick()
        screen.onNode(hasSetTextAction()).performTextInput("中国古代")
        screen.onNodeWithText(names[1]).performClick()
        screen.onNodeWithText("唐诗中的意象").assertExists()
        screen.runOnIdle { showActions.value=true }
        screen.onNodeWithText("试一道题").assertExists()
        screen.runOnIdle { skill.value="review" }
        screen.onNodeWithText("做记忆卡").assertExists()
        screen.runOnIdle { drawer.value=true }
        screen.onNodeWithText("测试抽屉").assertIsDisplayed()
        screen.onNodeWithContentDescription("关闭").performClick()
        screen.onNodeWithContentDescription("引用").performClick()
        screen.runOnIdle { check(client.quote?.text=="驻波的定义是…") }
    }

    @Test fun recoverMarkReleaseAndRestoreCopy(){
        val ctx=screen.activity.applicationContext
        val dir=java.io.File(ctx.cacheDir,"test-audio-"+java.util.UUID.randomUUID()).apply{check(mkdirs())}
        try{
            val store=RecordingStore(dir)
            val id=java.util.UUID.randomUUID().toString()
            val draft=LocalRecording(id,null,null,RecordingUploadState.UNASSIGNED,createdAt=System.currentTimeMillis())
            store.save(draft)
            java.io.File(dir,"draft_"+id+".part").writeBytes(ByteArray(32044))
            Recorder.recover(dir)
            Recorder.recover(dir)
            val recovered=store.items().single()
            val file=requireNotNull(recovered.localAudio)
            check(recovered.size==32044L && file.readBytes().take(4).toByteArray().decodeToString()=="RIFF")
            check(recordedOffsetMs(file.length())==1000L)
            check(recordedOffsetMs(44L+2601000L*32)==2601000L)
            store.updateTimeMark(recovered, 800L,false)
            check(store.items().single().offsets==listOf(800L))
            store.updateTimeMark(recovered,800L,true)
            check(store.items().single().offsets.isEmpty())
            val bytes=file.readBytes()
            val hash=java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString(""){"%02x".format(it)}
            check(runCatching { store.releaseLocal(recovered,hash) }.isFailure && file.exists())
            val saved=recovered.copy(state=RecordingUploadState.UPLOADED)
            store.save(saved)
            check(runCatching { store.releaseLocal(saved,"wrong") }.isFailure && file.exists())
            store.releaseLocal(saved,hash)
            check(store.items().single().localAudio==null)
            val download=java.io.File(dir,"restore.download").apply { writeBytes(bytes) }
            store.restore(saved,download)
            check(requireNotNull(store.items().single().localAudio).readBytes().contentEquals(bytes))
        }finally{
            dir.listFiles().orEmpty().forEach{it.delete()}
            dir.delete()
        }
    }

    @Test fun speakUnsavedDraft(){
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13"))
        val client=Client(screen.activity.application)
        screen.waitUntil(6000){!client.restoring}
        client.origin="http://127.0.0.1:1"
        val text=androidx.compose.runtime.mutableStateOf("这是我自己的原话")
        var sent=""
        screen.runOnUiThread {
            screen.activity.setContent {MaterialTheme {Column(Modifier.systemBarsPadding()){
                NoteEditor(client,text.value,{text.value=it},{sent=it})
            }}}
        }
        screen.onNodeWithText("让阿蓝听我讲").performClick()
        screen.runOnIdle{check(sent==text.value && sent=="这是我自己的原话")}
    }

    @Test fun readingNoteKeepsOriginalPage(){
        val source=JSONObject().put("asset_id","lecture").put("page",18)
        val draft=androidx.compose.runtime.mutableStateOf(
            WorkspaceDrafts.NoteDraft(WorkspaceDrafts.Note(),"力的分解","",source))
        var saved: WorkspaceDrafts.NoteDraft?=null
        val page=androidx.compose.runtime.mutableIntStateOf(18)
        val visible=androidx.compose.runtime.mutableStateOf(true)
        screen.runOnUiThread {
            screen.activity.setContent {MaterialTheme {Column(Modifier.systemBarsPadding()){
                androidx.compose.material3.Text("正在阅读第 "+page.intValue+" 页")
                if(visible.value)InlineReaderNote(draft.value,false,{draft.value=it},{visible.value=false},{saved=draft.value})
                else androidx.compose.material3.TextButton(onClick={visible.value=true}){androidx.compose.material3.Text("继续写笔记")}
            }}}
        }
        screen.onNodeWithText("保存笔记").assertIsNotEnabled()
        screen.onAllNodes(hasSetTextAction())[1].performTextInput("按受力方向分解")
        screen.runOnIdle{page.intValue=19}
        screen.onNodeWithText("出处 · 第 18 页").assertExists()
        screen.onNodeWithText("收起草稿").performClick()
        screen.onNodeWithText("继续写笔记").performClick()
        screen.onNodeWithText("保存笔记").performClick()
        screen.runOnIdle{check(saved?.content=="按受力方向分解" && saved?.source?.getInt("page")==18)}
    }

    @Test fun seekLongWavAndReturnWithoutPlaying(){
        val pages=PlaybackPages(JSONObject().put("id","rec").put("segments",JSONArray()
            .put(JSONObject().put("start_ms",2600000).put("end_ms",2601000))
            .put(JSONObject().put("start_ms",2601000).put("end_ms",2602000)))
            .put("evidence",JSONArray()
                .put(JSONObject().put("segment",0).put("material_id","lecture").put("page",18))
                .put(JSONObject().put("segment",1).put("material_id","lecture").put("page",19).put("link_id","link"))),
            JSONObject().put("course_id","course").put("material_id","lecture"))
        check(pages.at(2600999).single().getInt("page")==18)
        val linked=pages.at(2601000).single()
        check(linked.getInt("page")==19 && linked.getString("link_id")=="link" &&
              linked.getInt("segment")==1 && linked.getLong("start_ms")==2601000L && linked.getString("recording_id")=="rec")
        check(!pages.at(2602000).single().has("segment"))
        val ctx=screen.activity.applicationContext
        val dir=java.io.File(ctx.cacheDir,"test-seek-"+java.util.UUID.randomUUID()).apply{check(mkdirs())}
        val player=RecordingPlayback()
        try{
            val store=RecordingStore(dir)
            val id=java.util.UUID.randomUUID().toString()
            store.save(LocalRecording(id,null,null,RecordingUploadState.UNASSIGNED,createdAt=System.currentTimeMillis()))
            // Sparse, silent 43:30 PCM fixture. No microphone access and no volume changes.
            java.io.RandomAccessFile(java.io.File(dir,"draft_"+id+".part"),"rw").use{it.setLength(44L+2610000L*32)}
            Recorder.recover(dir)
            val row=store.items().single()
            screen.runOnUiThread{player.play(row,2601000L)}
            screen.waitUntil(10000){player.playing||player.notice.isNotBlank()}
            screen.runOnIdle{
                check(player.playing && player.duration in 2609800L..2610200L){player.notice}
                player.update()
                check(player.position in 2600800L..2605000L){player.position}
                player.pause()
                player.seek(5000L,false)
                player.seek(12000L,false)
                player.seek(25000L,false)
                check(player.previous==null)
                player.play(row,2601000L)
            }
            screen.waitUntil(10000){player.playing}
            screen.runOnIdle{
                player.cycleSpeed();check(player.speed==1.25f)
                player.returnToPrevious()
                check(player.position==25000L && !player.playing && player.previous==null)
            }
        }finally{
            screen.runOnUiThread{player.close()}
            dir.listFiles().orEmpty().forEach{it.delete()}
            dir.delete()
        }
    }

    private fun fakeClient():Client {
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13"))
        val client=Client(screen.activity.application)
        screen.waitUntil(20000){!client.restoring && !client.timetableBusy && !client.filesBusy}
        client.origin="http://127.0.0.1:1"
        return client
    }

    // Production exposes these observable values as read-only outside Client.
    @Suppress("UNCHECKED_CAST")
    private fun <T> fixture(client:Client,name:String,value:T) {
        val state=Client::class.java.getDeclaredField(name+"\$delegate").apply{isAccessible=true}
            .get(client) as androidx.compose.runtime.MutableState<T>
        state.value=value
    }

    @Test fun liveClassCancellationAndOpeningMaterial(){
        val client=fakeClient()
        val now=System.currentTimeMillis()/1000
        // Use a zone where this instant is midday, including when CI runs near midnight.
        val zone=java.time.ZoneOffset.ofHours(12-java.time.Instant.ofEpochSecond(now).atOffset(java.time.ZoneOffset.UTC).hour)
        fun slot(start:Long,end:Long,cancelled:Boolean=false)=JSONObject().put("id","lecture")
            .put("starts",now+start).put("ends",now+end).put("cancelled",cancelled).put("material_id","file1")
            .put("course","电磁场").put("course_id","course1").put("location","甲楼301")
        var opened:JSONObject?=null
        screen.runOnUiThread {
            fixture(client,"timetableNotice","")
            val files=listOf(Asset("other","练习.pdf",10L,"course1","电磁场",lessonId="lecture"),
                Asset("file1","课件.pdf",10L,"course1","电磁场",lessonId="lecture"))
            val unbound=slot(-200,1200).apply{remove("material_id")}
            check(lessonMaterial(unbound,files)==null)
            check(lessonMaterial(unbound,files.take(1))?.id=="other")
            check(lessonMaterial(slot(-200,1200),files.take(1))==null)
            fixture(client,"files",files)
            fixture(client,"timetable",listOf(slot(-200,1200)))
            screen.activity.setContent {MaterialTheme {Column(Modifier.systemBarsPadding()){
                StudyStatus(client,zone,{},{},{opened=it})
            }}}
        }
        screen.onNodeWithText("正在上课").assertIsDisplayed()
        screen.onNodeWithText("甲楼301",substring=true).assertIsDisplayed()
        screen.onNodeWithText("打开课件",substring=true).performClick()
        screen.runOnIdle{check(opened?.optString("asset_id")=="file1")
            fixture(client,"timetable",listOf(slot(-200,1200,true)))}
        screen.onNodeWithText("还没有课表").assertIsDisplayed()
        screen.runOnIdle{fixture(client,"timetable",listOf(slot(-3600,-900),slot(600,2500)))}
        screen.onNodeWithText("课间休息").assertIsDisplayed()
        screen.runOnIdle{fixture(client,"timetable",listOf(slot(-3600,-900)))}
        screen.onNodeWithText("今天的课都结束了").assertIsDisplayed()
        screen.runOnIdle{fixture(client,"timetable",listOf(slot(86400,89000)))}
        screen.onNodeWithText("今天没有课").assertIsDisplayed()
        screen.runOnIdle{fixture(client,"timetable",emptyList<JSONObject>());fixture(client,"timetableNotice","网络错误")}
        screen.onNodeWithText("课表暂时不可用").assertIsDisplayed()
    }

    @Test fun quickWeekAndContinueReading(){
        val client=fakeClient()
        val shift=androidx.compose.runtime.mutableStateOf(false)
        var opened:JSONObject?=null
        val at=java.time.LocalDate.now().plusWeeks(1).atTime(10,0).atZone(java.time.ZoneId.systemDefault()).toEpochSecond()
        val lesson=JSONObject().put("id","lecture").put("course_id","course1").put("course","数字信号")
            .put("term","春季").put("starts",at).put("ends",at+1800).put("location","实验室202")
        val recent=JSONObject().put("title","实验讲义").put("source",JSONObject().put("asset_id","file1")
            .put("course","数字信号").put("course_id","course1").put("page",18))
        val note=JSONObject().put("id","note1").put("title","复习要点").put("source",JSONObject().put("course_id","course1"))
        screen.runOnUiThread {
            fixture(client,"timetable",listOf(lesson))
            screen.activity.setContent {MaterialTheme {Box(Modifier.systemBarsPadding()){
                CalmLearning(client,listOf(note),recent,"",false,"",{},{},{},{},{opened=it},{},{},
                    showWeek=shift.value,toggleWeek={shift.value=it})
            }}}
        }
        screen.onNodeWithText("继续阅读").performClick()
        screen.runOnIdle{check(opened?.optString("asset_id")=="file1" && opened?.optInt("page")==18)}
        screen.onNodeWithText("最近笔记").performClick()
        screen.runOnIdle{check(opened?.optString("note_id")=="note1")}
        screen.onNodeWithText("今天没有课").performClick()
        screen.onNodeWithText("下一周").performClick()
        screen.onNodeWithText("10:00 · 实验室202",substring=true).performClick()
        screen.onNodeWithContentDescription("返回课程列表").performClick()
        screen.onNodeWithText("10:00 · 实验室202",substring=true).assertIsDisplayed()
        screen.onNodeWithText("本周").performClick()
        screen.onNodeWithText("本周没有课次").assertExists()
    }
}
