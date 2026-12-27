package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

internal val studyNames = mapOf("quiz" to "单选练习", "graph" to "知识图谱", "layers" to "分层讲解", "worked" to "例题拆解",
    "socratic" to "引导提问", "contrast" to "易混点对比", "review" to "考前速览", "flashcards" to "记忆卡", "lab" to "实验记录核对")

internal typealias StudyQuestion = (String, JSONObject) -> Unit
internal val Client.canAskStudy get() = chatLoaded && !chatBusy && !chatWaiting && !chatNeedsRefresh && !chatRunning

private val pale = Color(0xFFF2F6FD)
private val navy = Color(0xFF254C86)

@Composable
internal fun StudyPager(index: Int, count: Int, unit: String, busy: Boolean = false, move: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        TextButton(enabled = !busy && count > 1, onClick = { move((index + count - 1) % count) }) { Text("上一$unit") }
        Text("${index+1} / $count", color = CalmMuted, fontSize = 14.sp)
        TextButton(enabled = !busy && count > 1, onClick = { move((index + 1) % count) }) { Text("下一$unit") }
    }
}

@Composable
private fun StudyTip(text: String) {
    Box(Modifier.fillMaxWidth().background(pale, RoundedCornerShape(13.dp)).padding(13.dp)) {
        LearningText(text)
    }
}

private fun JSONObject.triple() = listOf("start", "relation", "end").joinToString(" → ") { getString(it) }

@Composable
private fun GraphRelation(edge: JSONObject, reveal: (() -> Unit)? = null) {
    Column(Modifier.fillMaxWidth().background(pale, RoundedCornerShape(16.dp)).padding(13.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(7.dp)) {
        Surface(shape = RoundedCornerShape(12.dp), color = navy) {
            Text(edge.getString("start"), Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                color = Color.White, fontWeight = FontWeight.SemiBold)
        }
        Text("↓  " + edge.getString("relation"), color = navy, fontSize = 14.sp)
        if (reveal != null) {
            OutlinedButton(onClick = reveal) { Text("想好了，查看结果") }
        } else Surface(shape = RoundedCornerShape(12.dp), color = Color.White, border = BorderStroke(1.dp, Color(0xFFBCD2F5))) {
            Text(edge.getString("end"), Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                fontWeight = FontWeight.SemiBold, color = navy)
        }
    }
}

@Composable
private fun GraphRecall(edges: List<JSONObject>, start: Int, selected: (Int) -> Unit, exit: () -> Unit) {
    var position by rememberSaveable { mutableIntStateOf(0) }
    val total = edges.size
    val index = (start + position) % total
    val edge = edges[index]
    var shown by rememberSaveable(position) { mutableStateOf(false) }
    fun move(value: Int) {
        position = value
        selected((start + value) % total)
    }
    // A reverse-layout chat can reposition a shrinking card under its composer.
    // Keep the whole study screen stable and cover earlier solutions until exit.
    Dialog(onDismissRequest = exit, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize().testTag("graph-recall"), color = Color.White) {
            Column(Modifier.fillMaxWidth().safeDrawingPadding().padding(20.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("图谱回想", Modifier.weight(1f), color = navy, fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
                    TextButton(onClick = exit) { Text("退出回想") }
                }
                StudyPager(position, total, "条") { move(it) }
                key(position) {
                    Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(18.dp)) {
                        Spacer(Modifier.height(7.dp))
                        Text(if (shown) "核对一下刚才的判断" else "先在心里补全这条关系", color = CalmMuted)
                        GraphRelation(edge, if (shown) null else ({ shown = true }))
                        if (shown) {
                            edge.optionalText("why")?.let { LearningText(it) }
                            edge.optionalText("evidence")?.let {
                                Text("原句", fontWeight = FontWeight.Medium, color = navy)
                                Text(it, color = CalmMuted)
                            }
                            Button(onClick = {
                                if (position == edges.lastIndex) exit() else move(position + 1)
                            }, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) {
                                Text(if (position == edges.lastIndex) "结束回想" else "回想下一条")
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun GraphSheet(client: Client, item: JSONObject, open: (JSONObject) -> Unit, ask: StudyQuestion,
                       initial: Int, save: Boolean) {
    val id = item.getString("id")
    val p = item.getJSONObject("product")
    val edges = p.getJSONArray("edges").objects()
    if (p.optString("basis") == "general") Text("按主题梳理，未引用课件。", color = CalmMuted, fontSize = 13.sp)
    if (edges.isEmpty()) {
        Text("暂时没有可展开的关系。", color = CalmMuted)
        return
    }
    val progress = item.optJSONObject("edge_progress")
    val marks = progress?.optJSONObject("labels")
    val suggested = progress?.optInt("suggested", -1)?.takeIf { it in edges.indices }
    var index by rememberSaveable(id, initial) {
        mutableIntStateOf(initial.takeIf { it in edges.indices } ?: suggested ?: 0)
    }
    var overview by rememberSaveable(id) { mutableStateOf(false) }
    val edge = edges[index]
    val hint = JSONObject().put("activity_id", id).put("edge_index", index)
    val source = item.getJSONObject("source")
    val canAsk = client.canAskStudy && !source.optBoolean("unavailable") && !source.optBoolean("changed")
    var showQuote by rememberSaveable(id, index) { mutableStateOf(false) }
    var recallFrom by rememberSaveable(id) { mutableIntStateOf(-1) }
    if (recallFrom in edges.indices) {
        GraphRecall(edges, recallFrom, selected = { index = it }, exit = { recallFrom = -1 })
    }
    ViewRelations(edges) { overview = true }
    if (marks != null) {
        marks.optionalText(index.toString())?.let { Text(it, color = navy, fontSize = 14.sp) }
        if (suggested != null && index != suggested) TextButton(onClick = { index = suggested }) {
            Text("回到" + marks.getString(suggested.toString()) + "的关系 →", color = CalmBlue)
        }
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) { StudyPager(index, edges.size, "条") { index = it } }
        TextButton(onClick = { recallFrom = index; overview = false; showQuote = false }) {
            Text("遮住结果")
        }
    }
    GraphRelation(edge)
    val quote = edge.optionalText("evidence")
    edge.optionalText("why")?.let { LearningText(it) }
    if (quote != null) {
        TextButton(onClick = { showQuote = !showQuote }) { Text(if (showQuote) "收起原句" else "核对原句") }
        if (showQuote) Text(quote, color = Color(0xFF394E6C), modifier = Modifier.padding(horizontal = 8.dp))
    } else if (!source.optBoolean("unavailable") && !source.optBoolean("changed") && p.optString("basis") != "general") {
        Text("这条关系没有可核对的原句。", color = CalmMuted, fontSize = 13.sp)
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Button(enabled = canAsk, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue),
            onClick = { ask("就“" + edge.getString("start") + "”这条关系，考我一道单选题", hint) }) { Text("考我这条") }
        TextButton(enabled = canAsk, onClick = {
            ask("解释这个关系成立的条件，举个例子。" + edge.triple(), hint.put("explain", true))
        }) { Text("讲解这条") }
    }
    val links = item.optJSONArray("edge_links")?.optJSONArray(index)?.objects().orEmpty()
    if (links.isNotEmpty()) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            links.filter { it.optInt("index", -1) in edges.indices }.forEach { link ->
                Surface(onClick = { index = link.getInt("index"); showQuote = false },
                    color = pale, shape = RoundedCornerShape(11.dp), border = BorderStroke(1.dp, Color(0xFFDCE6F6))) {
                    Text(link.getString("title") + "　" + link.getString("node") + " ↗",
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        fontSize = 14.sp, color = navy)
                }
            }
        }
    }
    if (save && !source.optBoolean("unavailable")) StudyNoteButton(client, item, edge.getString("start") + " · " + edge.getString("end"),
        listOfNotNull("## " + edge.triple(), edge.optionalText("why"), quote?.let { "> " + it.replace("\n", "\n> ") })
            .joinToString("\n\n"), open, index)
    if (overview) StudyPanel("知识图谱", { overview = false }) {
        RelationMap(edges, p.optString("focus"), index, marks) { chosen ->
            index = chosen
            showQuote = false
            overview = false
        }
    }
    if (p.optInt("omitted") > 0) Text("已略去 ${p.optInt("omitted")} 条未能核对的关系。", fontSize = 13.sp, color = CalmMuted)
}

private fun JSONObject.progressVersion() = optJSONObject("answer")?.optInt("revision") ?: optJSONArray("answer")?.length() ?: 0

@Composable
private fun FlashcardSheet(item: JSONObject, busy: Boolean, rate: (JSONObject, (JSONObject) -> Unit) -> Unit) {
    val id = item.getString("id")
    val cards = item.getJSONObject("product").getJSONArray("cards").objects()
    if (cards.isEmpty()) return
    fun remaining(v: JSONObject) = cards.indices.filter { v.optJSONObject("answer")?.optJSONObject("remembered")?.optBoolean(it.toString()) != true }
    val todo = remaining(item)
    var index by rememberSaveable(id) {
        val marked = item.optJSONObject("answer")?.optJSONObject("remembered")
        mutableIntStateOf(todo.firstOrNull { marked?.has(it.toString()) == true } ?: todo.firstOrNull() ?: 0)
    }
    var back by rememberSaveable(id, index) { mutableStateOf(false) }
    fun mark(known: Boolean) {
        val body = JSONObject().put("revision", item.progressVersion()).put("index", index).put("remembered", known)
        rate(body) { next ->
            val rest = remaining(next)
            if (rest.isNotEmpty()) {
                back = false
                index = rest.firstOrNull { it > index } ?: rest.first()
            }
        }
    }
    StudyPager(index, cards.size, "张", busy) { index = it }
    Text(if (todo.isEmpty()) "本轮完成" else "还剩 ${todo.size} 张", color = CalmMuted, fontSize = 14.sp)
    StudyTip(cards[index].getString("front"))
    if (back) {
        LearningText(cards[index].getString("back"))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Button(enabled = !busy, onClick = { mark(true) }, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) { Text("想起来了") }
            TextButton(enabled = !busy, onClick = { mark(false) }) { Text("再看一遍") }
        }
    } else TextButton(enabled = !busy, onClick = { back = true }) { Text("翻看背面") }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun StudyPanel(title: String, dismiss: () -> Unit, content: @Composable () -> Unit) {
    ModalBottomSheet(onDismissRequest = dismiss, containerColor = Color.White,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(start = 18.dp, end = 18.dp, bottom = 24.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween) {
                Text(title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, modifier = Modifier.weight(1f))
                TextButton(onClick = dismiss) { Text("收起") }
            }
            content()
        }
    }
}

@Composable
internal fun RawTable(table: JSONObject) {
    val labels = table.getJSONArray("labels")
    var expanded by rememberSaveable { mutableStateOf(false) }
    TextButton(onClick = { expanded = !expanded }) {
        Text(if (expanded) "收起原始数据" else if (table.optBoolean("truncated")) "核对原始数据（节选）" else "核对原始数据")
    }
    if (!expanded) return
    val sample = table.getJSONArray("rows").objects()
    val focus = table.optJSONArray("focus")?.let { array ->
        (0 until array.length()).map { array.getInt(it) }.toSet()
    }.orEmpty()
    var all by rememberSaveable { mutableStateOf(false) }
    val rows = if (all || focus.isEmpty()) sample else sample.filter { it.getInt("line") in focus }
    // Keep column positions stable even when a cell is blank.
    val columns = maxOf(labels.length(), rows.maxOfOrNull { it.getJSONArray("values").length() } ?: 0).coerceAtMost(32)
    StudyPanel("实验记录 · 原始数据", { expanded = false }) {
        if (focus.isNotEmpty() && focus.size < sample.size) TextButton(onClick = { all = !all }) {
            Text(if (all) "只看待核对行及相邻数据" else if (table.optBoolean("truncated")) "展开更多样本行" else "显示全部行")
        }
        Column(Modifier.horizontalScroll(rememberScrollState())) {
            for (n in -1 until rows.size) {
                val row = rows.getOrNull(n)
                val values = row?.getJSONArray("values") ?: labels
                val check = row?.optBoolean("check") == true
                val color = if (n < 0) pale else if (check) Color(0xFFFFF5E5) else Color.White
                Row(Modifier.background(color)) {
                    val label = row?.getInt("line")?.toString() ?: "行"
                    Text(if (check) "$label · 核对" else label, Modifier.width(100.dp).padding(6.dp),
                        color = if (check) Color(0xFF933D1B) else CalmMuted, fontSize = 14.sp)
                    repeat(columns) { i ->
                        Text(values.optString(i).ifBlank { "空" }, Modifier.width(88.dp).padding(6.dp),
                            color = if (n < 0) navy else Color.DarkGray, fontSize = 14.sp)
                    }
                }
                HorizontalDivider()
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WorkedSheet(item: JSONObject, busy: Boolean, save: (Int) -> Unit) {
    val id = item.getString("id")
    val p = item.getJSONObject("product")
    val steps = p.getJSONArray("steps").objects()
    val saved = item.optJSONObject("answer")?.optInt("revealed") ?: 0
    var opened by rememberSaveable(id) { mutableIntStateOf(0) }
    val count = maxOf(opened, saved)
    var position by rememberSaveable(id) { mutableIntStateOf(-1) }
    var hintStep by rememberSaveable(id) { mutableIntStateOf(-1) }
    fun reveal(n: Int) {
        opened = n
        save(n)
    }
    fun showAll() {
        position = steps.size
        if (count < steps.size) reveal(steps.size)
    }
    LearningText(p.getString("problem"))
    HorizontalDivider()
    if (count < steps.size) {
        Text("想一想第 " + (count+1) + " 步 · 共 " + steps.size + " 步",
            modifier = Modifier.testTag("worked-synced-$id-$saved"), color = navy, fontSize = 14.sp)
        LearningText(steps[count].getString("question"))
    } else {
        Text("怎么检验", color = navy, fontWeight = FontWeight.Medium)
        StudyTip(p.getString("check"))
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (count < steps.size) {
            Button(enabled = !busy, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue), onClick = {
                position = count
                reveal(count+1)
            }) { Text("看这一步") }
            if (steps[count].optString("hint").isNotBlank()) {
                TextButton(onClick = { position = count; hintStep = count }) { Text("先看提示") }
            }
        }
        if (count in 1 until steps.size) TextButton(onClick = { position = count-1 }) { Text("回看上一步") }
        TextButton(enabled = !busy, onClick = { showAll() }) {
            Text(if (count == steps.size) "回看全过程" else "展开全部")
        }
    }
    if (!busy && opened > saved) {
        TextButton(onClick = { save(opened) }) { Text("重试同步阅读进度") }
    }
    if (position < 0) return
    val all = position == steps.size
    val title = if (all) "例题全过程" else "第 " + (position+1) + " 步 · 共 " + steps.size + " 步"
    StudyPanel(title, { position = -1 }) {
        key(position) {
            Column(Modifier.fillMaxWidth().testTag("worked-panel-$id"), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (all) LearningText(p.getString("problem"))
                val range = if (all) steps.indices else position..position
                for (n in range) {
                    val step = steps[n]
                    if (all) {
                        HorizontalDivider()
                        Text("第 " + (n+1) + " 步", color = CalmBlue, fontWeight = FontWeight.Medium)
                    }
                    LearningText(step.getString("question"))
                    if (n < count) {
                        Box(Modifier.testTag("worked-answer-$id")) { StudyTip(step.getString("result")) }
                        LearningText(step.getString("reason"))
                    } else {
                        val hint = step.optString("hint")
                        if (hint.isNotBlank() && hintStep == n) StudyTip(hint)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Button(enabled = !busy, onClick = { reveal(n+1) },
                                colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) { Text("看这一步") }
                            if (hint.isNotBlank() && hintStep != n) {
                                TextButton(onClick = { hintStep = n }) { Text("先看提示") }
                            }
                        }
                    }
                }
                if (count == steps.size && (all || position == steps.lastIndex)) {
                    Text("怎么检验", color = navy, fontWeight = FontWeight.Medium)
                    LearningText(p.getString("check"))
                }
                if (!all && position < count && position < steps.lastIndex) {
                    Button(onClick = { position++ }, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) {
                        Text("想想下一步")
                    }
                }
            }
        }
    }
}

private fun studySections(item: JSONObject): List<Pair<String, String>> {
    val p = item.getJSONObject("product")
    return when (item.getString("kind")) {
        "layers" -> buildList {
            add("直观理解" to p.getString("intuition"))
            add("概念原理" to p.getString("principle"))
            if (p.optString("summary").isNotBlank()) add("一句话总结" to p.getString("summary"))
            add("迁移应用" to p.getString("transfer"))
        }
        "worked" -> listOf("题目" to p.getString("problem")) +
            p.getJSONArray("steps").objects().mapIndexed { index, step ->
                (index+1).toString() + ". " + step.getString("question") to
                    step.getString("result") + "\n\n" + step.getString("reason")
            } + listOf("怎么检验" to p.getString("check"))
        "review" -> p.getJSONArray("points").objects().map {
            it.getString("concept") to it.getString("essential") + "\n\n自检 · " + it.getString("question")
        }
        "contrast" -> p.getJSONArray("differences").objects().map {
            it.getString("aspect") to listOf("left","right").joinToString("\n\n") { key -> p.getString(key) + " · " + it.getString(key) }
        } + ("怎么区分" to p.getString("takeaway"))
        "lab" -> listOf("observed" to "已有记录", "check" to "建议核对").mapNotNull { (k, name) ->
            val list = p.getJSONArray(k)
            if (list.length() > 0) name to (0 until list.length()).joinToString("\n\n") { list.getString(it) } else null
        } + ("接下来" to p.getString("next_step"))
        "flashcards" -> p.getJSONArray("cards").objects().map { it.getString("front") to it.getString("back") }
        "socratic" -> listOf("问题" to p.getString("question")) + item.optJSONArray("answer")?.objects().orEmpty().map {
            "我的思路" to listOf("text", "feedback", "question").joinToString("\n\n") { k -> it.getString(k) }
        }
        else -> emptyList()
    }
}

@Composable
internal fun StudySheet(client: Client, activity: JSONObject, open: (JSONObject) -> Unit,
                        ask: StudyQuestion = client::askStudy, initialEdge: Int = -1, step: String = "",
                        save: Boolean = true, changed: (JSONObject) -> Unit = {}) {
    val id = activity.getString("id")
    val kind = activity.getString("kind")
    if (kind == "quiz") {
        PracticeCard(client, activity, open, step, ask, save)
        return
    }
    val name = studyNames[kind] ?: "学习活动"
    var item by remember(id) { mutableStateOf(activity) }
    LaunchedEffect(activity) { if (activity.progressVersion() >= item.progressVersion()) item = activity }
    val source = item.getJSONObject("source")
    val sections = remember(item) { studySections(item) }
    val scope = rememberCoroutineScope()
    var busy by remember(id) { mutableStateOf(false) }
    var error by remember(id) { mutableStateOf("") }
    var opinion by rememberSaveable(id) { mutableStateOf("") }
    fun update(action: String, data: JSONObject, complete: (JSONObject) -> Unit) {
        if (busy) return
        busy = true
        error = ""
        val path = "activities/$id"
        scope.launch {
            try {
                val next = client.workspace("$path/$action", "POST", data) as JSONObject
                item = next
                changed(next)
                complete(next)
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) {
                error = "进度还没确认，请核对后再试。"
                try {
                    val latest = client.workspace(path) as JSONObject
                    item = latest
                    changed(latest)
                    if (action == "reply" && latest.optJSONArray("answer")?.optJSONObject(data.getInt("turn"))?.optString("text") == opinion) {
                        error = ""
                        complete(latest)
                    }
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { error = "还没有连上，已保留这里的内容。" }
            } finally { busy = false }
        }
    }
    Surface(shape = RoundedCornerShape(20.dp), color = Color.White, border = BorderStroke(1.dp, Color(0xFFDEE5EF)),
        modifier = Modifier.fillMaxWidth().testTag("study-$kind-$id")) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(name, color = CalmBlue, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.width(8.dp))
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) { StudyLocation(source, open) }
            }
            if (source.optBoolean("changed")) Text("原笔记有更新，这里保留之前的学习记录。", color = CalmMuted, fontSize = 13.sp)
            if (kind == "lab") item.getJSONObject("product").optJSONObject("table")?.let { RawTable(it) }
            when (kind) {
                "graph" -> GraphSheet(client, item, open, ask, initialEdge, save)
                "worked" -> WorkedSheet(item, busy) { n -> update("reveal", JSONObject().put("count", n)) {} }
                "flashcards" -> FlashcardSheet(item, busy) { body, done -> update("recall", body, done) }
                "socratic" -> {
                    val turns = item.optJSONArray("answer")?.objects().orEmpty()
                    LearningText(item.getJSONObject("product").getString("question"))
                    turns.forEach {
                        StudyTip(it.getString("text"))
                        LearningText(it.getString("feedback"))
                        LearningText(it.getString("question"))
                    }
                    if (turns.size < 10) {
                        OutlinedTextField(opinion, { if (it.length <= 1200) opinion = it }, enabled = !busy, minLines = 2, maxLines = 5,
                            modifier = Modifier.fillMaxWidth(), label = { Text("你的想法") })
                        Button(enabled = !busy && opinion.isNotBlank(), onClick = {
                            update("reply", JSONObject().put("turn", turns.size).put("text", opinion)) { opinion = "" }
                        }, colors = ButtonDefaults.buttonColors(containerColor = CalmBlue)) {
                            Text(if (busy) "正在读你的思路…" else "继续讨论")
                        }
                    }
                }
                else -> sections.forEachIndexed { i, (label, content) ->
                    var expanded by rememberSaveable(id, i) { mutableStateOf(i == 0 || kind == "lab" || kind == "contrast") }
                    HorizontalDivider()
                    TextButton(onClick = { expanded = !expanded }, contentPadding = PaddingValues(4.dp)) {
                        Text((if (expanded) "▾  " else "▸  ") + label, fontWeight = FontWeight.Medium, color = navy)
                    }
                    if (expanded) LearningText(content)
                }
            }
            if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 14.sp)
            if (kind != "graph") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (kind != "lab" && !source.optBoolean("unavailable") && !source.optBoolean("changed")) TextButton(enabled = !busy && client.canAskStudy, onClick = {
                        ask(if (kind == "worked") "用相同原理换个条件，考我一道单选题" else "就刚才的内容考我一道单选题",
                            JSONObject().put("activity_id", id))
                    }) { Text(if (kind == "worked") "换条件试一题" else "考我一下") }
                    if (save && !source.optBoolean("unavailable")) StudyNoteButton(client, item, (source.optionalText("name") ?: source.optionalText("attachment_name") ?: "自习") + " · " + name,
                        sections.joinToString("\n\n") { (title, content) -> "## $title\n\n$content" }, open)
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun LinkedStudy(client: Client, source: JSONObject, open: (JSONObject) -> Unit, ask: StudyQuestion) {
    val id = source.optionalText("activity_id") ?: return
    val scope = rememberCoroutineScope()
    var busy by remember(id) { mutableStateOf(false) }
    var error by remember(id) { mutableStateOf("") }
    var item by remember(id) { mutableStateOf<JSONObject?>(null) }
    TextButton(enabled = !busy, onClick = {
        busy = true
        error = ""
        scope.launch {
            try { item = client.workspace("activities/$id") as JSONObject }
            catch (e: CancellationException) { throw e }
            catch (_: Exception) { error = "原学习活动暂时打不开，笔记仍可阅读。" }
            finally { busy = false }
        }
    }, modifier = Modifier.padding(horizontal = 12.dp)) {
        Text(if (busy) "正在读取…" else if (!source.isNull("edge_index")) "回到这条关系 ↗" else "继续原学习活动 ↗", color = CalmBlue)
    }
    if (error.isNotEmpty()) Text(error, color = CalmMuted, modifier = Modifier.padding(horizontal = 20.dp))
    item?.let { current ->
        ModalBottomSheet(onDismissRequest = { item = null }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(14.dp)) {
                StudySheet(client, current, open, ask, initialEdge = source.optInt("edge_index", 0), save = false)
            }
        }
    }
}


@Composable
internal fun StudyMaterials(client: Client, message: ChatMessage, materials: List<JSONObject>,
                            ask: StudyQuestion, openFile: (JSONObject) -> Unit) {
    if (materials.isEmpty()) return
    Text(message.data.optString("material_prompt", message.text))
    materials.forEach { material ->
        val number = material.getInt("index")
        val file = material.getString("id")
        val name = material.getString("name")
        val course = material.optString("course").takeUnless { material.isNull("course") }
        val term = material.optString("term").takeUnless { material.isNull("term") }
        val page = material.optInt("page")
        Surface(shape = RoundedCornerShape(14.dp), color = Color(0xFFF2F6FC)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                TextButton(enabled = client.canAskStudy, modifier = Modifier.weight(1f).testTag("select-material-$number"),
                    onClick = {
                        ask("用第 $number 份 · " + (course ?: name),
                            JSONObject().put("material_run", message.runId).put("asset_id", file))
                    }) {
                    Column(Modifier.weight(1f)) {
                        Text("$number · $name", color = Color(0xFF1B2F4B), fontSize = 15.sp)
                        Text(listOfNotNull(course ?: "未归入课程", term, formatSize(material.optLong("size"))).joinToString(" · "),
                            color = Color(0xFF526480), fontSize = 13.sp)
                    }
                    Text("用这份", color = CalmBlue)
                }
                if (page > 0) TextButton(onClick = {
                    openFile(JSONObject().put("asset_id", file).put("name", name)
                        .put("page", page).apply {
                            if (!material.isNull("course_id")) put("course_id", material.getString("course_id"))
                        })
                }) { Text("预览 ↗", color = CalmBlue) }
            }
        }
    }
}
