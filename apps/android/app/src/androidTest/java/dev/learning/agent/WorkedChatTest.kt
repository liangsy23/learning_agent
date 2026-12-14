package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Open the account's latest three-step example after step 1 was viewed on the web. */
class WorkedChatTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun pickUpExample() {
        val args = InstrumentationRegistry.getArguments()
        val id = requireNotNull(args.getString("workedId"))
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        ui.waitText("想一想第 2 步")
        val sheet = hasAnyAncestor(hasTestTag("study-worked-$id"))
        val panel = hasAnyAncestor(hasTestTag("worked-panel-$id"))
        screen.onNode(hasText("先看提示") and sheet).performScrollTo().assertIsDisplayed().performClick()
        screen.waitUntil(20_000) {
            screen.onAllNodes(hasText("看这一步") and panel).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithTag("worked-answer-$id").assertDoesNotExist()
        if (args.getString("advance") != "true") return
        screen.onNode(hasText("看这一步") and panel).performScrollTo().assertIsDisplayed().performClick()
        screen.waitUntil(20_000) { screen.onAllNodesWithTag("worked-answer-$id").fetchSemanticsNodes().isNotEmpty() }
        screen.waitUntil(30_000) { screen.onAllNodesWithTag("worked-synced-$id-2").fetchSemanticsNodes().isNotEmpty() }
        ui.click("收起")
        ui.waitText("想一想第 3 步")
        screen.activityRule.scenario.recreate()
        ui.waitText("想一想第 3 步")
        screen.onNodeWithTag("worked-synced-$id-2").assertExists()
    }
}
