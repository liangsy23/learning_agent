package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONArray
import org.json.JSONObject

@Composable
internal fun AgentClarification(client: Client) {
    val waiting = client.activeAgentRun?.optJSONObject("waiting") ?: return
    val questions = waiting.optJSONArray("questions")?.objects().orEmpty()
    val values = remember(client.activeAgentRun?.optString("id")) { mutableStateMapOf<String, String>() }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        questions.forEach { question ->
            val id = question.getString("id")
            LearningText(question.optString("prompt"))
            question.optJSONArray("options")?.objects()?.forEach { option ->
                val label = option.optString("label")
                OutlinedButton(onClick = {
                    values[id] = if (question.optBoolean("multi_select")) {
                        val old = values[id].orEmpty().split("；").filter(String::isNotBlank)
                        (if (label in old) old - label else old + label).joinToString("；")
                    } else label
                }, enabled = !client.chatSubmitting, modifier = Modifier.fillMaxWidth()) { Text(label) }
            }
            OutlinedTextField(values[id].orEmpty(), { values[id] = it }, placeholder = { Text("也可以直接写…") },
                enabled = !client.chatSubmitting, modifier = Modifier.fillMaxWidth())
        }
        if (questions.isEmpty()) LearningText(waiting.optString("text"))
        Button(onClick = {
            val answers = JSONArray()
            questions.forEach { q -> answers.put(JSONObject().put("questionId", q.getString("id")).put("text", values[q.getString("id")])) }
            val text = questions.joinToString("\n") { "${it.optString("header", it.optString("prompt"))}：${values[it.getString("id")]}" }
            client.replyAgent(text, answers)
        }, enabled = questions.isNotEmpty() && questions.all { !values[it.getString("id")].isNullOrBlank() } && !client.chatSubmitting) { Text("继续") }
        Text("也可以在下方直接回复。", color = CalmMuted)
    }
}

@Composable
internal fun AgentMasteryCard(client: Client, card: JSONObject) {
    val id = card.getString("question_id")
    val products = client.messages.flatMap { it.data.optJSONArray("products")?.objects().orEmpty() }
    val grade = products.mapNotNull { it.optJSONObject("mastery_grade") }.lastOrNull { it.optString("question_id") == id }
    val skipped = client.messages.any { it.data.optJSONObject("completed_skip")?.optString("question_id") == id } || products.any { it.optJSONObject("mastery_closed")?.optString("question_id") == id }
    val closed = skipped || grade != null && grade.optBoolean("final", true)
    val disabled = client.chatBusy || client.chatWaiting || client.chatSubmitting || client.chatNeedsRefresh
    val answers = remember(id) { mutableStateMapOf<String, String>() }
    val parts = card.optJSONArray("questions")?.objects()?.takeIf { it.isNotEmpty() } ?: listOf(card)
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        card.optJSONObject("objective")?.optString("name")?.takeIf(String::isNotBlank)?.let { Text(it, color = CalmMuted) }
        if (parts.size > 1) LearningText(card.optString("prompt"))
        parts.forEach { part ->
            val key = part.getString("question_id")
            LearningText(part.getString("prompt"))
            part.optJSONArray("options")?.objects()?.forEach { option ->
                val label = option.optString("label")
                OutlinedButton(onClick = { answers[key] = label }, enabled = !disabled && !closed,
                    colors = ButtonDefaults.outlinedButtonColors(containerColor = if (answers[key] == label) CalmBlue.copy(alpha = .1f) else androidx.compose.ui.graphics.Color.Transparent),
                    modifier = Modifier.fillMaxWidth()) { LearningText("$label　${option.optString("body")}") }
            }
            if (!closed) OutlinedTextField(answers[key].orEmpty(), { answers[key] = it }, placeholder = { Text("写下答案或思路…") },
                enabled = !disabled, modifier = Modifier.fillMaxWidth())
        }
        grade?.let { result ->
            Text(if (!result.optBoolean("final", true)) "还需要补充" else if (result.isNull("is_correct")) "本题反馈" else if (result.optBoolean("is_correct")) "回答正确" else "再看一下这一步")
            val feedback = result.optString("feedback").ifBlank { result.optString("explanation") }
            if (feedback.isNotBlank()) LearningText(feedback)
            result.optString("correct_body").takeIf(String::isNotBlank)?.let { LearningText("参考答案：${result.optString("correct_label")} $it") }
        }
        if (!closed) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val text = parts.joinToString("\n") { answers[it.getString("question_id")].orEmpty() }
                val answer = JSONObject().put("question_id", id).put("text", text)
                if (parts.size > 1) answer.put("answers", JSONObject().apply { answers.forEach { (k, v) -> put(k, v) } })
                client.chatDraft = text
                client.ask(JSONObject().put("engine", "deeptutor").put("capability", "mastery_path").put("mastery_answer", answer))
            }, enabled = !disabled && parts.all { !answers[it.getString("question_id")].isNullOrBlank() }) { Text("提交答案") }
            TextButton(onClick = {
                client.chatDraft = "跳过这题"
                client.ask(JSONObject().put("engine", "deeptutor").put("capability", "mastery_path").put("mastery_skip", JSONObject().put("question_id", id)))
            }, enabled = !disabled) { Text("跳过这题") }
        } else if (skipped) Text("本题已跳过", color = CalmMuted)
    }
}
