package dev.learning.agent

import android.net.Uri
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import java.io.File
import java.time.LocalDate
import java.time.ZoneId
import java.util.UUID
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class StudyOfflineTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private fun uuid() = UUID.randomUUID().toString()
    private fun offlineClient():Client {
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13"))
        val client=Client(screen.activity.application)
        screen.waitUntil(20000){!client.restoring}
        client.origin="http://127.0.0.1:1"
        return client
    }

    // All audio is synthetic. No device permissions, server calls or hardware capture.
    private fun inCache(test:(File,RecordingStore)->Unit){
        val dir=File(screen.activity.cacheDir,"offline-qa-"+uuid()).apply{check(mkdirs())}
        try { test(dir,RecordingStore(dir)) } finally {
            dir.listFiles().orEmpty().forEach{it.delete()}
            dir.delete()
        }
    }

    @Test fun downloadStampAfterRestore() = inCache { dir,store ->
        val row=LocalRecording(uuid(),uuid(),"测试课",RecordingUploadState.UPLOADED,
            size=32044L,createdAt=1L,uploadedAt=1000L)
        val scratch=File(dir,"qa.download")
        scratch.writeBytes(ByteArray(17))
        check(runCatching { store.restore(row,scratch) }.isFailure)
        check(store.items().isEmpty())
        scratch.writeBytes(ByteArray(32044))
        val start=System.currentTimeMillis()
        store.restore(row,scratch)
        val restored=RecordingStore(dir).items().single()
        check(restored.uploadedAt==1000L && requireNotNull(restored.downloadedAt)>=start)
        check(restored.localAudio?.length()==row.size)
    }

    @Test fun offlinePauseMarkAndAssociate() = inCache { dir,store ->
        val id=uuid()
        val lesson=uuid()
        val asset=uuid()
        store.save(LocalRecording(id,null,null,RecordingUploadState.UNASSIGNED,createdAt=1L))
        val partial=File(dir,"draft_"+id+".part")
        partial.outputStream().use { out ->
            out.write(ByteArray(44))
            val second=ByteArray(32000)
            repeat(10){appendRecordingBuffer(out,second,second.size,false)}
            val first=recordedOffsetMs(partial.length())
            check(first==10000L)
            check(store.addMark(id,first,LessonTap.at(id,first,asset,18))==1)
            repeat(5){check(appendRecordingBuffer(out,second,second.size,true)==0)}
            check(recordedOffsetMs(partial.length())==first)
            repeat(10){appendRecordingBuffer(out,second,second.size,false)}
            val last=recordedOffsetMs(partial.length())
            check(last==20000L && store.addMark(id,last,LessonTap.at(id,last,asset,19))==2)
        }
        Recorder.recover(dir)
        val before=store.items().single()
        val bytes=requireNotNull(before.localAudio).readBytes()
        check(before.state==RecordingUploadState.UNASSIGNED && bytes.size==640044)
        check(store.associate(id,lesson,"物理"))
        check(!store.associate(id,uuid(),"别的课"))
        val after=RecordingStore(dir).items().single()
        check(after.lessonId==lesson && after.course=="物理" && after.id==id)
        check(after.pageMarks.map{it.page}==listOf(18,19) && after.offsets==listOf(10000L,20000L))
        check(requireNotNull(after.localAudio).readBytes().contentEquals(bytes))
    }

    @Test fun optInStorageAndPauseLabels() {
        val idle=CapturePhase.IDLE
        check(!canAutoRecord(false,idle,true,true))
        check(!canAutoRecord(true,idle,false,true))
        check(!canAutoRecord(true,idle,true,false))
        check(!canAutoRecord(true,CapturePhase.RECORDING,true,true))
        check(canAutoRecord(true,idle,true,true))
        val mb=1024L*1024
        check(!RecordingSpace.canStart(8*mb-1) && RecordingSpace.canStart(8*mb))
        check(!RecordingSpace.canContinue(4*mb-1) && RecordingSpace.canContinue(4*mb))
        check(RecordingSpace.warning(160*mb)==null)
        check(requireNotNull(RecordingSpace.warning(4*mb+1920000L*10)).contains("10 分钟"))
        val status=mutableStateOf(CaptureState(phase=CapturePhase.RECORDING,paused=true,elapsedMs=10000L))
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()){
                RecordingStatus(status.value,null,""){}
            }}}
        }
        screen.onNodeWithText("录音已暂停",substring=true).assertExists()
        screen.onNodeWithText("00:10").assertExists()
        screen.runOnIdle { status.value=status.value.copy(paused=false,elapsedMs=20000L) }
        screen.onNodeWithText("正在听课",substring=true).assertExists()
        screen.onNodeWithText("00:20").assertExists()
    }

    @Test fun recordingDrawerAndDateSearch() = inCache { dir,store ->
        val client=offlineClient()
        for(day in listOf(9,10)){
            val id=uuid()
            val time=LocalDate.of(2026,12,day).atTime(12,0).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
            store.save(LocalRecording(id,uuid(),"物理",RecordingUploadState.SAVED,
                createdAt=time,marksMs=listOf(day*1000L)))
            File(dir,"draft_"+id+".part").writeBytes(ByteArray(384044))
        }
        Recorder.recover(dir)
        val rows=store.items()
        check(rows.size==2)
        val open=mutableStateOf(false)
        screen.runOnUiThread {
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()){
                CalmIcon("mic","课堂录音"){open.value=true}
                if(open.value) RecordingDetails(client,CaptureState(),rows){open.value=false}
            }}}
        }
        screen.onNodeWithContentDescription("课堂录音").performClick()
        screen.onNodeWithText("本机占用",substring=true).assertExists()
        screen.onNodeWithText("开始").assertExists()
        screen.onNode(hasSetTextAction()).performTextReplacement("2026-12-10")
        screen.onNodeWithText("听 00:10").assertExists()
        screen.onNodeWithText("回听原声").assertExists()
        screen.onNode(hasSetTextAction()).performTextReplacement("2026-12-09")
        screen.onNodeWithText("听 00:09").assertExists()
        screen.onNodeWithText("听 00:10").assertDoesNotExist()
        screen.onNode(hasSetTextAction()).performTextReplacement("历史")
        screen.onNodeWithText("没有符合条件的录音").assertExists()
        screen.runOnIdle { open.value=false }
    }

    @Test fun referenceRemovalAndViewport() {
        val client=offlineClient()
        val target=PdfRegion(18,.21f,.15f,.30f,.11f)
        val snap=JSONObject().put("selection",target.selection()).put("target",JSONObject().put("page",18))
        check(PdfRegion.from(snap)==target)
        val view=PdfViewport(18,362,2.25f,Offset(-34f,16f))
        check(PdfViewport.restore(JSONObject(view.json().toString()),17,20)==view)
        check(PdfViewport.restore(null,18,20).index==18)
        screen.runOnUiThread {
            client.chatContext=JSONObject().put("asset_id",uuid()).put("page",18)
                .put("workspace",snap).put("workspace_ref",uuid())
            screen.activity.setContent { MaterialTheme { Column(Modifier.systemBarsPadding()){
                ChatContextAndFiles(client,{},{})
            }}}
        }
        screen.onNodeWithText("第 18 页选区",substring=true).assertExists()
        screen.onNodeWithText("查看选区").assertExists()
        screen.onNodeWithContentDescription("移除当前关联上下文").performClick()
        screen.runOnIdle { check(client.chatContext==null) }
        screen.onNodeWithText("查看选区").assertDoesNotExist()
    }

    @Test fun idsRetriesAndStaleProposals() {
        val failed=FileUpload(uuid(),Uri.EMPTY,FileAssignment(uuid(),uuid()),"第18页.pdf",FileUploadState.FAILED,"网络中断")
        val queued=failed.forRetry()
        check(queued.id==failed.id && queued.name==failed.name && queued.assignment==failed.assignment)
        check(queued.state==FileUploadState.QUEUED && queued.error==null && runCatching{queued.forRetry()}.isFailure)
        val drafts=WorkspaceDrafts()
        val a=WorkspaceDrafts.Note(uuid(),3,"甲","原文")
        val b=WorkspaceDrafts.Note(uuid(),1,"乙","另一份")
        for(row in listOf(a,b)) drafts.notes[row.id]=WorkspaceDrafts.NoteDraft(row,row.title,row.content,JSONObject())
        val proposal=NoteProposal(a.content,0,2,"新稿")
        check(proposal.canApply(a.content) && !proposal.canApply("自己改过"))
        drafts.notes[a.id]=drafts.notes.getValue(a.id).copy(content=proposal.result)
        check(drafts.notes.getValue(a.id).original.id==a.id && drafts.notes.getValue(b.id).content=="另一份")
        check(proposal.canUndo("新稿") && !proposal.canUndo("后来改的稿子"))
    }
}
