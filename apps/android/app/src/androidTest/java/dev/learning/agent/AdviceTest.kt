package dev.learning.agent

import android.app.Notification
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class AdviceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test
    fun receiveOpenAndIgnoreAdvice() {
        val args = InstrumentationRegistry.getArguments()
        for ((label, key) in listOf("服务地址" to "origin", "账号" to "account", "密码" to "password")) {
            screen
                .onNode(hasText(label) and hasSetTextAction())
                .performTextReplacement(args.getString(key)!!)
        }
        screen.onNodeWithText("登录").performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(30000) {
            screen.onAllNodes(hasText("学习建议") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        val classes = Classes(InstrumentationRegistry.getInstrumentation().targetContext)
        val tag = args.getString("message") + ":1"
        ClassSync(classes).syncAdvice()
        ClassSync(classes).syncAdvice()
        val notification =
            classes.manager.activeNotifications.single { it.tag == tag && it.id == 4 }.notification
        assertEquals("查看课前预习建议", notification.extras.getCharSequence(Notification.EXTRA_TEXT))
        notification.contentIntent.send()
        screen.waitUntil(30000) {
            screen.onAllNodes(hasText("忽略") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        screen.onNodeWithText("忽略").performSemanticsAction(SemanticsActions.OnClick)
        screen.waitUntil(30000) {
            screen.onAllNodes(hasText("已忽略")).fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(0, classes.manager.activeNotifications.count { it.tag == tag })
    }
}
