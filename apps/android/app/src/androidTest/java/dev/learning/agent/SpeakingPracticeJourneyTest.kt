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

/** Drive the foreground speaking UI; the host feeds a synthetic voice to the virtual microphone. */
class SpeakingPracticeJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun listenReviewAndSend() {
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        val inst = InstrumentationRegistry.getInstrumentation()
        val tag = requireNotNull(args.getString("fixture"))
        val folder = File(inst.targetContext.cacheDir,"voice-qa-$tag").apply { mkdirs() }
        fun shot(name: String) {
            val bitmap = requireNotNull(inst.uiAutomation.takeScreenshot())
            File(folder,"$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }
            bitmap.recycle()
        }
        ui.login(args); ui.chat()
        ui.icon("添加"); ui.click("英语口述"); ui.click("开始口述"); ui.waitText("正在听")
        File(folder,"listening").writeText("ready")
        val limit = SystemClock.elapsedRealtime()+60_000
        while (!File(folder,"done").exists()) {
            check(SystemClock.elapsedRealtime()<limit) { "No virtual microphone input received" }
            SystemClock.sleep(100)
        }
        ui.click("我说完了")
        fun awaitTranscription() = screen.waitUntil(75_000) {
            screen.onAllNodes(hasText("核对刚才说的话")).fetchSemanticsNodes().isNotEmpty() ||
                screen.onAllNodes(hasText("重试转写")).fetchSemanticsNodes().isNotEmpty()
        }
        awaitTranscription()
        File(inst.targetContext.cacheDir,"english-speech").listFiles()?.singleOrNull()?.copyTo(File(folder,"captured.pcm"))
        if (screen.onAllNodes(hasText("重试转写")).fetchSemanticsNodes().isNotEmpty()) {
            shot("first-error")
            ui.click("重试转写")
            awaitTranscription()
        }
        shot("review")
        val field = screen.onNode(hasText("核对刚才说的话") and hasSetTextAction())
        val heard = field.fetchSemanticsNode().config[SemanticsProperties.EditableText].text
        File(folder,"transcript").writeText(heard)
        check(heard.contains("meter",true)) { "转写未识别出关于借仪表的原句" }
        val reviewed = heard.trimEnd('.', ' ', '。')+"."
        field.performTextReplacement(reviewed)
        File(folder,"approved").writeText(reviewed)
        ui.click("给我反馈")
        ui.waitText(reviewed)
        File(folder,"submitted").writeText("true")
        screen.waitUntil(120_000) { File(folder,"received").exists() }
        shot("feedback")
    }
}
