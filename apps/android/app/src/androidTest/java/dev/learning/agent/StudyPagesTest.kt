package dev.learning.agent

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Point the isolated QA account at the web conversation that found the lecture. */
class StudyPagesTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun readAndUseWebResult() {
        val args = InstrumentationRegistry.getArguments()
        val ui = CurrentUi(screen)
        ui.login(args)
        ui.chat()
        val action = args.getString("action")
        if (action == "relations") {
            ui.waitText("结束这轮")
            screen.onNodeWithTag("chat-messages").performScrollToNode(hasTestTag("open-map"))
            screen.onNodeWithTag("open-map").performScrollTo().performClick()
            val edge = requireNotNull(args.getString("edge")).toInt()
            val label = requireNotNull(args.getString("node"))
            ui.waitText("点一条关系")
            screen.onNodeWithTag("map-concepts").performClick()
            screen.onNode(hasText(label) and hasAnyAncestor(isPopup())).performScrollTo().performClick()
            ui.waitText("回到全图")
            val branch = screen.onNodeWithTag("map-edge-$edge")
            branch.performScrollTo().assertIsDisplayed().assertTextContains(label, substring = true)
            args.getString("grade")?.let { branch.assertTextContains(it, substring = true) }
            branch.performClick()
            ui.waitText("考我这条")
            screen.onNodeWithTag("map-edge-$edge").assertDoesNotExist()
            return
        }
        if (action == "reference") ui.click("本次参考 · 查看原文或接着练")
        val title = requireNotNull(args.getString("filename"))
        val page = requireNotNull(args.getString("page"))
        ui.waitText(title)
        screen.onNodeWithTag("open-found-page").assertTextContains("第 $page 页", substring = true)
        for (skill in listOf("layers", "worked", "quiz", "graph")) {
            screen.onNodeWithTag("page-action-$skill").performScrollTo().assertIsEnabled().assertIsDisplayed()
        }
        if (action == null || action == "reference") return
        if (action == "read") {
            screen.onNodeWithTag("open-found-page").performScrollTo().performClick()
            ui.waitText(requireNotNull(args.getString("readerText")))
            return
        }
        require(action in setOf("layers", "worked", "quiz", "graph"))
        screen.onNodeWithTag("page-action-$action").performScrollTo().performClick()
        screen.waitUntil(120_000) {
            screen.onAllNodesWithTag("guide-step").fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithTag("guide-step").assertExists()
    }
}
