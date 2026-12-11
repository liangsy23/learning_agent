package dev.learning.agent

import android.graphics.Bitmap
import android.os.SystemClock
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Rule
import org.junit.Test

class SpokenReviewJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun hearCardAndSubmitOwnSpokenAnswer() {
        val inst=InstrumentationRegistry.getInstrumentation()
        val args=InstrumentationRegistry.getArguments()
        val ui=CurrentUi(screen)
        val rec=requireNotNull(args.getString("recommendation"))
        val dir=File(inst.targetContext.cacheDir,"spoken-review-"+requireNotNull(args.getString("fixture"))).apply { mkdirs() }
        fun shot(name:String) {
            val bitmap=checkNotNull(inst.uiAutomation.takeScreenshot())
            File(dir,"$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }; bitmap.recycle()
        }
        fun awaitFile(name:String,seconds:Int) {
            val limit=SystemClock.elapsedRealtime()+seconds*1000L
            while(!File(dir,name).exists()) { check(SystemClock.elapsedRealtime()<limit); SystemClock.sleep(100) }
        }
        ui.login(args);ui.click("跟进");ui.waitText("为你推荐")
        val target=hasTestTag("review-$rec")
        screen.waitUntil(30_000) { screen.onAllNodes(hasScrollToIndexAction()).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(hasScrollToIndexAction()).onFirst().performScrollToNode(target)
        screen.onNode(target).performClick()
        screen.waitUntil(150_000) { screen.onAllNodes(hasText("听题作答")).fetchSemanticsNodes().isNotEmpty() }
        File(dir,"ready").writeText("yes")
        awaitFile("read-now",15)
        ui.click("听题作答")
        screen.waitUntil(105_000) {
            screen.onAllNodes(hasText("正在听",substring=true) or hasText("当前设备没能朗读",substring=true)).fetchSemanticsNodes().isNotEmpty()
        }
        shot("listening")
        screen.onNode(hasText("正在听",substring=true)).assertExists()
        File(dir,"listening").writeText("yes")
        awaitFile("done",40)
        ui.click("我说完了")
        ui.waitText("核对刚才说的话")
        val raw=screen.onNode(hasSetTextAction() and hasText("核对刚才说的话")).fetchSemanticsNode().config[SemanticsProperties.EditableText].text
        check(raw.isNotBlank())
        File(dir,"transcript").writeText(raw);shot("review")
        ui.click("提交答案")
        ui.waitText("我的作答")
        ui.waitText("再看一下这一步")
        shot("grade")
    }
}
