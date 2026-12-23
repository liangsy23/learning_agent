package dev.learning.agent

import android.media.MediaPlayer
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

data class Citation(
    val recording: String,
    val milliseconds: Long,
    val course: String,
    val quote: String,
    val material: String?,
    val chapter: String,
)

data class CoEditItem(
    val kind: String,
    val title: String,
    val preview: String,
    val lineCount: Int,
)

data class ChatMessage(
    val role: String,
    val text: String,
    val citations: List<Citation> = emptyList(),
    val steps: List<String> = emptyList(),
    val receipts: List<CoEditItem> = emptyList(),
    val id: String = UUID.randomUUID().toString(),
    val runId: String = "",
    val ordinal: Long = 0,
    val data: JSONObject = JSONObject(),
) {
    companion object {
        fun from(row: JSONObject): ChatMessage {
            val refs = row.optJSONArray("sources")
            val stepArr = row.optJSONArray("steps")
            val recArr = row.optJSONArray("receipts") ?: row.optJSONObject("data")?.optJSONArray("receipts")
            return ChatMessage(
                role = row.getString("role"),
                text = row.getString("text"),
                id = row.optString("id", UUID.randomUUID().toString()),
                runId = if (row.isNull("run_id")) "" else row.getString("run_id"),
                ordinal = row.optLong("ordinal"),
                data = row.optJSONObject("data") ?: JSONObject(),
                citations = if (refs == null) emptyList() else List(refs.length()) { i ->
                    val ref = refs.getJSONObject(i)
                    Citation(
                        ref.getString("recording_id"),
                        ref.getLong("start_ms"),
                        ref.getString("course"),
                        ref.getString("quote"),
                        if (ref.isNull("material_id")) null else ref.getString("material_id"),
                        ref.optString("chapter"),
                    )
                },
                steps = if (stepArr == null) emptyList() else List(stepArr.length()) { i ->
                    stepArr.getJSONObject(i).optString("label")
                }.filter { it.isNotBlank() },
                receipts = if (recArr == null) emptyList() else List(recArr.length()) { i ->
                    val rc = recArr.getJSONObject(i)
                    CoEditItem(
                        kind = rc.optString("kind"),
                        title = rc.optString("title"),
                        preview = rc.optString("preview"),
                        lineCount = rc.optInt("line_count", 1),
                    )
                },
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun StudyChat(
    client: Client,
    openWorkspace: (JSONObject) -> Unit,
    openAdviceTab: () -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    var playbackNotice by remember { mutableStateOf("") }
    var quizSheetOpen by remember { mutableStateOf(false) }
    var quizData by remember { mutableStateOf<JSONObject?>(null) }
    var quizBusy by remember { mutableStateOf(false) }
    var quizError by remember { mutableStateOf("") }
    var noteSavedNotice by remember { mutableStateOf("") }

    DisposableEffect(player) {
        val active = player
        onDispose { active?.release() }
    }
    val list = rememberLazyListState()
    val partialVisible = client.partial.isNotEmpty() || client.chatBusy
    LaunchedEffect(client.messages.size, client.partial, client.liveToolLabel) {
        val count = client.messages.size + if (partialVisible) 1 else 0
        if (count != 0) runCatching { list.scrollToItem(count) }
    }

    val latestCitationSource = remember(client.messages, client.advice) {
        val fromAdvice = client.advice.firstOrNull { it.optString("state") == "published" }?.optJSONObject("citation")
        if (fromAdvice != null) {
            JSONObject().apply {
                put("recording_id", fromAdvice.optString("recording_id"))
                put("segment", fromAdvice.optInt("segment", 0))
                if (!fromAdvice.isNull("material_id")) put("asset_id", fromAdvice.optString("material_id"))
            }
        } else {
            val cite = client.messages.asReversed().firstOrNull { it.citations.isNotEmpty() }?.citations?.firstOrNull()
            cite?.let {
                JSONObject().apply {
                    put("recording_id", it.recording)
                    put("segment", 0)
                    if (it.material != null) put("asset_id", it.material)
                }
            }
        }
    }

    fun launchOneMinuteQuiz() {
        val src = latestCitationSource
        if (src == null) {
            client.chatDraft = "根据我最近一节课的内容考我一道易错单选"
            return
        }
        quizSheetOpen = true
        quizBusy = true
        quizError = ""
        noteSavedNotice = ""
        scope.launch {
            try {
                quizData = client.workspace(
                    "activities",
                    "POST",
                    JSONObject()
                        .put("id", UUID.randomUUID().toString())
                        .put("kind", "quiz")
                        .put("source", src),
                ) as JSONObject
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                quizError = e.message ?: "暂时无法生成随堂自测"
            } finally {
                quizBusy = false
            }
        }
    }

    val suggestion = client.advice.firstOrNull { it.optString("state") == "published" }

    Column(Modifier.fillMaxSize().padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        LazyColumn(
            state = list,
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(vertical = 6.dp),
        ) {
            if (client.chatLoaded && client.messages.isEmpty() && !client.chatBusy && suggestion == null) {
                item {
                    OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(999.dp)) {
                                Text(
                                    "随身伴学流",
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                            Text("今天想复习哪一节课？", style = MaterialTheme.typography.titleMedium)
                            Text(
                                "我记得你的课表、课堂疑问与讲解偏好，随时直接问我或点下方快捷卡片开始。",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }

            items(client.messages) { msg ->
                ChatBubble(msg.text, mine = msg.role == "user")
            }

            if (partialVisible) {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Surface(color = Color(0xFFFCF0D5), shape = RoundedCornerShape(999.dp)) {
                            Text(
                                "正在思考…",
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                                style = MaterialTheme.typography.labelSmall,
                                color = Color(0xFF8B4C0B),
                            )
                        }
                        if (client.partial.isNotEmpty()) {
                            ChatBubble(client.partial, mine = false)
                        }
                    }
                }
            }
        }

        if (player != null) TextButton(onClick = { player = null }) { Text("停止播放原声") }
        if (playbackNotice.isNotBlank()) Text(playbackNotice, color = MaterialTheme.colorScheme.error)
        if (client.chatNotice.isNotBlank()) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    client.chatNotice,
                    Modifier.weight(1f),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall,
                )
                TextButton(onClick = client::loadChat, enabled = !client.chatBusy) { Text("刷新对话") }
            }
        }

        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            AssistChip(
                onClick = { client.chatDraft = "串讲上一节课的重点与讲授进度" },
                label = { Text("串讲上节课") },
                shape = RoundedCornerShape(999.dp),
            )
            AssistChip(
                onClick = { client.chatDraft = "帮我梳理最近标记过的课堂疑点" },
                label = { Text("回看我的疑点") },
                shape = RoundedCornerShape(999.dp),
            )
            AssistChip(
                onClick = { launchOneMinuteQuiz() },
                label = { Text("1 分钟自测") },
                shape = RoundedCornerShape(999.dp),
            )
        }

        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            OutlinedTextField(
                client.chatDraft,
                { if (it.length <= 4000) client.chatDraft = it },
                modifier = Modifier.weight(1f),
                shape = RoundedCornerShape(20.dp),
                label = { Text("向学习助手提问") },
                maxLines = 3,
            )
            if (client.chatBusy && client.chatLoaded) {
                OutlinedButton(
                    onClick = client::stopChat,
                    shape = RoundedCornerShape(999.dp),
                    modifier = Modifier.padding(bottom = 2.dp),
                ) {
                    Text("停止")
                }
            } else {
                Button(
                    onClick = client::ask,
                    shape = RoundedCornerShape(999.dp),
                    enabled = client.chatLoaded && !client.chatBusy && !client.chatRunning &&
                        !client.chatNeedsRefresh && client.chatDraft.isNotBlank(),
                    modifier = Modifier.padding(bottom = 2.dp),
                    contentPadding = PaddingValues(horizontal = 15.dp, vertical = 10.dp),
                ) {
                    Text("发送")
                }
            }
        }
    }

    if (quizSheetOpen) {
        ModalBottomSheet(
            onDismissRequest = { quizSheetOpen = false },
            containerColor = MaterialTheme.colorScheme.surface,
        ) {
            Column(
                Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 20.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("1 分钟错题巩固", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                    Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(999.dp)) {
                        Text(
                            "今日课堂",
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp),
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
                if (quizBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (quizError.isNotBlank()) Text(quizError, color = MaterialTheme.colorScheme.error)
                quizData?.let { q ->
                    val product = q.getJSONObject("product")
                    val qid = q.getString("id")
                    val options = product.getJSONArray("options")
                    val answered = if (q.isNull("answer")) null else q.getJSONObject("answer")
                    val letters = listOf("A", "B", "C", "D")

                    Text(product.optString("question"), style = MaterialTheme.typography.titleMedium)

                    for (i in 0 until options.length()) {
                        val chosen = answered?.optInt("choice", -1) == i
                        val isCorrectOption = product.optInt("correct", -1) == i
                        val bg = when {
                            answered != null && isCorrectOption -> MaterialTheme.colorScheme.primaryContainer
                            answered != null && chosen -> MaterialTheme.colorScheme.errorContainer
                            else -> MaterialTheme.colorScheme.surface
                        }
                        val border = when {
                            answered != null && isCorrectOption -> MaterialTheme.colorScheme.primary
                            answered != null && chosen -> MaterialTheme.colorScheme.error
                            else -> MaterialTheme.colorScheme.outlineVariant
                        }
                        OutlinedCard(
                            onClick = {
                                if (answered == null && !quizBusy) {
                                    quizBusy = true
                                    scope.launch {
                                        try {
                                            quizData = client.workspace(
                                                "activities/$qid/answer",
                                                "POST",
                                                JSONObject().put("choice", i),
                                            ) as JSONObject
                                        } catch (e: Exception) {
                                            quizError = e.message ?: "提交失败"
                                        } finally {
                                            quizBusy = false
                                        }
                                    }
                                }
                            },
                            enabled = answered == null && !quizBusy,
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(14.dp),
                            colors = CardDefaults.outlinedCardColors(containerColor = bg),
                            border = BorderStroke(1.dp, border),
                        ) {
                            Row(
                                Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 11.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    "${letters.getOrElse(i) { "${i + 1}" }}. ${options.getString(i)}",
                                    modifier = Modifier.weight(1f),
                                    fontWeight = if (isCorrectOption || chosen) FontWeight.SemiBold else FontWeight.Normal,
                                )
                                if (answered != null && isCorrectOption) {
                                    Text("✓ 回答正确", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                                }
                            }
                        }
                    }

                    if (answered != null) {
                        Surface(
                            color = Color(0xFFF4F5EF),
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                "解析：${product.optString("explanation")}",
                                modifier = Modifier.padding(12.dp),
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        if (noteSavedNotice.isNotBlank()) {
                            Text(noteSavedNotice, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                            OutlinedButton(
                                onClick = {
                                    scope.launch {
                                        runCatching {
                                            client.workspace(
                                                "notes",
                                                "POST",
                                                JSONObject()
                                                    .put("id", UUID.randomUUID().toString())
                                                    .put("title", "随堂 1 分钟自测记录")
                                                    .put("content", "题目：${product.optString("question")}\n解析：${product.optString("explanation")}")
                                                    .put("source", latestCitationSource ?: JSONObject()),
                                            )
                                            noteSavedNotice = "✓ 已记入你的学习笔记"
                                        }
                                    }
                                },
                                shape = RoundedCornerShape(999.dp),
                                modifier = Modifier.weight(1f),
                            ) {
                                Text("记入我的笔记")
                            }
                            Button(
                                onClick = {
                                    quizSheetOpen = false
                                    client.chatDraft = "刚才这道题「${product.optString("question")}」我想再深入问问"
                                },
                                shape = RoundedCornerShape(999.dp),
                                modifier = Modifier.weight(1f),
                            ) {
                                Text("继续追问")
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProactiveChatCard(suggestion: JSONObject, onContinue: () -> Unit, onOpenAdvice: () -> Unit) {
    Surface(
        color = Color(0xFFE3EFE7),
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(13.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Surface(color = Color(0xFFFCF0D5), shape = RoundedCornerShape(999.dp)) {
                    Text(
                        if (suggestion.optString("kind") == "preview") "课前跟进" else "课后复盘",
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp),
                        style = MaterialTheme.typography.labelSmall,
                        color = Color(0xFF8B4C0B),
                    )
                }
                Text(suggestion.optString("course"), style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = onOpenAdvice, contentPadding = PaddingValues(horizontal = 4.dp)) {
                    Text("跟进池 →", style = MaterialTheme.typography.labelSmall)
                }
            }
            Text(
                suggestion.optString("body"),
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodyMedium,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(onClick = onContinue, contentPadding = PaddingValues(horizontal = 4.dp)) { Text("接着聊") }
            }
        }
    }
}

@Composable
private fun ChatBubble(text: String, mine: Boolean) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        Surface(
            color = if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface,
            contentColor = if (mine) Color.White else MaterialTheme.colorScheme.onSurface,
            shape = RoundedCornerShape(16.dp),
            tonalElevation = if (mine) 0.dp else 1.dp,
            border = if (mine) null else BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
            modifier = Modifier.align(if (mine) Alignment.TopEnd else Alignment.TopStart).widthIn(max = maxWidth * .88f),
        ) {
            if (mine) Text(text, modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp))
            else LearningText(text, modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp))
        }
    }
}

private val pageReference = Regex("""^课件\s*·\s*(\d+)$""")

@Composable
private fun CitationCard(ref: Citation, play: () -> Unit, openWorkspace: (JSONObject) -> Unit) {
    val seconds = ref.milliseconds / 1000
    val time = String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60)
    val page = pageReference.matchEntire(ref.chapter.trim())?.groupValues?.get(1)?.toIntOrNull()?.takeIf { it > 0 }
    OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            if (ref.quote.isNotBlank()) {
                Text("“${ref.quote}”", style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer,
                shape = RoundedCornerShape(999.dp),
                onClick = play,
            ) {
                Row(
                    Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("▶ 老师原话 $time", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                    MiniWaveform()
                }
            }
            if (ref.material != null) {
                TextButton(
                    onClick = {
                        val source = JSONObject().put("asset_id", ref.material)
                        if (page != null) source.put("page", page)
                        openWorkspace(source)
                    },
                    contentPadding = PaddingValues(horizontal = 4.dp, vertical = 0.dp),
                ) {
                    Text(page?.let { "对照课件 · 第 $it 页 →" } ?: "打开关联课件 →", maxLines = 1)
                }
            }
        }
    }
}

@Composable
private fun MiniWaveform() {
    val bars = listOf(.35f, .75f, .5f, .95f, .6f, .85f, .4f, .7f, .5f)
    val color = MaterialTheme.colorScheme.primary
    Canvas(Modifier.width(42.dp).height(14.dp)) {
        val gap = size.width / bars.size
        bars.forEachIndexed { idx, ratio ->
            val bh = size.height * ratio
            drawRoundRect(
                color = color,
                topLeft = Offset(idx * gap + 1.dp.toPx(), (size.height - bh) / 2f),
                size = Size(2.2.dp.toPx(), bh),
                cornerRadius = CornerRadius(2.dp.toPx()),
            )
        }
    }
}

@Composable
internal fun LearningPreferences(client: Client, close: () -> Unit, openStudy: (JSONObject) -> Unit = {}) {
    val scope=rememberCoroutineScope()
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var editing by remember { mutableStateOf("") }
    var draft by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var discard by remember { mutableStateOf(false) }
    fun closeOrConfirm() {
        if(!busy) {
            if(editing.isNotBlank()&&draft!=(data?.optString(editing)?:""))discard=true else close()
        }
    }
    fun work(block:suspend ()->Unit) {
        if(busy)return
        busy=true;error=""
        scope.launch {
            try { block() } catch(e:CancellationException){throw e}
            catch(_:Exception){error="暂时无法更新，请重试。"}
            finally {busy=false}
        }
    }
    fun load()=work {data=client.apiCall("assistant/memory") as JSONObject}
    LaunchedEffect(Unit){load()}
    AlertDialog(onDismissRequest=::closeOrConfirm,title={Text("关于你")},text={
        Column(Modifier.fillMaxWidth().heightIn(max=480.dp).verticalScroll(rememberScrollState()),
            verticalArrangement=Arrangement.spacedBy(8.dp)){
            if(error.isNotEmpty())Text(error,color=MaterialTheme.colorScheme.error)
            if(busy)LinearProgressIndicator(Modifier.fillMaxWidth())
            if(editing.isBlank()) EvidenceHistory(client,{close(); openStudy(it)}) {
                client.historyRevision++
                load()
            }
            val profile=data
            if(profile==null&&!busy)TextButton(onClick=::load){Text("重新读取")}
            if(profile!=null){
                listOf("style" to "讲解偏好","rhythm" to "学习节奏","notes" to "补充习惯与目标").forEach { (id,label) ->
                    CalmDivider()
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                        Text(label,Modifier.weight(1f),fontWeight=FontWeight.Medium)
                        TextButton(enabled=!busy&&(editing.isBlank()||editing==id),onClick={
                            if(editing==id)work{
                                val result=client.apiCall("assistant/memory","PATCH",JSONObject().put(id,draft)) as JSONObject
                                for(field in listOf("style","rhythm","notes"))profile.put(field,result.getString(field))
                                data=JSONObject(profile.toString());editing=""
                            } else {draft=profile.optString(id);editing=id}
                        }){Text(if(editing==id)"保存" else "编辑")}
                    }
                    if(editing==id)OutlinedTextField(draft,{draft=it.take(if(id=="rhythm")400 else 500)},enabled=!busy,
                        label={Text(label)},minLines=2,modifier=Modifier.fillMaxWidth())
                    else Text(profile.optString(id).ifBlank{"尚未设置"},color=CalmMuted)
                }
                CalmDivider()
                val courses=profile.optJSONArray("courses")
                if(courses!=null&&courses.length()>0) {
                    Text("在修课程",fontWeight=FontWeight.Medium)
                    Text(List(courses.length()){courses.getString(it)}.joinToString("、"),color=CalmMuted)
                }
                Text("近期关注",fontWeight=FontWeight.Medium)
                val doubts=profile.optJSONArray("doubts")?.objects().orEmpty()
                val weak=profile.optJSONArray("weak_topics")
                if(doubts.isEmpty()&&(weak?.length()?:0)==0)Text("课堂疑问和练习会在这里留下记录。",color=CalmMuted)
                doubts.forEach{item->TextButton(enabled=editing.isBlank()&&!busy,onClick={close();openStudy(item)}) {
                    Text(item.optString("course")+" · "+item.optString("quote").take(45),maxLines=2,overflow=TextOverflow.Ellipsis)
                }}
                if(weak!=null)for(i in 0 until weak.length())Text(weak.getString(i),fontSize=13.sp)
            }
        }
    },confirmButton={TextButton(enabled=!busy,onClick=::closeOrConfirm){Text("关闭")}})
    if(discard)AlertDialog(onDismissRequest={discard=false},title={Text("放弃未保存的修改？")},
        confirmButton={TextButton(onClick=close){Text("放弃")}},dismissButton={TextButton(onClick={discard=false}){Text("继续编辑")}})
}
