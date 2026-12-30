package dev.learning.agent

import android.os.Bundle
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.AndroidComposeTestRule
import androidx.test.ext.junit.rules.ActivityScenarioRule
import androidx.test.platform.app.InstrumentationRegistry

/** Exercise the current UI using an explicitly supplied isolated test account. */
internal class CurrentUi(val screen: AndroidComposeTestRule<ActivityScenarioRule<MainActivity>, MainActivity>) {
    /** Optional local evidence on the isolated emulator only. Include system bars and the IME. */
    fun captureReview(name:String) {
        val args=InstrumentationRegistry.getArguments()
        if(args.getString("captureReview")!="1")return
        require(screen.activity.packageName=="dev.learning.agent.alanqa13" &&
            args.getString("origin")=="http://127.0.0.1:17613" && args.getString("account")?.startsWith("qa-")==true)
        require(name.matches(Regex("[A-Za-z0-9-]+")))
        screen.waitForIdle()
        android.os.SystemClock.sleep(420)
        val bitmap=checkNotNull(InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot())
        try {
            java.io.File(screen.activity.cacheDir,"review-$name.png").outputStream().use {
                check(bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it))
            }
        } finally {bitmap.recycle()}
    }
    fun waitText(text: String) = screen.waitUntil(60_000) {
        screen.onAllNodes(hasText(text, substring = true)).fetchSemanticsNodes().isNotEmpty()
    }
    fun click(text: String) {
        waitText(text)
        screen.onAllNodes(hasText(text) and hasClickAction()).onLast().performSemanticsAction(SemanticsActions.OnClick)
    }
    fun icon(label: String) {
        screen.waitUntil(30_000) { screen.onAllNodesWithContentDescription(label).fetchSemanticsNodes().isNotEmpty() }
        screen.onNodeWithContentDescription(label).performSemanticsAction(SemanticsActions.OnClick)
    }
    fun back() { screen.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() } }
    fun login(args: Bundle) {
        val origin = requireNotNull(args.getString("origin"))
        val name = requireNotNull(args.getString("account"))
        val session = Classes(InstrumentationRegistry.getInstrumentation().targetContext).rememberedSession()
        if (session != null) {
            check(session.origin == origin.trimEnd('/') && session.account == name) {
                "The device is logged into another account. Use an isolated test profile; personal sessions are not cleared by tests."
            }
        } else {
            waitText("服务地址")
            for ((label, value) in listOf("服务地址" to origin, "账号" to name, "密码" to requireNotNull(args.getString("password")))) {
                screen.onNode(hasText(label) and hasSetTextAction()).performTextReplacement(value)
            }
            click("登录")
        }
        // The brand is already visible while the encrypted session is being
        // restored. Wait for an interactive screen, not its placeholder.
        screen.waitUntil(60_000) {
            screen.onAllNodes(hasText("对话") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()
        }
    }
    fun chat() {
        repeat(4) {
            if (screen.onAllNodes(hasText("对话") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()) {
                click("对话"); return
            }
            back(); screen.waitForIdle()
        }
        error("Primary navigation was not reached")
    }
}
