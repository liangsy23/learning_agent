package dev.learning.agent

import android.content.ClipboardManager
import android.content.Context
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Runs on a dedicated QA account with lesson13.pdf, a long quoted reply and Smith13.html. */
class ChatV13DeviceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private val client get() = ViewModelProvider(screen.activity)[Client::class.java]

    private fun open() {
        ui.login(InstrumentationRegistry.getArguments())
        ui.chat()
        screen.waitUntil(30_000) { screen.runOnIdle { client.chatLoaded && client.messages.size >= 4 } }
        ui.waitText("已附个人偏好")
    }

    private fun choose(name: String, option: String) {
        ui.icon(name)
        ui.click(option)
        screen.waitForIdle()
    }

    @Test fun preferencesDictationAndExistingFilePreserveDraft() {
        open()
        val input = screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
        val content = "正文仍保留"
        screen.onNodeWithContentDescription("学习方法").assertIsDisplayed()
        screen.onNodeWithContentDescription("AI 帮助程度").assertIsDisplayed()
        screen.onNodeWithContentDescription("思考投入").assertIsDisplayed()
        val original = screen.runOnIdle { client.helpLevel to client.reasoningEffort }
        try {
            if (original.first != "light") choose("AI 帮助程度", "轻度 · 提示")
            if (original.second != "high") choose("思考投入", "深度思考")
            input.performTextReplacement(content)
            choose("学习方法", "深度研究")
            ui.icon("添加附件")
            ui.waitText("拍照解题")
            ui.waitText("添加图片或文件")
            screen.onAllNodesWithText("深入解题").assertCountEquals(0)
            ui.click("语音输入")
            ui.waitText("开始口述")
            ui.click("取消")
            ui.icon("添加附件")
            ui.click("已有资料")
            ui.waitText("按文件名查找")
            ui.click("lesson13.pdf")
            ui.waitText("lesson13.pdf")
            screen.runOnIdle {
                check(client.mode == LearningMode.Research)
                check(client.helpLevel == "light" && client.reasoningEffort == "high")
                check(client.chatAttachmentIds.single() == client.files.first { it.name == "lesson13.pdf" }.id)
                check(client.chatDraft == content)
            }
            ui.icon("从消息移除附件")
            choose("学习方法", "自动选择")
            screen.runOnIdle {
                check(client.chatAttachmentIds.isEmpty() && client.mode == LearningMode.Auto)
                check(client.chatDraft == content)
            }
        } finally {
            screen.runOnIdle { client.changeHelp(original.first,original.second) }
        }
    }

    @Test fun copyQuoteAndReturn() {
        open()
        for (label in listOf("复制","存入笔记","引用")) {
            check(screen.onAllNodesWithContentDescription(label).fetchSemanticsNodes().isNotEmpty())
        }
        screen.onAllNodesWithText("复制代码").assertCountEquals(2).onLast().performClick()
        screen.runOnIdle {
            val clipboard = screen.activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            check(clipboard.primaryClip?.getItemAt(0)?.text?.toString() == "b=2\nprint(b)")
        }
        screen.onAllNodesWithContentDescription("引用").onFirst().performClick()
        screen.runOnIdle { check(client.quote != null) }
        ui.icon("移除引用")
        screen.runOnIdle { check(client.quote == null) }
        val link = hasText("“ 旧回答定位标记", substring = true) and hasClickAction()
        screen.onNodeWithTag("chat-messages").performScrollToNode(link)
        screen.onNode(link).performClick()
        ui.waitText("返回引用处")
        ui.waitText("旧回答定位标记")
        ui.click("返回引用处")
        screen.onAllNodesWithText("返回引用处").assertCountEquals(0)
    }

    @Test fun htmlFileCanReopenAndReset() {
        open()
        repeat(2) {
            ui.click("Smith13.html")
            val loaded = SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, "可视化已载入")
            screen.waitUntil(30_000) { screen.onAllNodes(loaded, useUnmergedTree=true).fetchSemanticsNodes().isNotEmpty() }
            ui.click("放大")
            ui.click("复位")
            screen.waitUntil(30_000) { screen.onAllNodes(loaded, useUnmergedTree=true).fetchSemanticsNodes().isNotEmpty() }
            ui.click("关闭")
            screen.onAllNodesWithText("复位").assertCountEquals(0)
        }
    }
}
