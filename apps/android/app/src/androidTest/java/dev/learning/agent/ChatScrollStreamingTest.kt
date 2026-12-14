package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import java.io.File
import kotlin.math.abs

/** Uses a QA conversation with at least two pages of distinctly labelled older messages. */
class ChatScrollStreamingTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun repliesGrowBeforeCompletionAndKeepTheReadPosition() {
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val client = ViewModelProvider(screen.activity)[Client::class.java]
        val list = screen.onNodeWithTag("chat-messages")
        screen.waitUntil(30_000) { screen.runOnIdle { client.chatLoaded && client.olderChatBefore > 0 } }

        val input = screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
        input.performTextReplacement(requireNotNull(args.getString("prompt")))
        ui.icon("发送")
        try {
            screen.waitUntil(60_000) {
                screen.onAllNodesWithTag("chat-live-reply", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
            }
        } catch (failure: AssertionError) {
            val state = screen.runOnIdle { "busy=${client.chatBusy}, partial=${client.partial.length}, notice=${client.chatNotice}" }
            throw AssertionError("Live reply did not appear ($state)", failure)
        }
        val firstVisible = System.currentTimeMillis()
        val firstLength = screen.runOnIdle { client.partial.length }
        check(firstLength > 0)

        val anchorLabel = requireNotNull(args.getString("historyAnchor"))
        val anchor = screen.onNodeWithText(anchorLabel)
        list.performScrollToNode(hasText(anchorLabel))
        val y = anchor.fetchSemanticsNode().boundsInRoot.top
        val beforeCompletion = screen.runOnIdle {
            client.chatBusy && client.activeAgentRun?.optString("state") != "completed"
        }
        check(beforeCompletion) { "The reply completed before checking the history position" }

        screen.waitUntil(60_000) { screen.runOnIdle { !client.chatBusy && client.activeAgentRun == null } }
        val visibleAfter = anchor.fetchSemanticsNode().boundsInRoot.top
        check(abs(y - visibleAfter) <= 2f) { "History moved from $y to $visibleAfter" }
        screen.onNodeWithContentDescription("回到最新消息").performClick()
        screen.onAllNodesWithTag("chat-live-reply").assertCountEquals(0)

        val count = screen.runOnIdle { client.messages.size }
        val older = hasText("查看更早消息") and hasClickAction()
        list.performScrollToNode(older)
        screen.onNode(older).performClick()
        screen.waitUntil(30_000) { screen.runOnIdle { client.messages.size > count } }
        val oldest = hasText(requireNotNull(args.getString("oldestLoaded")))
        list.performScrollToNode(oldest)
        screen.onNode(oldest).assertIsDisplayed()

        val result = JSONObject()
            .put("firstVisibleMs", firstVisible)
            .put("firstLength", firstLength)
            .put("anchorDuring", y.toDouble())
            .put("anchorAfter", visibleAfter.toDouble())
        File(screen.activity.cacheDir, "chat-stream-scroll.json").writeText(result.toString())
    }
}
