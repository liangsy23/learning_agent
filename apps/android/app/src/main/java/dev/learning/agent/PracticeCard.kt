package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal data class StudyDraft(val choice: Int? = null, val reason: String = "", val skipped: Boolean = false)

private fun JSONObject.draft(): StudyDraft {
    val data = optJSONObject("draft") ?: return StudyDraft()
    return StudyDraft(if (data.isNull("choice")) null else data.getInt("choice"),
        data.optString("reason"), data.optBoolean("skipped"))
}

private fun JSONObject.revision() = optJSONObject("draft")?.optInt("revision") ?: 0

/** One writer per activity, including while the composable is off-screen. */
internal class StudyAttempt(private val client: Client, initial: JSONObject) {
    private val id = initial.getString("id")
    private val url = "workspace/activities/$id"
    private val gate = Mutex()
    private var dirty = false
    private var debounce: Job? = null
    private var submission: String? = null
    var assistance by mutableStateOf("unknown")
        private set
    fun markHelp(value: String) {
        if (!submitting && item.optJSONObject("answer") == null) {
            assistance=value
            submission=null
        }
    }
    private var failedReflection: String? = null
    private var disposed = false
    val evictable get() = !dirty && !submitting && !gate.isLocked
    private val version = initial.getJSONObject("product").optInt("version", 1)
    var item by mutableStateOf(initial)
        private set
    var draft by mutableStateOf(initial.draft())
        private set
    var conflict by mutableStateOf<JSONObject?>(null)
        private set
    var previous by mutableStateOf<StudyDraft?>(null)
        private set
    var submitting by mutableStateOf(false)
        private set
    var error by mutableStateOf("")
        private set
    var status by mutableStateOf(if (initial.revision() > 0) "草稿已保存" else "")
        private set

    fun dispose() {
        disposed = true
        debounce?.cancel()
    }

    fun receive(value: JSONObject, own: Boolean = false) {
        if (disposed) return
        if (item.optJSONObject("answer") != null) {
            val old = item.optJSONObject("reflection")?.optInt("revision") ?: 0
            val next = value.optJSONObject("reflection")?.optInt("revision") ?: 0
            if (value.optJSONObject("answer") != null && next > old) {
                item = value
                error = ""
                failedReflection = null
            }
            return
        }
        val answer = value.optJSONObject("answer")
        if (answer == null && value.revision() < item.revision()) return
        if (!own && answer == null && dirty) {
            if (value.revision() > item.revision() && value.draft() != draft) {
                conflict = value
                status = ""
            }
            return
        }
        if (answer != null && (draft.choice != null || draft.reason.isNotBlank()) &&
            (answer.optInt("choice") != draft.choice || answer.optString("reason") != draft.reason)) {
            previous = draft
        }
        item = value
        if (answer != null || !own || value.draft() == draft) {
            conflict = null
            dirty = false
            draft = value.draft()
        }
        error = ""
        status = when {
            answer != null -> ""
            dirty -> "保存中…"
            item.revision() > 0 -> "草稿已保存"
            else -> ""
        }
    }

    fun edit(next: StudyDraft, immediate: Boolean = true) {
        if (submitting || conflict != null || item.optJSONObject("answer") != null) return
        draft = next
        dirty = true
        submission = null
        error = ""
        status = "保存中…"
        debounce?.cancel()
        if (immediate) save() else debounce = client.viewModelScope.launch { delay(450); save() }
    }

    fun resolve(useLocal: Boolean) {
        val remote = conflict ?: return
        val local = draft
        dirty = false
        receive(remote)
        if (useLocal) edit(local)
    }

    fun flush() {
        debounce?.cancel()
        if (dirty && !disposed && !submitting) save()
    }

    private fun save() {
        val snapshot = draft
        client.viewModelScope.launch {
            gate.withLock {
                if (disposed || !dirty || snapshot != draft || conflict != null || item.optJSONObject("answer") != null) return@withLock
                val body = JSONObject().put("choice", snapshot.choice ?: JSONObject.NULL)
                    .put("reason", snapshot.reason).put("skipped", snapshot.skipped)
                    .put("revision", item.revision()).put("version", version)
                try {
                    receive(client.apiCall("$url/draft", "POST", body) as JSONObject, own = true)
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) {
                    val found = reload()
                    if (found != null && (found.draft() == snapshot || found.optJSONObject("answer") != null))
                        receive(found, own = true)
                    else if (found != null && found.revision() > item.revision()) receive(found)
                    else {
                        error = "草稿还没同步，请稍后重试"
                        status = ""
                    }
                }
            }
        }
    }

    private suspend fun reload(): JSONObject? {
        if (disposed) return null
        return try { client.apiCall(url) as JSONObject }
        catch (e: CancellationException) { throw e }
        catch (_: Exception) { null }
    }

    fun submit() {
        val choice = draft.choice ?: return
        if (disposed || submitting || conflict != null || item.optJSONObject("answer") != null) return
        submitting = true
        debounce?.cancel()
        error = ""
        status = ""
        client.viewModelScope.launch {
            try {
                gate.withLock {
                    if (disposed || conflict != null || item.optJSONObject("answer") != null) return@withLock
                    if (submission == null) submission = UUID.randomUUID().toString()
                    val body = JSONObject().put("choice", choice).put("reason", draft.reason)
                        .put("revision", item.revision()).put("version", version).put("submission_id", submission)
                        .put("assistance",assistance)
                    try {
                        receive(client.apiCall("$url/answer", "POST", body) as JSONObject, own = true)
                        if (item.optJSONObject("answer")?.optBoolean("correct")==true && !client.chatBusy)
                            client.loadChat()
                    } catch (e: CancellationException) { throw e }
                    catch (e: Exception) {
                        val found = reload()
                        if (found != null) receive(found)
                        if (found?.optJSONObject("answer") == null)
                            error = if (found == null) "还没确认结果，重试会核对原提交" else "未提交。"+(e as? ApiRequestRejected)?.message.orEmpty()
                    }
                }
            } finally { submitting = false }
        }
    }

    fun reflect(kind: String) {
        if (disposed || submitting || item.optJSONObject("answer") == null) return
        val revision = item.optJSONObject("reflection")?.optInt("revision") ?: 0
        submitting = true
        failedReflection = null
        error = ""
        client.viewModelScope.launch {
            try {
                gate.withLock {
                    if (disposed) return@withLock
                    val body = JSONObject().put("kind", kind).put("revision", revision)
                    try {
                        receive(client.apiCall("$url/reflection", "POST", body) as JSONObject, own = true)
                    } catch (e: CancellationException) { throw e }
                    catch (e: Exception) {
                        reload()?.let { receive(it) }
                        if ((item.optJSONObject("reflection")?.optString("kind") ?: "clear") != kind) {
                            if (e !is ApiRequestRejected) failedReflection = kind
                            error = (e as? ApiRequestRejected)?.message ?: "这次说明还没同步，原答已保留。"
                        }
                    }
                }
            } finally { submitting = false }
        }
    }

    val canRetry get() = item.optJSONObject("answer") == null || failedReflection != null
    fun retry() {
        failedReflection?.let { reflect(it); return }
        if (submission == null) flush() else submit()
    }
}

internal fun Client.askStudy(text: String, hint: JSONObject?) {
    val extra = JSONObject().put("engine", "qwenpaw").put("capability", "chat")
        .put("knowledge_ids", JSONArray()).put("source", JSONObject.NULL).put("note_id", JSONObject.NULL)
        .put("config", JSONObject().put("auto_route", true).put("study", hint))
    ask(extra, text)
}

@Composable
internal fun StudyLocation(source: JSONObject, open: (JSONObject) -> Unit, modifier: Modifier = Modifier) {
    if (source.optBoolean("unavailable")) {
        Text("原资料已移除", color = CalmMuted, fontSize = 13.sp)
        return
    }
    val name = when {
        source.optionalText("attachment_id") != null -> "下载 " + (source.optionalText("attachment_name") ?: "原附件")
        source.optionalText("asset_id") != null -> (source.optionalText("name") ?: "原资料") +
            if (source.has("page")) " · 第 "+source.optInt("page")+" 页" else ""
        source.optionalText("note_id") != null -> source.optionalText("note_title") ?: "原笔记"
        source.optionalText("recording_id") != null -> "课堂片段"
        else -> return
    }
    TextButton(onClick = {
        val target = JSONObject(source.toString())
        if (target.optionalText("asset_id") != null) target.remove("note_id")
        open(target)
    }, modifier = modifier.testTag("study-location"),
        contentPadding = PaddingValues(horizontal = 4.dp, vertical = 3.dp)) {
        Text((if (source.optBoolean("ocr")) "扫描识别 · " else "") + "$name ↗", fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis, color = CalmBlue)
    }
}

private fun studyNoteTitle(activity: JSONObject, fallback: String, edge: Int?): String {
    val product = activity.getJSONObject("product")
    fun part(value: String, length: Int): String {
        val clean = value.replace(Regex("^\\s*(?:自拟例题|例题|题目)\\s*[:：]?\\s*"), "")
            .replace(Regex("[$`]|\\*\\*"), "").replace(Regex("\\s+"), " ").trim().trimEnd('。','！','？','.','!','?')
        if (clean.codePointCount(0, clean.length) <= length) return clean
        return clean.substring(0, clean.offsetByCodePoints(0, length)) + "…"
    }
    return when (activity.getString("kind")) {
        "worked" -> "例题 · " + part(product.getString("problem"), 40)
        "quiz" -> "练习 · " + part(product.getString("question"), 40)
        "contrast" -> part(product.getString("left"), 24) + " 与 " + part(product.getString("right"), 24)
        "graph" -> edge?.let { index ->
            val pair = product.getJSONArray("edges").getJSONObject(index)
            part(pair.getString("start"), 24) + " · " + part(pair.getString("end"), 24)
        } ?: fallback
        else -> fallback
    }
}

@Composable
internal fun StudyNoteButton(client: Client, activity: JSONObject, title: String, content: String,
                            open: (JSONObject) -> Unit, edge: Int? = null) {
    val id = activity.getString("id")
    val saved = activity.optJSONObject("saved_notes")?.optionalText(edge?.toString() ?: "whole")
    val key = rememberSaveable(id, edge, saved) { UUID.randomUUID().toString() }
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    if (saved != null) {
        TextButton(enabled = !busy, onClick = { open(JSONObject().put("note_id", saved)) }) {
            Text("打开笔记", color = CalmBlue)
        }
    }
    Column {
        TextButton(enabled = !busy, onClick = {
            busy = true
            error = ""
            scope.launch {
                try {
                    val source = activity.getJSONObject("source")
                    val info = JSONObject()
                    for (k in listOf("asset_id", "course_id", "recording_id", "segment", "page"))
                        if (!source.isNull(k)) info.put(k, source.get(k))
                    val body = JSONObject().put("id", key).put("source", info).put("activity_id", id)
                        .put("title", studyNoteTitle(activity, title, edge).take(160)).put("content", content)
                    if (edge != null) body.put("edge_index", edge)
                    val note = client.workspace("notes", "POST", body) as JSONObject
                    open(note.getJSONObject("source").put("note_id", note.getString("id")))
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { error = "保存未确认，可重试" }
                finally { busy = false }
            }
        }) { Text(when {
            busy -> "保存中…"
            saved != null -> "另存"
            activity.optString("kind") == "worked" -> "整题记入笔记"
            else -> "记入笔记"
        }, color = CalmBlue) }
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
    }
}

@Composable
internal fun PracticeCard(client: Client, activity: JSONObject, open: (JSONObject) -> Unit, step: String = "",
                          ask: StudyQuestion = client::askStudy, save: Boolean = true) {
    val id = activity.getString("id")
    val state = remember(client, id) { client.studyAttempt(activity) }
    LaunchedEffect(activity) { state.receive(activity) }
    DisposableEffect(state) { onDispose { state.flush() } }
    val p = state.item.getJSONObject("product")
    val source = state.item.getJSONObject("source")
    val answer = state.item.optJSONObject("answer")
    val draft = state.draft
    val blocked = state.submitting || state.conflict != null
    val choice = answer?.getInt("choice") ?: draft.choice
    val options = p.getJSONArray("options")
    val focus = LocalFocusManager.current
    var writing by rememberSaveable(id) { mutableStateOf(false) }
    Surface(shape = RoundedCornerShape(20.dp), color = Color.White, border = BorderStroke(1.dp, Color(0xFFDEE5EF)),
        modifier = Modifier.fillMaxWidth().testTag("practice-$id")) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("单选$step", fontWeight = FontWeight.SemiBold, color = CalmBlue, fontSize = 14.sp)
                Spacer(Modifier.width(10.dp))
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) { StudyLocation(source, open) }
            }
            LearningText(p.getString("question"))
            if (draft.skipped && answer == null) {
                Text("已跳过，不计对错", color = CalmMuted)
                TextButton(enabled = !blocked, onClick = { state.edit(draft.copy(skipped = false)) }) { Text("继续作答") }
            } else {
                Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    repeat(options.length()) { i ->
                        val selected = i == choice
                        val correct = answer != null && p.optInt("correct") == i
                        val ink = when {
                            correct -> Color(0xFF18664F)
                            selected && answer != null -> Color(0xFF9B461F)
                            selected -> CalmBlue
                            else -> Color(0xFF54647B)
                        }
                        val label = ('A'+i).toString()
                        Surface(shape = RoundedCornerShape(13.dp),
                            color = if (selected || correct) ink.copy(alpha=.075f) else Color.White,
                            border = BorderStroke(1.dp, if (selected || correct) ink.copy(alpha=.65f) else Color(0xFFDFE5EF))) {
                            Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).testTag("choice-$id-$label")
                                .selectable(selected, !blocked && answer == null, Role.RadioButton) {
                                    state.edit(draft.copy(choice = i))
                                }.padding(horizontal = 10.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                                Box(Modifier.size(28.dp).background(if (selected || correct) ink else Color(0xFFF0F3F8), CircleShape),
                                    contentAlignment = Alignment.Center) {
                                    Text(label, color = if (selected || correct) Color.White else ink, fontWeight = FontWeight.Medium)
                                }
                                Spacer(Modifier.width(9.dp))
                                Column(Modifier.weight(1f)) {
                                    LearningText(options.getString(i))
                                    if (correct || selected && answer != null)
                                        Text(if (correct) "正确" else "你选的", color = ink, fontSize = 13.sp)
                                }
                            }
                        }
                    }
                }
                if(source.optString("basis")!="recall") PracticeHints(client,id,p,draft,blocked,answer!=null)
                if (answer == null) {
                    ReviewPicker("这次作答",state.assistance,helpOptions,!blocked,state::markHelp)
                    if (writing || draft.reason.isNotEmpty()) {
                        OutlinedTextField(value = draft.reason, onValueChange = {
                            if (it.length <= 2000) state.edit(draft.copy(reason = it), immediate = false)
                        }, label = { Text("我的思路（选填）") }, enabled = !blocked,
                            minLines = 2, maxLines = 5, modifier = Modifier.fillMaxWidth().testTag("reason-$id"))
                    } else TextButton(onClick = { writing = true }) { Text("＋ 写下思路", color = CalmMuted) }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Button(enabled = !blocked && choice != null, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue),
                            modifier = Modifier.testTag("submit-$id"), onClick = { focus.clearFocus(); state.submit() }) {
                            Text(if (state.submitting) "核对中…" else if (choice == null) "提交答案" else "提交 "+('A'+choice))
                        }
                        TextButton(enabled = !blocked, onClick = { state.edit(draft.copy(skipped = true)) }) { Text("先跳过", color = CalmMuted) }
                    }
                    if (state.status.isNotEmpty()) Text(state.status, color = CalmMuted, fontSize = 12.sp)
                } else {
                    val correct = p.getInt("correct")
                    val actual = answer.getInt("choice")
                    val review = if (answer.getBoolean("correct")) "答对了，选 "+('A'+actual)
                        else "你选了 "+('A'+actual)+"，这题选 "+('A'+correct)
                    HorizontalDivider()
                    Text(review, fontWeight = FontWeight.SemiBold, modifier = Modifier.testTag("receipt-$id"))
                    val reason = answer.optString("reason")
                    if (reason.isNotEmpty()) Text(reason, color = Color(0xFF56647A))
                    LearningText(p.getString("explanation"))
                    val coaching = p.optJSONObject("coaching")?.let {
                        "思路分析\n\n" + it.getString("feedback") + "\n\n自检 · " + it.getString("next_step")
                    }
                    if (coaching != null) LearningText(coaching)
                    ReflectionOptions(state)
                    state.previous?.let { previous ->
                        SelectionContainer {
                            Text("本机未交草稿"+(previous.choice?.let { " · " + ('A'+it) } ?: "")+
                                (if (previous.reason.isNotEmpty()) "\n" + previous.reason else ""),
                                color = Color(0xFF794315), fontSize = 14.sp)
                        }
                    }
                    val content = buildString {
                        appendLine(p.getString("question"))
                        repeat(options.length()) { appendLine("\n"+('A'+it)+". "+options.getString(it)) }
                        appendLine("\n$review")
                        if (reason.isNotEmpty()) appendLine("\n我的思路\n\n$reason")
                        append("\n"+p.getString("explanation"))
                        if (coaching != null) append("\n\n"+coaching)
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (!source.optBoolean("unavailable") && !source.optBoolean("changed"))
                            TextButton(enabled = client.canAskStudy,
                            onClick = { ask("换个条件，再考我一道变式题", JSONObject().put("activity_id", id)) }) {
                            Text("再练一道", color = CalmBlue)
                        }
                        if (save && !source.optBoolean("unavailable")) StudyNoteButton(client, state.item, (source.optionalText("name") ?: "课堂")+" · 随堂练习", content, open)
                    }
                }
            }
            state.conflict?.let { value ->
                val other = value.draft()
                Text("另一台设备更新了草稿 "+(other.choice?.let { ('A'+it).toString() } ?: "")+" "+other.reason)
                Row {
                    TextButton(onClick = { state.resolve(false) }) { Text("用同步草稿") }
                    TextButton(onClick = { state.resolve(true) }) { Text("保留这份") }
                }
            }
            if (state.error.isNotBlank() && state.conflict == null) {
                Text(state.error, color = MaterialTheme.colorScheme.error)
                if (state.canRetry) TextButton(onClick = state::retry) { Text("重试") }
            }
        }
    }
}

@Composable
private fun PracticeHints(client:Client,id:String,product:JSONObject,draft:StudyDraft,blocked:Boolean,answered:Boolean){
    val scope=rememberCoroutineScope()
    var extra by remember(id) {mutableStateOf(emptyList<JSONObject>())}
    var busy by remember(id){mutableStateOf(false)}
    var open by rememberSaveable(id){mutableStateOf(false)}
    var error by remember(id){mutableStateOf("")}
    var level by rememberSaveable(id){mutableStateOf("只给提示")}
    val events=(product.optJSONArray("help_history")?.objects().orEmpty()+extra).distinctBy{it.optLong("received")}
    if(answered && events.isEmpty())return
    TextButton(onClick={open=!open}){Text((if(answered)"提示后作答" else "需要帮助")+(if(events.isNotEmpty())" · ${events.size} 次" else ""))}
    if(!open)return
    if(!answered){
        listOf("检查思路","指出疑点","只给提示","补一步").chunked(2).forEach { row->
            Row(horizontalArrangement=Arrangement.spacedBy(10.dp)) {
                row.forEach{value->FilterChip(selected=value==level,onClick={level=value},label={Text(value)},enabled=!busy)}
            }
        }
        TextButton(enabled=!busy && !blocked,onClick={
            busy=true;error=""
            val request=JSONObject().put("choice",draft.choice?:JSONObject.NULL).put("reason",draft.reason)
                .put("level",level).put("version",product.optInt("version",1))
            scope.launch {
                try {extra=extra+(client.apiCall("workspace/activities/$id/help","POST",request) as JSONObject)}
                catch(e:CancellationException){throw e}
                catch(e:Exception){error=if(e is ApiRequestRejected)e.message.orEmpty() else "未取得帮助，请检查网络。"}
                finally{busy=false}
            }
        }){Text(if(busy)"正在生成…" else "按所选程度求助")}
    }
    if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
    events.forEach { event->
        Text(event.optString("level")+" · 求助前 "+(if(event.isNull("choice"))"未选择" else ('A'+event.getInt("choice")).toString())+
            " "+event.optString("reason"),fontSize=12.sp,color=CalmMuted)
        LearningText(event.optString("text"))
    }
}
