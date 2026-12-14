package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Use only with the requested draft already saved in the supplied isolated account. */
class StudyContinuationTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun returnFromChatAndExplain() {
        val args = InstrumentationRegistry.getArguments()
        val id = requireNotNull(args.getString("practiceId"))
        val choice = requireNotNull(args.getString("choice"))
        val reason = requireNotNull(args.getString("reasonText"))
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
            .performTextReplacement("我还有五分钟，先学什么？")
        ui.icon("发送")
        ui.waitText("先用约")
        ui.click("继续作答 →")
        // A previous explicit "continue my draft" can leave the same worksheet
        // in the chat under the sheet. Exercise only the opened sheet.
        val dialog = hasAnyAncestor(hasTestTag("study-next-dialog"))
        fun field(tag: String) = hasTestTag(tag) and dialog
        screen.waitUntil(30_000) { screen.onAllNodes(field("practice-$id")).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(field("choice-$id-$choice")).assertIsSelected()
        screen.onNode(field("reason-$id")).assertTextContains(reason, substring = true)
        screen.onNode(field("receipt-$id")).assertDoesNotExist()
        if (args.getString("submit") != "true") return
        screen.onNode(field("submit-$id")).performScrollTo().performClick()
        screen.waitUntil(30_000) { screen.onAllNodes(field("receipt-$id")).fetchSemanticsNodes().isNotEmpty() }
        screen.onNode(field("receipt-$id")).assertTextContains(choice, substring = true)
        screen.onNode(field("answer-reflection")).performScrollTo().performClick()
        screen.onNode(hasText("看过提示") and dialog).performScrollTo().performClick()
        screen.waitUntil(30_000) {
            screen.onAllNodes(hasText("看过提示 · 修改") and dialog).fetchSemanticsNodes().isNotEmpty()
        }
        ui.icon("关闭接续")
        screen.onNodeWithTag("study-next-dialog").assertDoesNotExist()
        screen.onNodeWithTag("submit-$id").assertDoesNotExist()
    }
}
