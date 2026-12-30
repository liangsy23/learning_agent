package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

private val flagLabels = mapOf("guess" to "这次是蒙的", "hint" to "看过提示", "disputed" to "题目存疑")
private val NextTint = Color(0xFFF4F8FF)
private val NextInk = Color(0xFF182942)
private val NextMuted = Color(0xFF51627D)

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ReflectionOptions(attempt: StudyAttempt) {
    val flag = attempt.item.optJSONObject("reflection")?.optString("kind") ?: "clear"
    val source = attempt.item.optJSONObject("source")
    var expanded by remember { mutableStateOf(false) }
    Column {
        TextButton(onClick = { expanded = !expanded }, modifier = Modifier.testTag("answer-reflection")) {
            Text(flagLabels[flag]?.plus(" · 修改") ?: "补充说明")
        }
        if (expanded) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                flagLabels.forEach { (kind, label) ->
                    FilterChip(selected = flag == kind, onClick = { attempt.reflect(kind) },
                        enabled = !attempt.submitting && source?.optBoolean("unavailable") != true &&
                            source?.optBoolean("changed") != true, label = { Text(label) })
                }
                if (flag != "clear") TextButton(enabled = !attempt.submitting,
                    onClick = { attempt.reflect("clear") }) { Text("撤销说明") }
            }
            Text(when {
                attempt.submitting -> "正在同步…"
                flag == "disputed" -> "已排除这道题的统计与复练，原答保留。"
                flag == "clear" -> "按需补充，原答和批改结果都会保留。"
                else -> "已记录，下次复习可以独立再试一次。"
            }, fontSize = 13.sp, color = NextMuted)
        }
    }
}

internal enum class NextPlace { Welcome, Strip, Follow, Link, Manual }

// Wait for the queue before displaying a possible duplicate. No server decision is made.
internal fun suppressedDoubt(place:NextPlace,kind:String,recording:String?,questions:Set<String>?):Boolean =
    place==NextPlace.Follow && kind=="doubt" && !recording.isNullOrBlank() && (questions==null || recording in questions)

@Composable
private fun ReadAhead(pack: JSONObject) {
    var show by remember(pack) { mutableStateOf(false) }
    val prompt = pack.optionalText("prompt")
    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(13.dp)).padding(14.dp)) {
        Text(if (prompt != null) "想一想，空格里是什么？" else "原文片段", color = NextMuted, fontSize = 13.sp)
        Text(if (prompt != null && !show) prompt.replace("____", "＿＿＿") else pack.getString("quote"),
            color = NextInk, modifier = Modifier.padding(top = 5.dp), fontSize = 15.sp, lineHeight = 24.sp)
        if (prompt != null) TextButton(onClick = { show = !show }) { Text(if (show) "再想一次" else "对照原文") }
    }
}

@Composable
private fun NextCard(item: JSONObject, client: Client, disabled: Boolean, count: Boolean, action: (String) -> Unit) {
    var more by remember { mutableStateOf(false) }
    var visible by remember { mutableStateOf(false) }
    val focused = LocalWindowInfo.current.isWindowFocused
    val lifecycle by LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
    val key = item.getString("id")
    var seen by remember(key) { mutableStateOf(false) }
    // A LazyColumn also composes items beyond its visible edge. Count only a sustained view.
    LaunchedEffect(count, visible, focused, lifecycle, key) {
        if (count && visible && focused && lifecycle == Lifecycle.State.RESUMED && !seen) {
            delay(4000)
            try {
                client.apiCall("agent/study-now/$key", "POST", JSONObject().put("action", "seen"))
                seen = true
            } catch (e: CancellationException) { throw e }
            catch (e: ApiRequestRejected) { if (e.status == 409) action("stale") }
            catch (_: Exception) { /* No user decision to save. */ }
        }
    }
    Surface(color = NextTint, shape = RoundedCornerShape(20.dp),
        border = BorderStroke(1.dp, Color(0xFFDDE5F2)),
        modifier = Modifier.fillMaxWidth().testTag("study-next").onGloballyPositioned {
            visible = it.size.height > 0 && it.boundsInWindow().height >= it.size.height * .55f
        }) {
        Column(Modifier.padding(horizontal = 17.dp, vertical = 15.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CalmGlyph("book", Modifier.size(19.dp))
                Text(item.optionalText("course") ?: "接着学", color = CalmBlue, fontSize = 14.sp,
                    fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f).padding(start = 7.dp))
                Text("预计 " + item.getInt("minutes") + " 分钟", fontSize = 13.sp, color = NextMuted)
            }
            Text(item.getString("title"), fontSize = 19.sp, fontWeight = FontWeight.SemiBold, color = NextInk)
            item.optionalText("location")?.let { Text(it, fontSize = 14.sp, color = CalmBlue) }
            Text(item.getString("reason"), color = NextMuted, fontSize = 15.sp, lineHeight = 24.sp)
            item.optJSONObject("pack")?.let { ReadAhead(it) }
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Button(onClick = { action("open") }, enabled = !disabled, shape = RoundedCornerShape(12.dp),
                    contentPadding = PaddingValues(horizontal = 15.dp, vertical = 11.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) {
                    Text(item.getString("action"), fontSize = 15.sp)
                }
                TextButton(onClick = { action("later") }, enabled = !disabled) { Text("晚点再说", color = NextMuted) }
                Spacer(Modifier.weight(1f))
                Box {
                    CalmIcon("more", "管理这条建议") { if (!disabled) more = true }
                    DropdownMenu(expanded = more, onDismissRequest = { more = false }) {
                        DropdownMenuItem(text = { Text("收起这条建议") }, onClick = { more = false; action("dismiss") })
                        if (item.optionalText("course_id") != null) DropdownMenuItem(
                            text = { Text("暂停这门课的接续建议") }, onClick = { more = false; action("mute") })
                    }
                }
            }
        }
    }
}

/** Same owner/version as the chat button and the web client. Nothing is pushed to Android. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun StudyNow(
    client: Client, place: NextPlace, open: (JSONObject) -> Unit,
    active: Boolean = true, link: JSONObject? = null, compose: (String) -> Unit = { client.chatDraft = it },
    ask: StudyQuestion = client::askStudy, questionRecordings:Set<String>?=emptySet(),close: () -> Unit = {},
) {
    val manual = place == NextPlace.Manual
    val inline = place == NextPlace.Welcome || place == NextPlace.Follow
    var item by remember { mutableStateOf<JSONObject?>(null) }
    var muted by remember { mutableStateOf(emptyList<JSONObject>()) }
    var expanded by remember { mutableStateOf(manual) }
    var budget by remember { mutableIntStateOf(5) }
    var cycle by remember { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(false) }
    var blocked by remember { mutableStateOf(false) }
    var activity by remember { mutableStateOf<JSONObject?>(null) }
    var prompt by remember { mutableStateOf<String?>(null) }
    var note by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var hidden by remember { mutableStateOf(false) }
    var undo by remember { mutableStateOf<String?>(null) }
    var restored by remember { mutableStateOf(false) }
    var week by remember { mutableStateOf(false) }
    var requested by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val lifecycle by LocalLifecycleOwner.current.lifecycle.currentStateFlow.collectAsState()
    val enabled = active && !hidden && !restored && lifecycle == Lifecycle.State.RESUMED && link == null
    LaunchedEffect(enabled, budget, cycle) {
        if (!enabled) return@LaunchedEffect
        loading = true
        try {
            val result = client.apiCall("agent/study-now", extraQuery = mapOf(
                "manual" to manual.toString(), "minutes" to budget.toString())) as JSONObject
            item = result.optJSONObject("item")
            muted = result.optJSONArray("muted")?.objects().orEmpty()
            blocked = result.optBoolean("restricted")
            error = ""
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) {
            if (manual) error = "接续记录暂时无法读取，请联网后重试。"
        } finally { loading = false }
    }
    LaunchedEffect(item) {
        val expiry = item?.optLong("expires") ?: return@LaunchedEffect
        delay((expiry * 1000L - System.currentTimeMillis()).coerceAtLeast(0) + 1000L)
        item = null
        restored = false
        if (!hidden) cycle++
    }

    fun exit() {
        expanded = false
        activity = null
        prompt = null
        close()
    }
    fun resume(course: String) {
        if (busy) return
        busy = true
        scope.launch {
            try {
                client.apiCall("agent/study-now/courses/$course/resume", "POST", JSONObject())
                muted = muted.filterNot { it.getString("id") == course }
                note = "接续建议已恢复。"
                hidden = false
                cycle++
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { error = "没有收到确认，稍后可以重试。" }
            finally { busy = false }
        }
    }
    fun act(action: String) {
        val choice = link ?: item ?: return
        if (busy) return
        if (action == "stale") { item = null; return }
        busy = true
        error = ""
        scope.launch {
            try {
                val response = client.apiCall("agent/study-now/" + choice.getString("id"), "POST",
                    JSONObject().put("action", action).put("anchor", choice.optionalText("anchor"))) as JSONObject
                hidden = true
                restored = false
                note = ""
                undo = null
                when (action) {
                    "undo_later", "undo_dismiss" -> {
                        item = response.optJSONObject("restored")
                        restored = item != null
                        hidden = false
                        if (!restored) note = "已撤销，原来的进度有变化。"
                    }
                    "open" -> {
                        activity = response.optJSONObject("activity")
                        prompt = response.optionalText("prompt")
                        response.optJSONObject("source")?.let { exit(); open(it) }
                    }
                    "mute" -> {
                        muted = muted + JSONObject().put("id", choice.getString("course_id"))
                            .put("course", choice.optString("course")).put("term", choice.optString("term"))
                        note = "已暂停这门课的接续建议，原定提醒不变。"
                    }
                    "later" -> { note = "3 小时内不再出现。"; undo = "undo_later" }
                    "dismiss" -> { note = "这条建议已收起。"; undo = "undo_dismiss" }
                }
            } catch (e: CancellationException) { throw e }
            catch (e: ApiRequestRejected) {
                if (e.status == 409) item = null
                error = e.message ?: "请重新核对这条建议。"
            } catch (_: Exception) { error = "连接中断，已保留原来的进度。请重试。" }
            finally { busy = false }
        }
    }

    val status: @Composable () -> Unit = {
        if (note.isNotBlank()) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(note, color = NextMuted, fontSize = 14.sp, modifier = Modifier.weight(1f))
            undo?.let { action -> if (item != null) TextButton(enabled = !busy, onClick = { act(action) }) { Text("撤销") } }
            CalmIcon("close", "关闭提示") { note = "" }
        }
        if (error.isNotBlank()) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(error, color = MaterialTheme.colorScheme.error, fontSize = 14.sp, modifier = Modifier.weight(1f))
            if (link == null && activity == null) TextButton(enabled = !busy, onClick = {
                hidden = false; restored = false; error = ""; cycle++
            }) { Text("重新查看") }
        }
        if (manual || place == NextPlace.Follow || (hidden && note.isNotBlank())) {
            if (muted.isNotEmpty()) Text("已暂停接续建议", fontWeight = FontWeight.Medium,
                modifier = Modifier.padding(top = 12.dp))
            muted.forEach { course ->
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(course.getString("course") + " · " + course.optString("term"), modifier = Modifier.weight(1f),
                        color = NextMuted, fontSize = 14.sp)
                    TextButton(enabled = !busy, onClick = { resume(course.getString("id")) }) { Text("恢复") }
                }
            }
        }
    }
    val show = item?.takeIf { suggestion ->
        !hidden && active && !suppressedDoubt(place,suggestion.optString("kind"),
            suggestion.optJSONObject("source")?.optionalText("recording_id"),questionRecordings)
    }
    if (active && !manual && !expanded && activity == null && prompt == null) {
        Column(Modifier.fillMaxWidth()) {
            if (link != null) {
                FilledTonalButton(onClick = { act("open") }, enabled = !busy && !client.chatBusy && !client.chatWaiting) {
                    Text(if (busy) "正在核对…" else link.optString("action") + " →")
                }
            } else if (show != null) {
                if (inline) NextCard(show, client, busy, !restored, ::act)
                else TextButton(onClick = { expanded = true }, modifier = Modifier.align(Alignment.CenterHorizontally)
                    .testTag("next-strip")) {
                    Text(listOfNotNull(show.optionalText("course"), show.getString("title"),
                        show.getInt("minutes").toString() + " 分钟 ›").joinToString(" · "),
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            } else if (place == NextPlace.Welcome && note.isBlank() && error.isBlank() && !loading) {
                Column(Modifier.fillMaxWidth().padding(vertical = 90.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("今天想聊点什么？", color = CalmMuted, fontSize = 17.sp)
                    if (!blocked) TextButton(onClick = { requested = true }) { Text("接着学") }
                }
            }
            status()
        }
    }
    if (requested) {
        StudyNow(client, NextPlace.Manual, open, compose = compose, ask = ask,
            close = { requested = false; cycle++ })
    } else if (week) {
        StudyWeek(client, open = { exit(); open(it) }, ask = { t, h -> exit(); ask(t, h) },
            back = { week = false; cycle++ })
    } else if (expanded || activity != null || prompt != null) {
        ModalBottomSheet(onDismissRequest = ::exit, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().testTag("study-next-dialog").imePadding().verticalScroll(rememberScrollState())
                .padding(start = 16.dp, end = 16.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(when {
                        activity?.optJSONObject("answer")?.has("correct") == true -> "回看作答"
                        activity != null -> "继续练习"
                        else -> "接着学"
                    }, fontSize = 19.sp,
                        fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    CalmIcon("close", "关闭接续") { exit() }
                }
                val task = activity
                val text = prompt
                when {
                    task != null -> StudySheet(client, task, open = { exit(); open(it) }, ask = { t, h -> exit(); ask(t, h) })
                    text != null -> {
                        Text(text.removePrefix("我想复习这个问题，请先给我一个思路。"))
                        TextButton(onClick = { exit(); compose(text) }) { Text("放进输入框") }
                    }
                    else -> {
                        if (manual) Row(verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("我有", color = NextMuted)
                            listOf(1, 5).forEach { n ->
                                FilterChip(selected = budget == n, enabled = !busy, onClick = {
                                    item = null; hidden = false; restored = false; note = ""; undo = null; budget = n; cycle++
                                }, label = { Text("$n 分钟") })
                            }
                        }
                        if (show != null) NextCard(show, client, busy, !manual && !restored, ::act)
                        else if (error.isBlank() && note.isBlank()) Text(when {
                            loading -> "在核对进度…"
                            blocked -> "考试期间先专心作答。"
                            budget == 1 -> "现在没有一分钟内适合接着做的事。"
                            else -> "暂时没有需要接着做的事，可以先歇一会儿。"
                        }, color = NextMuted)
                        status()
                        if (manual && !blocked) TextButton(onClick = { week = true }) { Text("查看近 7 天的练习 →") }
                    }
                }
            }
        }
    }
}
