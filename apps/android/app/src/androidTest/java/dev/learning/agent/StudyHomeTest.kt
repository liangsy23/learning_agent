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
        org.junit.Assume.assumeTrue(screen.activity.packageName.endsWith(".studyqa"))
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
        screen.waitUntil(6000){!client.restoring}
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
                if(showActions.value)AnswerActions(client,"驻波的定义是…",null,true,{},skill.value){}
                else CalmLearning(client,listOf(note),recent,"",search.value,query.value,{query.value=it},{search.value=it},{},{},{},{},{})
                if(drawer.value)StudyDrawer(left=false,close={drawer.value=false}){androidx.compose.material3.Text("测试抽屉")}
            }}}
        }
        screen.waitUntil(7000){screen.onAllNodesWithText("正在上课").fetchSemanticsNodes().isNotEmpty()}
        screen.onNodeWithText(names[1]).assertIsDisplayed()
        screen.onNodeWithText("紧凑").performClick()
        screen.onNodeWithText("最近笔记").assertExists()
        screen.onNodeWithText("列表").performClick()
        screen.onNodeWithText("书架").performClick()
        screen.waitForIdle()
        val inst=androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
        android.os.SystemClock.sleep(350)
        val shot=inst.uiAutomation.takeScreenshot()
        inst.targetContext.openFileOutput("study-screen.png",0).use{shot.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it)}
        screen.runOnIdle { search.value=true }
        screen.onNodeWithText("课程").performClick()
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
        screen.runOnIdle { check(client.chatDraft.startsWith("> 驻波")) }
    }
}
