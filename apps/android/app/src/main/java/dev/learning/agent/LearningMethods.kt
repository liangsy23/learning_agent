package dev.learning.agent

import java.util.UUID

// A single list drives both the picker and the outgoing turn. Exams never submit a chat turn.
internal enum class LearningMode(val label: String, val capability: String, val method: String? = null) {
    Auto("自动选择", "chat"),
    Visual("交互可视化", "visualize", "visual"),
    Research("深度研究", "deep_research", "research"),
    Exam("模拟考试", ""),
    Socratic("苏格拉底式引导", "chat", "socratic"),
    Feynman("费曼学习", "chat", "feynman"),
    Solve("深入解题", "deep_solve"),
    Guide("引导学习", "mastery_path"),
    Practice("练习", "deep_question");

    val teaching: Boolean get() = this == Socratic || this == Feynman
    val engine: String get() = when (capability) {
        "" -> error("Exams use the timed exam workflow")
        "chat" -> "qwenpaw"
        else -> "deeptutor"
    }

    fun inputError(researchActive: Boolean, imageOnlySelection: Boolean, quoted: Boolean): String? = when {
        this == Exam -> "请进入模拟考试设置考查内容和时长。"
        engine != "deeptutor" -> null
        researchActive -> "后台研究还在进行。请切回普通对话，或等研究结束后再使用这项工具。"
        imageOnlySelection -> "这项工具无法读取纯图片选区。请切回普通对话，或重新选取文字。"
        this == Research && quoted -> "研究提纲无法使用消息引用。请切回普通对话，或将要研究的文字写入问题并移除引用。"
        else -> null
    }
}

internal data class TeachingSession(
    val kind: String, val id: String = UUID.randomUUID().toString(),
    val step: Int = 0, val first: String = "", val latest: String = "",
) {
    // Only advance on an accepted turn or a canonical server message, never on an optimistic send.
    fun recorded(sessionId: String, round: Int, text: String): TeachingSession {
        if (sessionId != id || round <= step) return this
        return copy(step = round, first = if (round == 1) text else first, latest = text)
    }
}
