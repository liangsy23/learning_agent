package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import org.json.JSONObject
import java.io.IOException
import java.util.UUID

private suspend fun Client.readPractice(path: String): JSONObject {
    repeat(2) { attempt ->
        try {
            return apiCall(path) as JSONObject
        } catch (e: IOException) {
            if (e is ApiRequestRejected || e is SessionRejected) throw e
            delay(400L * (attempt + 1))
        }
    }
    return apiCall(path) as JSONObject
}

/** A course exercise uses its own conversation. Opening it never selects the main chat. */
@Composable
internal fun FollowupPractice(client: Client, recommendation: String, conversation: String,
                             initialRun: String, back: () -> Unit, recordingStatus: @Composable () -> Unit, openStudy:(JSONObject)->Unit, ask:(String)->Unit) {
    var messages by remember(conversation) { mutableStateOf(emptyList<ChatMessage>()) }
    var runId by rememberSaveable(conversation) { mutableStateOf(initialRun) }
    var pending by rememberSaveable(conversation) { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var retryStart by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf("") }
    var courseId by remember(recommendation){mutableStateOf<String?>(null)}
    val products = messages.flatMap { it.data.optJSONArray("products")?.objects().orEmpty() }
    val cards = products.mapNotNull { it.optJSONObject("mastery_question") }
    // DeepTutor may attach its next question to the grade in the same reply.
    // This single review ends with the feedback for the student's own answer.
    val graded = products.asReversed().firstNotNullOfOrNull { it.optJSONObject("mastery_grade")?.optionalText("question_id") }
    val card = cards.lastOrNull { it.optString("question_id") == graded } ?: cards.lastOrNull()
    val feedback=products.asReversed().firstNotNullOfOrNull{product->
        product.optJSONObject("mastery_grade")?.takeIf{it.optString("question_id")==card?.optString("question_id")}
    }

    LaunchedEffect(recommendation){
        try { courseId=(client.apiCall("advice/recommendations/$recommendation") as? JSONObject)
            ?.optJSONObject("source")?.optionalText("course_id") }
        catch(e:CancellationException){throw e}
        catch(_:Exception){}
    }
    LaunchedEffect(conversation, reload) {
        busy = true
        error = ""
        try {
            if (retryStart) {
                val result = client.apiCall("advice/recommendations/$recommendation/start", "POST", JSONObject()) as JSONObject
                check(result.getString("conversation_id") == conversation) { "练习已更新，请返回跟进重新打开。" }
                runId = result.getString("run_id")
                retryStart = false
            }
            pending?.let { request ->
                val result = client.apiCall("agent/conversations/$conversation/turns", "POST", JSONObject(request)) as JSONObject
                runId = result.getString("id")
                pending = null
            }
            while (true) {
                val detail = client.readPractice("agent/conversations/$conversation")
                messages = detail.getJSONArray("messages").objects().map(ChatMessage::from)
                val active = detail.optJSONObject("active_run")
                if (active == null) {
                    val run = if (runId.isNotEmpty()) client.readPractice("agent/runs/$runId") else null
                    if (run != null && run.optString("state") in listOf("failed", "interrupted", "cancelled")) {
                        error = run.optionalText("error") ?: "这次练习未完成，请重试。"
                    } else if (messages.none { message -> message.data.optJSONArray("products")?.objects().orEmpty().any { it.has("mastery_question") } }) {
                        error = "这次没有生成题目，请重试。"
                    }
                    break
                }
                if (active.optString("state") == "waiting_input") {
                    error = "练习需要补充说明，请从对话记录打开这次练习。"
                    break
                }
                delay(900)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (e is ApiRequestRejected) pending = null
            error = when {
                e is IOException && e !is ApiRequestRejected && e !is SessionRejected -> "连接暂时中断，点重试可以接着练。"
                else -> e.localizedMessage ?: "练习暂时无法读取，请重试。"
            }
        } finally {
            busy = false
        }
    }

    Column(Modifier.fillMaxSize()) {
        CalmHeader("复习练习", back)
        recordingStatus()
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding().padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)) {
            if (card != null) MasteryCard(card, messages, busy || pending != null || initialRun.isEmpty(), showSubmission = true, voiceClient=client) { answer, payload ->
                busy = true
                pending = payload.put("text", answer).put("id", UUID.randomUUID().toString()).toString()
                reload++
            }
            if(card!=null&&feedback!=null&&feedback.optBoolean("final",true)){
                val prompt=card.optString("prompt")
                val text=prompt+"\\n\\n我的作答："+feedback.optString("learner_answer")+"\\n\\n批改："+feedback.optString("feedback")
                TextButton(onClick={ask(("请接着讲这道题：\\n"+text).take(8000))}){Text("带着这题问阿蓝")}
                TextButton(onClick={openStudy(JSONObject().put("note_id","new").put("draft_title","练习复盘")
                    .put("course_id",courseId).put("draft_content",(text+"\\n\\n"+feedback.optString("explanation")).take(64000)))}){Text("补入笔记")}
            }
            if (busy) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
                Text(if (card == null) "正在准备练习…" else "正在批改…", color = CalmMuted)
            }
            if (error.isNotBlank()) {
                Text(error, color = MaterialTheme.colorScheme.error)
                TextButton(onClick = {
                    retryStart = initialRun.isNotEmpty() && card == null && pending == null
                    reload++
                }) { Text("重试") }
            }
        }
    }
}
