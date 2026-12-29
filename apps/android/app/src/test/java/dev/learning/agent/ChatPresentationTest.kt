package dev.learning.agent

import org.junit.Assert.assertEquals
import org.junit.Test

class ChatPresentationTest {
    @Test fun failureNoticesKeepActionableTextWithoutDebugDetails() {
        val safe="这段对话还有正在处理的事项，请继续或结束后再发送"
        assertEquals(safe,displayChatNotice(safe))
        for(value in listOf("服务中断 provider_error: trace", "校验失败 {\"run_id\":\"private\"}",
            "连接错误 https://invalid.example", "Failed to connect to host", "JSONException: invalid")) {
            assertEquals("请求未完成，请检查网络或稍后重试。",displayChatNotice(value))
        }
    }

    @Test fun incompleteMathWaitsForMatchingDelimiter() {
        assertEquals("若 …", stableChatMath("若\$x>0"))
        assertEquals("若\$x>0\$，则 …", stableChatMath("若\$x>0\$，则\\[x=3"))
        assertEquals("若\\(x=3\\)，则\\[x>0\\]", stableChatMath("若\\(x=3\\)，则\\[x>0\\]"))
        assertEquals("价格\\\$3 和 …", stableChatMath("价格\\\$3 和\$\$x"))
        val code = "```shell\necho \$user\n```"
        assertEquals(code,stableChatMath(code))
    }

    @Test fun wideTableKeepsEscapesAndInlineCode() {
        val table = parseMarkdownTable(listOf("|1|2|3|4|5|6|7|8|","|---|---|---|---|---|---|---|---|","|甲\\|乙|`a|b`|3|4|5|6|7|8|"))!!
        assertEquals(8,table.alignment.size)
        assertEquals("甲|乙",table.rows[1][0])
        assertEquals("`a|b`",table.rows[1][1])
        assertEquals("8",table.rows[1][7])
    }
}
