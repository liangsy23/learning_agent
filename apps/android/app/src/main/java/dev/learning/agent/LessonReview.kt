package dev.learning.agent

import android.media.MediaPlayer
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import java.text.DateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

internal data class ReviewStart(
    val lesson: String = "",
    val mark: String = "",
    val asset: String = "",
    val page: Int = 1,
    val session: String? = null,
    val recording: String? = null,
    val offsetMs: Long? = null,
)

private val roles = linkedMapOf("primary" to "主教材", "supplement" to "补充教材",
    "slides" to "课堂讲义", "homework" to "作业", "notice" to "课程通知", "syllabus" to "教学大纲")
private val claimStates = mapOf("active" to "本次", "confirmed" to "你已确认", "conflict" to "有冲突",
    "unconfirmed" to "发言人待核对", "historic" to "往年", "superseded" to "已修订",
    "conditional" to "附有条件", "application" to "后续应用")

private fun stamp(ms: Long) = String.format(Locale.ROOT, "%d:%02d", ms / 60000, ms / 1000 % 60)

private fun JSONObject.pageTitle(): String {
    val page = getInt("page")
    val suffix = optString("name").substringAfterLast(".").lowercase()
    return when (suffix) {
        "ppt", "pptx" -> "幻灯片 $page"
        "pdf" -> (optionalText("printed_page")?.let { "印页 $it · " } ?: "") + "PDF $page"
        else -> "第 $page 页"
    }
}

@Composable
internal fun ReviewPicker(label: String, current: String, items: List<Pair<String, String>>,
                          enabled: Boolean = true, choose: (String) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(enabled = enabled && items.isNotEmpty(), onClick = { menu = true }) {
            Text(label + " · " + (items.find { it.first == current }?.second ?: "请选择") + " ▾")
        }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false },
            modifier = Modifier.heightIn(max = 350.dp).widthIn(max = 340.dp)) {
            items.forEach { (id, name) ->
                DropdownMenuItem(text = { Text(name) }, onClick = { menu = false; choose(id) })
            }
        }
    }
}

private data class Book(val role: String, val id: String = "", val offset: String = "") {
    fun json() = JSONObject().put("role", role).put("material_id", id).put("file_revision", id)
        .put("printed_offset", offset.toIntOrNull())
}

@Composable
private fun BookSelection(books: List<Book>, files: List<Pair<String, String>>, busy: Boolean,
                          change: (List<Book>) -> Unit, save: () -> Unit) {
    var show by remember { mutableStateOf(false) }
    TextButton(onClick = { show = !show }) { Text("教材、讲义与作业 · 已选 ${books.size} 份 " + if (show) "▴" else "▾") }
    if (!show) return
    Text("先把文件上传到同课资料。印页不确定就留空。")
    books.forEachIndexed { i, book ->
        fun replace(next: Book) = change(books.toMutableList().apply { set(i, next) })
        ReviewPicker("用途", book.role, roles.toList(), !busy) { replace(book.copy(role = it)) }
        ReviewPicker("资料", book.id, files, !busy) { replace(Book(book.role, it)) }
        Row {
            OutlinedTextField(book.offset, { replace(book.copy(offset = it)) }, Modifier.weight(1f),
                singleLine = true, label = { Text("PDF 页减印页") }, enabled = !busy)
            TextButton(onClick = { change(books.filterIndexed { k, _ -> i != k }) }, enabled = !busy) { Text("移除") }
        }
        HorizontalDivider()
    }
    Row {
        TextButton(enabled = !busy && books.size < 10, onClick = {
            change(books + Book(roles.keys.firstOrNull { name -> books.none { it.role == name } } ?: "supplement"))
        }) { Text("添加资料") }
        Button(enabled = !busy && books.all { it.id.isNotBlank() &&
            (it.offset.isBlank() || (it.offset.toIntOrNull() ?: 6001) in -6000..6000) }, onClick = save) {
            Text("保存资料")
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun LessonReview(client: Client, start: ReviewStart, close: () -> Unit,
                          open: (ReviewStart, JSONObject) -> Unit, ask: StudyQuestion) {
    var lessons by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var assets by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var id by remember { mutableStateOf(start.lesson) }
    var autoSave by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(true) }
    var retry by remember { mutableIntStateOf(0) }
    val date = remember { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT) }
    LaunchedEffect(retry) {
        loading = true
        error = ""
        try {
            assets = (client.apiCall("files") as JSONArray).objects()
            lessons = (client.apiCall("classroom/lessons") as JSONArray).objects().filterNot { it.optBoolean("cancelled") }
            val asset = assets.find { it.optString("id") == start.asset }
            val matching = lessons.filter { l ->
                asset != null && (l.optionalText("material_id") == start.asset ||
                    (asset.optionalText("course_id") == l.getString("course_id") &&
                        (asset.optionalText("lesson_id") ?: l.getString("id")) == l.getString("id")))
            }
            autoSave = matching.size == 1 && start.asset.isNotBlank()
            if (id.isBlank()) id = (matching.singleOrNull() ?: lessons.singleOrNull())?.getString("id").orEmpty()
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { error = e.message ?: "无法读取课次" }
        finally { loading = false }
    }
    ModalBottomSheet(onDismissRequest = close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp).imePadding().navigationBarsPadding()) {
            Row {
                Text("课堂疑点与补读", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = close) { Text("关闭") }
            }
            when {
                loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                error.isNotEmpty() -> {
                    Text(error, color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = { retry++ }) { Text("重试") }
                }
                lessons.isEmpty() -> Text("暂无可用课次，请先在课表里添加。")
                else -> {
                    ReviewPicker("课次", id, lessons.map { lesson ->
                        lesson.getString("id") to (lesson.getString("course") + " · " +
                            date.format(Date(lesson.getLong("starts") * 1000)))
                    }) { autoSave = false; id = it }
                    val lesson = lessons.find { it.getString("id") == id }
                    if (lesson == null) Text("请选择标记所属的课次。")
                    else key(id) {
                        val files = assets.filter { a ->
                            (a.optionalText("lesson_id") ?: id) == id &&
                                (a.optionalText("course_id") == lesson.getString("course_id") ||
                                    a.getString("id") == lesson.optionalText("material_id")) &&
                                a.optString("name").substringAfterLast(".").lowercase() in listOf("pdf","md","txt","ppt","pptx")
                        }.map { it.getString("id") to it.getString("name") }
                        LessonBody(client, lesson, files,
                            if (id == start.lesson || start.lesson.isEmpty()) start else ReviewStart(),
                            autoSave, open, ask)
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun LessonBody(client: Client, lesson: JSONObject, files: List<Pair<String, String>>,
                       start: ReviewStart, autoSave: Boolean, open: (ReviewStart, JSONObject) -> Unit, ask: StudyQuestion) {
    val scope = rememberCoroutineScope()
    val id = lesson.getString("id")
    val root = "classroom/lessons/$id"
    var marks by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var books by remember { mutableStateOf<List<Book>>(emptyList()) }
    var revision by remember { mutableIntStateOf(0) }
    var active by remember { mutableStateOf(start.mark) }
    var plan by remember { mutableStateOf<JSONObject?>(null) }
    var quiz by remember { mutableStateOf<JSONObject?>(null) }
    var issued by remember { mutableStateOf("") }
    var explanation by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var notice by remember { mutableStateOf("") }
    var editing by remember { mutableStateOf(false) }
    var form by remember { mutableStateOf(start.asset.isNotBlank() || start.offsetMs != null) }
    var asset by remember { mutableStateOf(files.find { it.first == start.asset }?.first ?:
        lesson.optionalText("material_id") ?: files.firstOrNull()?.first.orEmpty()) }
    var page by remember { mutableStateOf(start.page.toString()) }
    val ids = remember { mutableMapOf<String, String>() }
    val audio = remember { arrayOfNulls<MediaPlayer>(1) }
    fun stop() { audio[0]?.release(); audio[0] = null }
    DisposableEffect(Unit) { onDispose { stop() } }
    fun run(block: suspend () -> Unit) {
        if (busy) return
        busy = true; error = ""; notice = ""
        scope.launch {
            try { block() }
            catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                if (e is ApiRequestRejected && e.status in listOf(403,404,409)) {
                    plan = null; quiz = null; stop()
                }
                error = e.message ?: "暂时离线，请重试。"
            } finally { busy = false }
        }
    }
    suspend fun show(mark: String, session: String? = null) {
        stop(); plan = null; quiz = null; issued = ""; explanation = ""; active = mark; editing = false
        if (mark.isBlank()) { form = true; return }
        if (marks.find { it.getString("mark_id") == mark }?.optBoolean("unavailable") == true) {
            form = true; editing = true; notice = "原页已移走，请校正。"; return
        }
        plan = client.apiCall("classroom/marks/$mark/route", "POST", JSONObject().put("session", session)) as JSONObject
    }
    suspend fun refresh(wanted: String = active, session: String? = null) {
        val data = client.apiCall("$root/reading") as JSONObject
        revision = data.getInt("revision")
        books = data.getJSONArray("sources").objects().map {
            Book(it.getString("role"), it.getString("material_id"), it.optionalText("printed_offset") ?: "")
        }
        marks = (client.apiCall("$root/marks") as JSONArray).objects()
        show((marks.find { it.getString("mark_id") == wanted } ?: marks.firstOrNull())?.getString("mark_id").orEmpty(), session)
    }
    suspend fun save(correct: Boolean) {
        val body = JSONObject().put("material_id", asset).put("file_revision", asset).put("page", page.toInt())
        val row = if (correct) {
            val current = marks.first { it.getString("mark_id") == active }
            client.apiCall("classroom/marks/$active", "PATCH", body.put("revision", current.getInt("revision")))
        } else {
            body.put("recording_id", start.recording).put("offset_ms", start.offsetMs)
            val signature = body.toString()
            body.put("mark_id", ids.getOrPut(signature) { UUID.randomUUID().toString() })
            client.apiCall("$root/marks", "PUT", body).also { ids.remove(signature) }
        } as JSONObject
        form = false
        refresh(row.getString("mark_id"))
        notice = "疑点已保存"
    }
    LaunchedEffect(Unit) {
        run {
            refresh(session = start.session)
            if (autoSave && files.any { it.first == start.asset } && start.asset == asset && !editing) save(false)
        }
    }
    fun play(at: Long) {
        val rec = plan?.getJSONObject("mark")?.optionalText("recording_id") ?: return
        stop()
        audio[0] = client.playCitation(Citation(rec, at, lesson.getString("course"), "", null, "")) {
            error = "原声无法播放，请刷新或检查网络。"
        }
    }
    suspend fun action(kind: String, body: JSONObject): JSONObject {
        val current = requireNotNull(plan)
        body.put("kind", kind).put("version", current.getString("version")).put("session", current.optionalText("session"))
        val signature = active + body.toString()
        body.put("request_id", ids.getOrPut(signature) { UUID.randomUUID().toString() })
        val result = client.apiCall("classroom/marks/$active/action", "POST", body) as JSONObject
        ids.remove(signature)
        return result
    }
    val entry = ReviewStart(lesson = id, mark = active, session = plan?.optionalText("session"))
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
    if (notice.isNotBlank()) Text(notice, color = CalmBlue)
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        BookSelection(books, files, busy, { books = it }) {
            run {
                val rows = JSONArray().apply { books.forEach { put(it.json()) } }
                client.apiCall("$root/reading", "PUT", JSONObject().put("revision", revision).put("sources", rows))
                refresh(); notice = "资料已保存，已重新定位。"
            }
        }
        if (marks.isNotEmpty()) ReviewPicker("疑点", active, marks.map { mark ->
            val file = files.find { it.first == mark.optionalText("material_id") }?.second
            mark.getString("mark_id") to if (mark.optBoolean("unavailable")) "原页已移走"
            else "$file · 第 ${mark.getInt("page")} 页 · " +
                if (mark.isNull("offset_ms")) "只标页" else stamp(mark.getLong("offset_ms"))
        }, !busy) { run { form = false; show(it) } }
        Row {
            TextButton(enabled = !busy, onClick = { editing = false; form = true }) { Text("新增疑点") }
            if (active.isNotEmpty()) TextButton(enabled = !busy, onClick = {
                val current = marks.firstOrNull { it.getString("mark_id") == active }
                asset = current?.optionalText("material_id") ?: asset
                page = (current?.optInt("page", 1) ?: 1).toString(); editing = true; form = true
            }) { Text("校正页码") }
            TextButton(enabled = !busy, onClick = { run { refresh() } }) { Text("刷新补读") }
        }
        if (form) {
            if (files.isEmpty()) Text("请先在这门课下上传讲义。")
            else {
                Text(if (editing) "只更正页码，保留原始点击。" else if (start.offsetMs != null)
                    "关联原声 " + stamp(start.offsetMs) else "只标页，不关联录音。")
                ReviewPicker("原页", asset, files, !busy) { asset = it }
                OutlinedTextField(page, { page = it }, singleLine = true, label = { Text("物理页") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                Button(enabled = !busy && files.any { it.first == asset } &&
                    (page.toIntOrNull() ?: 0) in 1..6000, onClick = { run { save(editing) } }) {
                    Text(if (editing) "保存校正" else "保存疑点")
                }
            }
        }
        plan?.let { p ->
            key(p.getString("version")) {
                LessonPlan(p, busy, explanation, ::play, ::stop,
                    choose = { run { show(active, it) } },
                    explain = { run {
                        val mark = p.getJSONObject("mark")
                        val body = JSONObject().put("asset_id", mark.getString("material_id")).put("page", mark.getInt("page"))
                        val result = client.workspace("classroom-step", "POST", body) as JSONObject
                        explanation = result.optionalText("explanation") ?: result.optString("reason")
                    } },
                    confirm = { claim -> run {
                        action("confirm", JSONObject().put("claim_id", claim)); show(active, entry.session)
                    } },
                    request = { kind, payload, callback -> run { callback(action(kind, payload)) } },
                    open = { link ->
                        open(entry, JSONObject().put("asset_id", link.getString("material_id"))
                            .put("name", link.getString("name")).put("page", link.getInt("page"))
                            .put("course_id", lesson.getString("course_id")).put("course", lesson.getString("course")))
                    },
                    practice = { item -> run {
                        issued = action("quiz", JSONObject().put("action", item.getString("action"))
                            .put("link_id", item.getString("link_id"))).getString("activity_id")
                        quiz = client.workspace("activities/$issued") as JSONObject
                    } },
                    receipt = { notice = it })
            }
        }
        if (quiz == null && issued.isNotBlank()) TextButton(enabled = !busy,
            onClick = { run { quiz = client.workspace("activities/$issued") as JSONObject } }) { Text("重取已生成的题") }
        quiz?.let { PracticeCard(client, it, { target -> open(entry, target) }, ask = ask) }
        Spacer(Modifier.height(16.dp))
    }
}

@Composable
private fun LessonPlan(plan: JSONObject, busy: Boolean, explanation: String,
                       play: (Long) -> Unit, stop: () -> Unit, choose: (String) -> Unit,
                       explain: () -> Unit, confirm: (String) -> Unit,
                       request: (String, JSONObject, (JSONObject) -> Unit) -> Unit,
                       open: (JSONObject) -> Unit, practice: (JSONObject) -> Unit,
                       receipt: (String) -> Unit) {
    val mark = plan.getJSONObject("mark")
    if (!mark.isNull("recording_id")) {
        val audio = mark.optJSONObject("audio")
        Row {
            TextButton(onClick = { play(audio?.getLong("start_ms") ?: mark.getLong("offset_ms")) }) {
                Text("回听原声 · " + stamp(mark.getLong("offset_ms")))
            }
            TextButton(onClick = stop) { Text("停止播放") }
        }
        if (audio == null) Text("附近还没有可核对的转写。")
        else audio.getJSONArray("context").objects().forEach { line ->
            TextButton(onClick = { play(line.getLong("start_ms")) }) {
                Text(stamp(line.getLong("start_ms")) + "  " + line.getString("text"),
                    color = if (line.getInt("segment") == audio.getInt("segment")) CalmBlue
                        else MaterialTheme.colorScheme.onSurface)
            }
        }
        val refs = audio?.optJSONArray("links")?.objects().orEmpty()
        if (refs.isNotEmpty()) {
            var showRefs by remember { mutableStateOf(false) }
            TextButton(onClick = { showRefs = !showRefs }) { Text("这段原声涉及的资料（" + refs.size + "）") }
            if (showRefs) refs.forEach { link ->
                OutlinedButton(enabled = !busy, onClick = {
                    request("open", JSONObject().put("link_id", link.getString("link_id")), open)
                }) { Text(link.getString("name") + " · " + link.pageTitle()) }
            }
        }
    }
    Text((plan.optionalText("topic") ?: "这一页") + " · 补读路线", style = MaterialTheme.typography.titleMedium)
    TextButton(enabled = !busy, onClick = explain) { Text("讲讲这一页") }
    if (explanation.isNotBlank()) Text(inlineText(explanation))
    val sessions = plan.getJSONArray("sessions")
    if (sessions.length() > 1) ReviewPicker("考核场次", plan.optionalText("session") ?: "",
        List(sessions.length()) { sessions.getString(it) to sessions.getString(it) }, !busy, choose)
    val claims = plan.getJSONArray("requirements").objects()
    var expanded by remember { mutableStateOf(claims.any { it.optString("status") in listOf("conflict", "unconfirmed") }) }
    if (claims.isNotEmpty()) TextButton(onClick = { expanded = !expanded }) { Text("本课要求与依据") }
    if (expanded) claims.forEach { claim ->
        val status = claim.getString("status")
        val prefix = if (claim.isNull("required")) "" else if (claim.getBoolean("required")) "要求" else "不要求"
        Text(listOfNotNull(claimStates[status], claim.optionalText("session"), prefix + claim.getString("label")).joinToString(" · "))
        Text("“" + claim.getString("quote") + "”", style = MaterialTheme.typography.bodyMedium)
        if (claim.getString("source") == "audio" && !claim.isNull("start_ms")) {
            TextButton(onClick = { play(claim.getLong("start_ms")) }) { Text("回听 " + stamp(claim.getLong("start_ms"))) }
        } else Text((roles[claim.optString("source")] ?: "资料") + " · 第 ${claim.optInt("page")} 页")
        if (!claim.isNull("required") && status in listOf("conflict","unconfirmed")) {
            OutlinedButton(enabled = !busy, onClick = { confirm(claim.getString("claim_id")) }) { Text("确认以这条为准") }
        }
    }
    val gaps = plan.getJSONArray("gaps")
    repeat(gaps.length()) { Text(gaps.getString(it), style = MaterialTheme.typography.bodyMedium) }
    plan.getJSONArray("steps").objects().forEachIndexed { index, step ->
        val links = step.getJSONArray("links").objects()
        HorizontalDivider()
        Text("${index + 1}. " + step.getString("label") + " · " + links.first().getString("name"),
            style = MaterialTheme.typography.titleMedium)
        Text(step.getString("why") + "  " + step.getString("stop"))
        val prefix = if (step.getString("role") == "resume") "返回 " else ""
        links.forEach { link ->
            val linkId = link.getString("link_id")
            fun ref() = JSONObject().put("link_id", linkId)
            key(linkId) {
                var details by remember { mutableStateOf(false) }
                var existing by remember { mutableStateOf<JSONObject?>(null) }
                var draft by remember { mutableStateOf("") }
                Row {
                    OutlinedButton(enabled = !busy, onClick = { request("open", ref(), open) }) { Text(prefix + link.pageTitle()) }
                    TextButton(onClick = { details = !details }) { Text("出处与批注") }
                }
                if (details) {
                    if (link.optBoolean("ocr")) Text("以下为识别文字")
                    Text(link.optionalText("excerpt") ?: "此页暂无文字，请打开原页看图。")
                    TextButton(enabled = !busy, onClick = { request("annotation", ref()) { existing = it } }) {
                        Text(if (existing == null) "追加批注" else "重取原批注")
                    }
                    existing?.let { original ->
                        Text(original.optionalText("annotation") ?: "本页还没有批注")
                        OutlinedTextField(draft, { draft = it.take(2000) }, label = { Text("追加内容") }, enabled = !busy)
                        Button(enabled = !busy && draft.isNotBlank(), onClick = {
                            request("annotate", ref().put("content", draft)
                                .put("annotation_version", original.getString("annotation_version"))) {
                                draft = ""; existing = null; receipt("已写回 " + link.pageTitle())
                            }
                        }) { Text("写回原页") }
                    }
                }
            }
        }
    }
    plan.getJSONArray("practice").objects().forEach { item ->
        Button(enabled = !busy, onClick = { practice(item) }) { Text("练习 · " + item.getString("label")) }
    }
}
