package dev.learning.agent

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private fun action(anchor: String, name: String) =
    JSONObject().put("guide_run", anchor).put("guide_action", name)

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun GuidedStep(client: Client, guide: JSONObject, text: String, item: JSONObject,
                        open: (JSONObject) -> Unit, ask: StudyQuestion) {
    val id = item.getString("id")
    val anchor = guide.getString("anchor")
    val kind = item.getString("kind")
    val active = guide.optString("status") == "active"
    val attempt = if (kind == "quiz") remember(client, id) { client.studyAttempt(item) } else null
    val answered = attempt?.item?.optJSONObject("answer") != null
    val pending = attempt != null && !answered && !attempt.draft.skipped
    var opened by remember(id) { mutableIntStateOf(0) }
    val reading = kind == "worked" && maxOf(opened, item.optJSONObject("answer")?.optInt("revealed") ?: 0) <
        item.getJSONObject("product").getJSONArray("steps").length()
    val location = item.getJSONObject("source")
    val available = !location.optBoolean("unavailable") && !location.optBoolean("changed")
    val ready = client.canAskStudy && attempt?.submitting != true && attempt?.conflict == null
    val basis = if (guide.optString("basis") == "general") " · 通用基础" else ""
    val note = when (guide.optString("status")) {
        "advanced" -> " · 已接着学"
        "closed" -> " · 本轮已结束"
        "expired" -> " · 本轮已到期"
        else -> ""
    }
    fun send(op: String, prompt: String) = ask(prompt, action(anchor, op))
    Column(Modifier.fillMaxWidth().testTag("guide-step"), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(guide.getString("course") + " · 第 " + guide.getInt("step") + " 步" + basis + note,
            color = CalmBlue, fontWeight = FontWeight.Medium, fontSize = 14.sp)
        val intro = guide.optionalText("intro") ?: text
        if (intro.isNotBlank()) SelectionContainer { LearningText(intro) }
        guide.optJSONObject("support")?.let { StudyLocation(it, open) }
        key(id) {
            StudySheet(client, item, open, ask = { question, data ->
                if (active && kind != "graph") send("test", question) else ask(question, data)
            }, changed = {
                if (kind == "worked") opened = it.optJSONObject("answer")?.optInt("revealed") ?: 0
            })
        }
        if (active) FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            if (!pending && !reading && available) Button(enabled = ready,
                colors = ButtonDefaults.buttonColors(containerColor = CalmBlue),
                contentPadding = PaddingValues(horizontal = 15.dp, vertical = 10.dp),
                onClick = { send("next", if (answered) "按我的作答继续" else "接着上次复习") }) {
                Text(if (answered) "按作答继续" else "接着学")
            }
            if (available && kind in setOf("layers", "contrast")) {
                TextButton(enabled = ready, onClick = { send("worked", "来道例题") }) { Text("看一道例题", color = CalmBlue) }
            }
            if (available && kind != "graph") TextButton(enabled = ready, onClick = { send("explain", "这一步换个角度讲，先不出新题") }) {
                Text(if (pending) "先讲一讲" else "换个角度讲", color = CalmBlue)
            }
            TextButton(enabled = client.canAskStudy, onClick = { send("close", "结束这轮复习，保留记录") }) {
                Text("结束这轮", color = CalmMuted)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun GuideUpload(client: Client, prompt: JSONObject, ask: StudyQuestion) {
    val anchor = prompt.getString("anchor")
    val course = prompt.getString("course")
    val courseId = prompt.getString("course_id")
    val resolver = LocalContext.current.contentResolver
    var upload by rememberSaveable(anchor) { mutableStateOf("") }
    var requested by rememberSaveable(anchor) { mutableStateOf(false) }
    val task = client.fileUploads.firstOrNull { it.id == upload }
    val saved = client.files.firstOrNull { it.id == upload && it.courseId == courseId }
    val uploading = task != null && task.state != FileUploadState.FAILED
    val enabled = client.canAskStudy && !uploading
    val check = saved != null || prompt.optString("status") in listOf("pending", "ready")
    fun resume() {
        val hint = action(anchor, "material")
        if (saved != null) hint.put("guide_asset", saved.id)
        ask("按《" + course + "》的课件继续复习", hint)
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null && client.canAskStudy) {
            if (task?.state == FileUploadState.FAILED) client.dismissFileUpload(task.id)
            upload = client.uploadStudyFile(resolver, uri, courseId).orEmpty()
            requested = upload.isNotEmpty()
        }
    }
    LaunchedEffect(upload, saved?.id, requested) {
        if (requested && saved != null) {
            requested = false
            if (client.canAskStudy) resume()
        }
    }
    Column(Modifier.fillMaxWidth().testTag("guide-upload")) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            Button(enabled = enabled,
                colors = ButtonDefaults.buttonColors(containerColor = CalmBlue),
                onClick = { picker.launch(arrayOf("*/*")) }) {
                Text(when {
                    uploading -> "正在上传课件…"
                    check || task?.state == FileUploadState.FAILED -> "换一份课件"
                    else -> "上传课件并继续"
                })
            }
            if (task?.state == FileUploadState.FAILED) {
                TextButton(enabled = enabled, onClick = {
                    requested = true
                    client.retryFile(resolver, task.id)
                }) { Text("重试上传", color = CalmBlue) }
            } else TextButton(enabled = enabled, onClick = { resume() }) {
                Text(if (check) "继续复习" else "已传到课程，继续", color = CalmBlue)
            }
        }
        task?.error?.let { Text(it, color = MaterialTheme.colorScheme.error, fontSize = 13.sp) }
    }
}

@Composable
internal fun GuideChoices(client: Client, data: JSONObject, ask: StudyQuestion) {
    data.optJSONObject("guide_material")?.let { prompt ->
        key(prompt.getString("anchor")) { GuideUpload(client, prompt, ask) }
    }
    data.optionalText("guide_retry")?.let { run ->
        data.optJSONObject("guide_recall")?.let { edge ->
            var revealed by remember(run) { mutableStateOf(false) }
            Surface(color = CalmBlue.copy(alpha = 0.045f), shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().padding(top = 10.dp)) {
                Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
                    Text("先回想原图这条关系 · 不计分", color = CalmMuted, fontSize = 13.sp)
                    Text(edge.getString("start") + "  →  " + edge.getString("relation") + "  →  ？",
                        modifier = Modifier.padding(top = 6.dp), lineHeight = 23.sp)
                    TextButton(onClick = { revealed = !revealed }) {
                        Text(if (revealed) "重新遮住" else "揭开结果", color = CalmBlue)
                    }
                    if (revealed) Text(edge.getString("end"), fontWeight = FontWeight.SemiBold, color = CalmBlue)
                }
            }
        }
        TextButton(enabled = client.canAskStudy,
            onClick = { ask("只重试刚才这一步", action(run, "retry")) }) {
            Text("只重试这一步", color = CalmBlue)
        }
    }
    data.optJSONArray("guide_options")?.objects()?.forEach { option ->
        val course = option.getString("course")
        OutlinedButton(modifier = Modifier.fillMaxWidth(), enabled = client.canAskStudy, onClick = {
            ask("接着复习" + course, action(option.getString("anchor"), "next"))
        }) {
            Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.Start) {
                Text(course + " · 第 " + option.getInt("step") + " 步", color = CalmBlue)
                Text(option.getString("goal"), color = CalmMuted, fontSize = 13.sp)
            }
        }
    }
}
