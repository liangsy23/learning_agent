package dev.learning.agent

import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import java.io.File
import java.io.RandomAccessFile
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

class StudyRecordingTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    private fun client(): Client {
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".alanqa13"))
        val client = Client(screen.activity.application)
        screen.waitUntil(20000) { !client.restoring }
        client.origin = "http://127.0.0.1:1"
        return client
    }

    @Test fun cloudAvailabilityAndProcessingStages() {
        val client = client()
        val row = LocalRecording(UUID.randomUUID().toString(), "lesson", "电磁学",
            RecordingUploadState.UPLOADED, size=32044L, createdAt=1L)
        fun cloud() = JSONObject().put("size", row.size).put("received", row.size)
            .put("sha256", "a".repeat(64)).put("status","failed").put("audio_available",true)
        val remote = mutableStateOf(cloud())
        val player = RecordingPlayback()
        screen.runOnUiThread {
            screen.activity.setContent {
                MaterialTheme {
                    Column(Modifier.systemBarsPadding()) {
                        RecordingActions(client,row,player,remote.value,true) {}
                    }
                }
            }
        }
        screen.onNodeWithText("语音转写失败",substring=true).assertExists()
        screen.onNodeWithText("下载原声").assertIsEnabled()
        screen.onNodeWithText("开始或重试转写").assertExists()
        screen.onNodeWithText("释放本机副本").assertDoesNotExist()
        screen.runOnIdle { remote.value = cloud().put("segments",JSONArray()) }
        screen.onNodeWithText("课堂整理失败",substring=true).assertExists()
        screen.onNodeWithText("重试整理").assertExists()
        screen.onNodeWithText("开始或重试转写").assertDoesNotExist()
        screen.onNodeWithText("永久删除云端原声").assertDoesNotExist()
        screen.onNodeWithText("归档原声").performScrollTo().performClick()
        screen.onNodeWithText("解除课程关联？").assertIsDisplayed()
        screen.onNodeWithText("保留原声和转写",substring=true).assertExists()
        screen.onNodeWithText("取消").performClick()
        screen.runOnIdle { remote.value = cloud().put("archived",true) }
        screen.onNodeWithText("归档原声").assertDoesNotExist()
        screen.onNodeWithText("下载原声").assertIsEnabled()
        screen.onNodeWithText("永久删除云端原声").performScrollTo().performClick()
        screen.onNodeWithText("永久删除云端原声？").assertIsDisplayed()
        screen.onNodeWithText("永久删除").assertIsEnabled()
        screen.onNodeWithText("取消").performClick()
        screen.onNodeWithText("下载原声").assertIsEnabled()
        screen.runOnIdle { remote.value = cloud().put("audio_available",false) }
        screen.onNodeWithText("本机和云端都没有可用原声",substring=true).assertExists()
        screen.onNodeWithText("下载原声").assertDoesNotExist()
        screen.onNodeWithText("归档原声").assertDoesNotExist()
    }

    @Test fun replayMarkAskAndReadLinkedPage() {
        val client = client()
        val id = UUID.randomUUID().toString()
        val dir = File(screen.activity.cacheDir,"test-replay-"+id).apply { check(mkdirs()) }
        val player = RecordingPlayback()
        try {
            val store = RecordingStore(dir)
            store.save(LocalRecording(id,null,null,RecordingUploadState.UNASSIGNED,createdAt=1L))
            RandomAccessFile(File(dir,"draft_"+id+".part"),"rw").use { it.setLength(44L+32000L*40) }
            Recorder.recover(dir)
            val row = store.items().single().copy(marksMs=listOf(10000L))
            val segment = JSONObject().put("start_ms",10000L).put("end_ms",30000L).put("text","入射波")
            val link = JSONObject().put("segment",0).put("material_id","lecture").put("page",18).put("link_id","link")
            val remote = JSONObject().put("segments",JSONArray().put(segment)).put("evidence",JSONArray().put(link))
            var asked: JSONObject? = null
            var opened: JSONObject? = null
            screen.runOnUiThread {
                screen.activity.setContent {
                    MaterialTheme {
                        Column(Modifier.systemBarsPadding().verticalScroll(rememberScrollState())) {
                            RecordingActions(client,row,player,remote,true,{opened=it},{asked=it}) {}
                        }
                    }
                }
            }
            screen.onNodeWithText("听 00:10").performClick()
            screen.waitUntil(10000) { player.playing || player.notice.isNotBlank() }
            screen.runOnIdle {
                check(player.playing && player.position == 10000L)
                player.pause()
            }
            screen.onNodeWithText("前进 5 秒").performClick()
            screen.runOnIdle { check(player.position == 15000L) }
            screen.onNodeWithText("后退 5 秒").performClick()
            screen.onNodeWithText("1.0×").performClick()
            screen.runOnIdle { check(player.position == 10000L && player.speed == 1.25f) }
            screen.onNodeWithText("入射波").assertExists()
            screen.onNodeWithText("问这一段").performClick()
            screen.onNodeWithText("打开第 18 页").performClick()
            screen.runOnIdle {
                for (target in listOf(requireNotNull(asked),requireNotNull(opened))) {
                    check(target.getString("recording_id")==id && target.getInt("segment")==0)
                    check(target.getLong("start_ms")==10000L && target.getString("link_id")=="link")
                    check(target.getString("asset_id")=="lecture" && target.getInt("page")==18)
                }
                check(!player.playing)
            }
        } finally {
            screen.runOnUiThread { player.close() }
            dir.listFiles().orEmpty().forEach { it.delete() }
            dir.delete()
        }
    }
}
