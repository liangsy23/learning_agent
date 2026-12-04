package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import androidx.compose.ui.text.AnnotatedString
import org.junit.Rule
import org.junit.Test

class StudyChatTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    @Test fun continueWebConversation() {
        val args = InstrumentationRegistry.getArguments(); val ui = CurrentUi(screen)
        ui.login(args); ui.chat(); ui.waitText(requireNotNull(args.getString("history")))
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction()).performTextReplacement("我标记过哪些疑问？")
        ui.icon("发送"); ui.waitText(requireNotNull(args.getString("reply")))
        screen.onNode(hasContentDescription("向阿蓝提问") and hasSetTextAction())
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString("")))
    }
}
