package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Run only on an isolated account with an already generated practice activity. */
class PracticeChatTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun resumeWebDraft() {
        val args = InstrumentationRegistry.getArguments()
        val id = requireNotNull(args.getString("practiceId"))
        val choice = requireNotNull(args.getString("choice"))
        val reason = requireNotNull(args.getString("reasonText"))
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        screen.waitUntil(30_000) { screen.onAllNodesWithTag("practice-$id").fetchSemanticsNodes().isNotEmpty() }
        screen.onNodeWithTag("choice-$id-$choice").assertIsSelected()
        screen.onNodeWithTag("reason-$id").assertTextContains(reason, substring = true)
        screen.onNodeWithTag("receipt-$id").assertDoesNotExist()
        if (args.getString("submit") != "true") return
        // A long question can push submission below the fold on a phone.
        screen.onNodeWithTag("submit-$id").performScrollTo().assertIsDisplayed().performClick()
        screen.waitUntil(30_000) { screen.onAllNodesWithTag("receipt-$id").fetchSemanticsNodes().isNotEmpty() }
        screen.onNodeWithTag("receipt-$id").assertTextContains(choice, substring = true)
        ui.waitText(reason)
        screen.onNodeWithTag("submit-$id").assertDoesNotExist()
        screen.activityRule.scenario.recreate()
        ui.waitText(reason)
        screen.onNodeWithTag("receipt-$id").assertTextContains(choice, substring = true)
    }
}
