package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONArray
import org.json.JSONObject

@Composable
internal fun AgentClarification(client: Client) {
    val run = client.activeAgentRun ?: return
    ClarificationFields(run, client.chatSubmitting, separate = false, client::replyAgent)
}

@Composable
internal fun ClarificationFields(
    run: JSONObject, busy: Boolean, separate: Boolean, submit: (String, JSONArray) -> Unit,
) {
    val waiting = run.optJSONObject("waiting") ?: return
    val questions = waiting.optJSONArray("questions")?.objects().orEmpty()
    val values = remember(run.optString("id"), waiting.toString()) { mutableStateMapOf<String, String>() }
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
                }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text(label) }
            }
            OutlinedTextField(values[id].orEmpty(), { values[id] = it }, placeholder = { Text("也可以直接写…") },
                enabled = !busy, modifier = Modifier.fillMaxWidth())
        }
        if (questions.isEmpty()) {
            LearningText(waiting.optString("text"))
            if (separate) OutlinedTextField(values["reply"].orEmpty(), { values["reply"] = it.take(16000) },
                label = { Text("补充研究范围") }, enabled = !busy, modifier = Modifier.fillMaxWidth())
        }
        Button(onClick = {
            val answers = JSONArray()
            questions.forEach { q -> answers.put(JSONObject().put("questionId", q.getString("id")).put("text", values[q.getString("id")])) }
            val text = questions.joinToString("\n") { "${it.optString("header", it.optString("prompt"))}：${values[it.getString("id")]}" }
            submit(if (questions.isEmpty()) values["reply"].orEmpty() else text, answers)
        }, enabled = !busy && (if (questions.isEmpty()) separate && !values["reply"].isNullOrBlank()
            else questions.all { !values[it.getString("id")].isNullOrBlank() })) { Text("继续") }
        if (!separate) Text("也可以在下方直接回复。", color = CalmMuted)
    }
}

@Composable
internal fun AgentMasteryCard(client: Client, card: JSONObject) {
    MasteryCard(
        card, client.messages,
        disabled = client.chatBusy || client.chatWaiting || client.chatSubmitting || client.chatNeedsRefresh,
    ) { text, payload ->
        client.ask(payload, utterance = text)
    }
}

@Composable
internal fun MasteryCard(card: JSONObject, messages: List<ChatMessage>, disabled: Boolean, showSubmission: Boolean = false,
                        voiceClient: Client? = null,
                        submit: (String, JSONObject) -> Unit) {
    val id = card.getString("question_id")
    val products = messages.flatMap { it.data.optJSONArray("products")?.objects().orEmpty() }
    val grade = products.mapNotNull { it.optJSONObject("mastery_grade") }.lastOrNull { it.optString("question_id") == id }
    val skipped = messages.any { it.data.optJSONObject("completed_skip")?.optString("question_id") == id } || products.any { it.optJSONObject("mastery_closed")?.optString("question_id") == id }
    val closed = skipped || grade != null && grade.optBoolean("final", true)
    val answers = remember(id) { mutableStateMapOf<String, String>() }
    val parts = card.optJSONArray("questions")?.objects()?.takeIf { it.isNotEmpty() } ?: listOf(card)
    var listeningTo by remember(id) { mutableStateOf<String?>(null) }
    var readFeedback by rememberSaveable(id) { mutableStateOf(false) }
    fun sendAnswers() {
        val text = parts.joinToString("\n") { answers[it.getString("question_id")].orEmpty() }
        val answer = JSONObject().put("question_id", id).put("text", text)
        if (parts.size > 1) answer.put("answers", JSONObject().apply { answers.forEach { (k,v) -> put(k,v) } })
        submit(text, JSONObject().put("engine","deeptutor").put("capability","mastery_path").put("mastery_answer",answer))
    }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        card.optJSONObject("objective")?.optString("name")?.takeIf(String::isNotBlank)?.let { Text(it, color = CalmMuted) }
        if (parts.size > 1) LearningText(card.optString("prompt"))
        parts.forEach { part ->
            val key = part.getString("question_id")
            LearningText(part.getString("prompt"))
            if (voiceClient!=null && !closed) {
                val capture by Recorder.captureState.collectAsState()
                TextButton(enabled=!disabled && capture.phase==CapturePhase.IDLE, onClick={ listeningTo=key }) { Text("听题作答") }
                if (listeningTo==key) {
                    val spoken = buildList {
                        if(parts.size>1) add(card.optString("prompt"))
                        add(part.getString("prompt"))
                        part.optJSONArray("options")?.objects()?.forEach { add(it.optString("label")+"，"+it.optString("body")) }
                    }.joinToString("。").replace("kΩ","千欧").replace("Ω","欧姆").replace("nF","纳法").replace("μF","微法")
                    val complete = parts.all { q -> q.getString("question_id")==key || !answers[q.getString("question_id")].isNullOrBlank() }
                    SpeechPractice(voiceClient,{listeningTo=null},prompt=spoken,
                        submitLabel=if(complete) "提交答案" else "填入这题",canSubmit=!disabled) { reviewed ->
                        answers[key]=reviewed
                        if(complete) { readFeedback=true; sendAnswers() }
                    }
                }
            }
            part.optJSONArray("options")?.objects()?.forEach { option ->
                val label = option.optString("label")
                OutlinedButton(onClick = { answers[key] = label }, enabled = !disabled && !closed,
                    colors = ButtonDefaults.outlinedButtonColors(containerColor = if (answers[key] == label) CalmBlue.copy(alpha = .1f) else androidx.compose.ui.graphics.Color.Transparent),
                    modifier = Modifier.fillMaxWidth()) { LearningText("$label　${option.optString("body")}") }
            }
            if (!closed) OutlinedTextField(answers[key].orEmpty(), { answers[key] = it }, placeholder = { Text("写下答案或思路…") },
                enabled = !disabled, modifier = Modifier.fillMaxWidth())
        }
        if (showSubmission && grade != null) {
            messages.mapNotNull { it.data.optJSONObject("mastery_answer") }
                .lastOrNull { it.optString("question_id") == id }
                ?.optionalText("text")?.let { answer ->
                    Text("我的作答", color = CalmMuted)
                    LearningText(answer)
                }
        }
        grade?.let { result ->
            Text(if (!result.optBoolean("final", true)) "还需要补充" else if (result.isNull("is_correct")) "本题反馈" else if (result.optBoolean("is_correct")) "回答正确" else "再看一下这一步")
            val feedback = result.optString("feedback").ifBlank { result.optString("explanation") }
            if (feedback.isNotBlank()) LearningText(feedback)
            if(voiceClient!=null && readFeedback && feedback.isNotBlank()) {
                val capture by Recorder.captureState.collectAsState()
                if(capture.phase==CapturePhase.IDLE) ReadAloud(feedback) { readFeedback=false }
                else LaunchedEffect(Unit) { readFeedback=false }
            }
            result.optString("correct_body").takeIf(String::isNotBlank)?.let { LearningText("参考答案：${result.optString("correct_label")} $it") }
        }
        if (!closed) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = ::sendAnswers, enabled = !disabled && parts.all { !answers[it.getString("question_id")].isNullOrBlank() }) { Text("提交答案") }
            TextButton(onClick = {
                submit("跳过这题", JSONObject().put("engine", "deeptutor").put("capability", "mastery_path").put("mastery_skip", JSONObject().put("question_id", id)))
            }, enabled = !disabled) { Text("跳过这题") }
        } else if (skipped) Text("本题已跳过", color = CalmMuted)
    }
}
