package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Runs after the QA17 web submission. Draft-only assertions never press send. */
class MethodDraft17Test {
    @get:Rule val screen=createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)

    @Test fun reviewWithoutSendingOrCopyingInk(){
        val args=InstrumentationRegistry.getArguments()
        check(args.getString("origin")?.trimEnd('/')=="http://127.0.0.1:17613")
        ui.login(args);ui.chat()
        val client=screen.runOnIdle{ViewModelProvider(screen.activity)[Client::class.java]}
        screen.waitUntil(20_000){screen.runOnIdle{client.chatLoaded && client.conversationId.isNotBlank()}}
        val initial=screen.runOnIdle{client.messages.map{it.id}}
        screen.runOnIdle{check(client.chatDraft.isBlank() && client.chatAttachmentIds.isEmpty())}
        for(single in listOf(true,false)){
            if(screen.onAllNodesWithContentDescription("更多").fetchSemanticsNodes().isNotEmpty())ui.icon("更多")
            else ui.icon("账号和设置")
            ui.click("自测记录")
            ui.click("双端手写 QA17")
            ui.waitText("得分 0 / 7")
            if(single)screen.onAllNodes(hasText("只问这一题") and hasClickAction()).onLast()
                .performSemanticsAction(SemanticsActions.OnClick)
            else ui.click("带着试卷问阿蓝")
            ui.waitText("见原卷手写步骤，待复核")
            screen.runOnIdle{
                val value=client.chatDraft
                check(value.contains("负载 25 Ω") && value.contains("手写稿待复核"))
                check(value.contains("画入射脉冲")== !single)
                check(!value.contains("未作答")&&!value.contains("strokes")&&!value.contains("data:image"))
                check("见原卷手写步骤，待复核".toRegex().findAll(value).count()==if(single)1 else 2)
                check(client.messages.map{it.id}==initial && client.chatAttachmentIds.isEmpty() && !client.chatBusy)
                client.chatDraft=""
            }
            screen.waitForIdle()
        }
    }
}
