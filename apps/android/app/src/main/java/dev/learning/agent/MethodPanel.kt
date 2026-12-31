package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

@Composable
internal fun MethodPanel(client: Client,openFile:(JSONObject)->Unit) {
    val mode = client.mode
    val current = client.teaching
    var showWave by remember{mutableStateOf<JSONObject?>(null)}
    showWave?.let{WaveDialog(it,client){showWave=null}}
    var history by remember(client.conversationId, mode) { mutableStateOf(false) }
    val relevantWave = mode==LearningMode.Visual && (client.wave!=null ||
        Regex("反射系数|电压反射|传输线|特性阻抗|负载阻抗").containsMatchIn(client.chatDraft+" "+client.chatContext?.optJSONObject("workspace")?.optJSONObject("selection")?.optString("text").orEmpty()))
    if(mode==LearningMode.Visual && !relevantWave && client.methodError==null)return
    Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
        if (current!=null) Row(verticalAlignment = Alignment.CenterVertically) {
            Text(mode.label + (current?.let { " · 第 " + (it.step + 1) + " 轮" } ?: ""),
                Modifier.weight(1f), color = CalmBlue, fontSize = 14.sp)
            if (current != null) TextButton(onClick = { history = true },
                enabled = !client.chatBusy && !client.chatNeedsRefresh && !client.chatWaiting) {
                Text(if (current.step > 1) "对照与续学" else "继续上次")
            }
            CalmIcon("close", "返回普通对话") { client.chooseMode(LearningMode.Auto) }
        }
        if(mode==LearningMode.Research)ResearchScope(client.researchScope){client.researchScope=it}
        if(mode==LearningMode.Feynman)FeynmanInput(client)
        if(relevantWave)TextButton(onClick={
            val selection=client.chatContext?.optJSONObject("workspace")?.optJSONObject("selection")?.optString("text").orEmpty()
            val text=selection.ifBlank{client.chatDraft.ifBlank{client.messages.lastOrNull{it.role=="user"}?.text.orEmpty()}}
            showWave=JSONObject().put("chat",true).put("text",text).put("state",client.wave?.json()).put("title",text.take(90))
                .put("source",client.chatContext).put("back","返回对话")
        }){Text(client.wave?.let{"试算 "+it.zl+" Ω · 反射 "+it.reflected+" V"}?:"打开反射波试算")}
        val error = client.methodError
        val hint = when {
            error != null -> error
            mode.engine == "deeptutor" && (client.chatAttachmentIds.isNotEmpty() || client.chatContext != null) ->
                "这项工具只读取可提取的文字。需要查看原图时请切回普通对话。"
            else -> null
        }
        if (hint != null) Text(hint, fontSize = 13.sp, lineHeight = 18.sp,
            color = if (error != null) MaterialTheme.colorScheme.error else CalmMuted)
    }
    if (history && current != null) TeachingHistory(client, mode, current,openFile) { history = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TeachingHistory(client: Client, mode: LearningMode, current: TeachingSession,openFile:(JSONObject)->Unit, close: () -> Unit) {
    var sessions by remember { mutableStateOf(emptyList<TeachingSession>()) }
    val scope=rememberCoroutineScope()
    val conversation=client.conversationId
    var anchors by remember(conversation,mode){mutableStateOf(emptyMap<String,JSONObject>())}
    var status by remember { mutableStateOf("正在查找这段对话中的讨论…") }
    LaunchedEffect(client.conversationId, mode) {
        try {
            val data = client.apiCall("workspace/methods", extraQuery = mapOf(
                "conversation_id" to client.conversationId, "method" to current.kind)) as JSONObject
            val savedItems=data.getJSONArray("items").objects()
            anchors=savedItems.associateBy{it.getString("id")}
            sessions = savedItems.map { saved ->
                TeachingSession(current.kind, saved.getString("id"), saved.getJSONObject("state").getInt("step"),
                    saved.optString("first"), saved.optString("latest"))
            }
            status = if (sessions.isEmpty()) "这段对话还没有讨论记录。" else ""
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { status = "暂时无法读取讨论记录，当前输入已保留。" }
    }
    ModalBottomSheet(onDismissRequest = close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 22.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(mode.label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                TextButton(onClick = { client.chooseMode(mode); close() }) { Text("换个话题") }
            }
            val comparison = sessions.firstOrNull { it.id == current.id && it.step >= current.step } ?: current
            if (comparison.first.isNotBlank()) {
                Text("我的第一轮", color = CalmBlue)
                val sources=client.messages.filter{it.role=="user"&&it.data.optJSONObject("context")
                    ?.optJSONObject("method_state")?.optString("session_id")==comparison.id}
                @Composable fun sourceLink(step:Int){
                    val msg=sources.firstOrNull{it.data.optJSONObject("context")
                        ?.optJSONObject("method_state")?.optInt("step")==step}
                    val context=msg?.data?.optJSONObject("context")
                    val anchorsForSession=anchors[comparison.id]
                    val key=if(step==1)"first_reference" else "latest_reference"
                    val anchor=if(msg!=null){
                        if(context!=null&&!context.optBoolean("workspace_unavailable")&&
                            (context.optJSONObject("source")!=null||context.optionalText("note_id")!=null))msg.id else null
                    }else if(step==1||anchorsForSession?.optJSONObject("state")?.optInt("step")==step)
                        anchorsForSession?.optionalText(key) else null
                    if(anchor==null)Text("缺少可核对的依据",color=CalmMuted)
                    else TextButton(onClick={scope.launch{
                        try{
                            val page=client.apiCall("agent/conversations/$conversation/messages/$anchor/context") as JSONObject
                            val ctx=page.getJSONArray("messages").objects().first{it.getString("id")==anchor && it.getString("role")=="user"}
                                .getJSONObject("data").getJSONObject("context")
                            val state=ctx.getJSONObject("method_state")
                            check(!ctx.optBoolean("workspace_unavailable") && state.getString("session_id")==comparison.id && state.getInt("step")==step)
                            val ref=ctx.optJSONObject("source")?:JSONObject()
                            ctx.optionalText("note_id")?.let{ref.put("note_id",it)}
                            ctx.optJSONObject("workspace")?.let{ref.put("workspace",it)}
                            check(ref.has("asset_id") || ref.has("recording_id") || ref.has("note_id"))
                            close();openFile(ref)
                        }catch(e:CancellationException){throw e}
                        catch(_:Exception){status="本轮依据暂时无法打开，请核对原件。"}
                    }}){Text("回看本轮依据")}
                }
                Text(comparison.first)
                sourceLink(1)
                if (comparison.step > 1) {
                    Text("我的第 " + comparison.step + " 轮", color = CalmBlue)
                    Text(comparison.latest)
                    sourceLink(comparison.step)
                }
                HorizontalDivider()
            }
            if (status.isNotEmpty()) Text(status, color = CalmMuted)
            sessions.forEach { entry ->
                OutlinedButton(modifier = Modifier.fillMaxWidth(), onClick = {
                    client.chooseMode(mode, entry); close()
                }) {
                    Text("接着第 " + entry.step + " 轮继续 · " + entry.first,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun BackgroundResearch(client: Client, run: JSONObject) {
    val scope = rememberCoroutineScope()
    val state = run.optString("state")
    var open by remember(state) { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember(state) { mutableStateOf("") }
    var previous by remember { mutableStateOf<Pair<String, String>?>(null) }
    fun command(kind: String, text: String = "", answers: JSONArray = JSONArray()) {
        if (busy) return
        val signature = JSONArray().put(kind).put(text).put(answers).toString()
        val id = previous?.takeIf { it.first == signature }?.second ?: UUID.randomUUID().toString()
        previous = signature to id
        busy = true
        error = ""
        scope.launch {
            try {
                client.apiCall("agent/runs/" + run.getString("id") + "/" + kind, "POST",
                    JSONObject().put("id", id).put("text", text).put("answers", answers))
                open = false
                client.refreshIdleChat()
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { error = "研究操作暂未确认，请重试。" }
            finally { busy = false }
        }
    }
    val info=run.optJSONObject("research_progress")
    val courseTask=info?.optBoolean("semester")==true
    ResearchProgress(info)
    val status = when (state) {
        "queued" -> "排队中"
        "waiting_input" -> "等待补充"
        "recovering" -> "正在恢复"
        "cancelling" -> "正在停止"
        else -> "进行中，可继续对话"
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        Text((if(courseTask)"整理提纲 · " else "后台研究 · ") + status, Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite }, fontSize = 13.sp)
        if (state == "waiting_input") TextButton(onClick = { open = true }, enabled = !busy) { Text("补充") }
        TextButton(onClick = { command("cancel") }, enabled = !busy && state != "cancelling" && info?.optBoolean("committing")!=true) { Text(when{info?.optBoolean("committing")==true->"写入中";courseTask->"停止整理";else->"停止研究"}) }
    }
    if (error.isNotEmpty() && !open) Text(error, color = MaterialTheme.colorScheme.error)
    if (open) ModalBottomSheet(onDismissRequest = { open = false }) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(18.dp)) {
            Text("补充研究范围", style = MaterialTheme.typography.titleMedium)
            ClarificationFields(run, busy, separate = true) { text, answers -> command("reply", text, answers) }
            if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
        }
    }
}
