package dev.learning.agent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import kotlin.math.roundToInt

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmReader(
    client: Client,
    initial: JSONObject,
    drafts: WorkspaceDrafts,
    back: () -> Unit,
    ask: (JSONObject) -> Unit,
    open: (JSONObject) -> Unit,
    studyAsk: StudyQuestion,
    markPage: (String, Int) -> Unit = { _, _ -> },
    resume: (() -> Unit)? = null,
) {
    if (initial.has("recording_id") && !initial.has("asset_id") && !initial.has("note_id")) {
        StudentWorkspace(client, initial, back, drafts, open, studyAsk)
        return
    }
    val scope = rememberCoroutineScope()
    val scroll = rememberScrollState()
    var noteKey by remember(initial) { mutableStateOf(initial.optString("note_id")) }
    val asset = initial.optString("asset_id")
    val initialName = initial.optString("name")
    val ext = initialName.substringAfterLast('.', "").lowercase()
    val isImageAsset = asset.isNotBlank() && noteKey.isBlank() && ext in setOf("jpg", "jpeg", "png", "webp", "gif", "bmp")
    val isPdfAsset = asset.isNotBlank() && noteKey.isBlank() && ext in setOf("pdf", "ppt", "pptx")

    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val draftKey = if (noteKey == "new") "new:" + initial.optString("course_id") else noteKey
    val initialDraft = remember { drafts.notes[draftKey] }
    val newId = remember { initialDraft?.original?.id ?: UUID.randomUUID().toString() }

    var page by rememberSaveable { mutableIntStateOf(initial.optInt("page", 1).coerceAtLeast(1)) }
    var totalPages by rememberSaveable { mutableIntStateOf(0) }
    var jumpRequest by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    var jumpSeq by remember { mutableIntStateOf(0) }
    var scrubbing by remember { mutableStateOf(false) }
    var scrubValue by remember { mutableFloatStateOf(page.toFloat()) }

    var note by remember { mutableStateOf<JSONObject?>(null) }
    var noteLoading by remember { mutableStateOf(noteKey.isNotBlank() && noteKey != "new") }
    var title by rememberSaveable { mutableStateOf(initialDraft?.title ?: initial.optString("draft_title")) }
    var content by rememberSaveable { mutableStateOf(initialDraft?.content ?: initial.optString("draft_content")) }
    var revision by rememberSaveable { mutableIntStateOf(initialDraft?.original?.revision ?: -1) }
    var editing by rememberSaveable { mutableStateOf(initialDraft != null || noteKey == "new") }
    var noteFontSize by rememberSaveable { mutableIntStateOf(16) }
    var noteScrollY by rememberSaveable { mutableIntStateOf(0) }
    var noteInitialScrollY by remember { mutableIntStateOf(0) }
    var outline by remember { mutableStateOf<List<NoteHeading>>(emptyList()) }
    var outlineOpen by remember { mutableStateOf(false) }
    var jumpHeading by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    var headingSeq by remember { mutableIntStateOf(0) }

    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf(false) }
    var tools by remember { mutableStateOf(false) }
    var jump by remember { mutableStateOf(false) }
    var targetPage by remember { mutableStateOf("") }
    var annotation by remember { mutableStateOf<String?>(null) }
    var annotationMeta by remember { mutableStateOf<JSONObject?>(null) }
    var versions by remember { mutableStateOf<List<JSONObject>?>(null) }
    var historical by remember { mutableStateOf<JSONObject?>(null) }
    var assignments by remember { mutableStateOf<List<JSONObject>?>(null) }
    var deleting by remember { mutableStateOf(false) }
    var previewDraft by rememberSaveable { mutableStateOf(false) }

    var scale by remember(page) { mutableFloatStateOf(1f) }
    var offset by remember(page) { mutableStateOf(Offset.Zero) }
    var retry by remember { mutableIntStateOf(0) }

    LaunchedEffect(editing) {
        if (!editing) withContext(Dispatchers.Main.immediate) { focus.clearFocus(); keyboard?.hide() }
    }

    var material by remember { mutableStateOf<JSONObject?>(null) }
    var bitmap by remember { mutableStateOf<android.graphics.Bitmap?>(null) }
    var conflict by remember { mutableStateOf(false) }
    var latest by remember { mutableStateOf<JSONObject?>(null) }
    val dirty = title != (note?.optString("title") ?: "") || content != (note?.optString("content") ?: "")

    fun association(): JSONObject {
        val s = JSONObject((note?.optJSONObject("source") ?: initial).toString())
        s.remove("note_title"); s.remove("asset_name")
        if (note != null) s.put("note_id", note!!.getString("id"))
        else if (noteKey.isNotBlank() && noteKey != "new") s.put("note_id", noteKey)
        if (asset.isNotBlank()) s.put("page", page)
        return s
    }

    var shownPdfPage by remember(asset) { mutableIntStateOf(0) }
    var selecting by remember { mutableStateOf(false) }
    var selectedRegion by remember(asset) { mutableStateOf(PdfRegion.from(initial.optJSONObject("workspace"))) }
    var pdfRevision by remember(asset) { mutableStateOf<String?>(null) }
    var positionPending by remember { mutableStateOf(false) }
    val canRemember = when {
        noteKey.isNotBlank() -> note?.optionalText("id") != null
        isImageAsset -> bitmap != null
        isPdfAsset -> shownPdfPage == page
        else -> material?.optInt("page") == page
    }
    fun savePosition() {
        if (!canRemember || scrubbing) return
        val s = association()
        val filtered = JSONObject()
        listOf("note_id", "asset_id", "course_id", "course", "name", "page", "recording_id", "segment").forEach {
            if (!s.isNull(it)) filtered.put(it, s.get(it))
        }
        val pos = if (noteKey.isNotBlank()) noteScrollY else scroll.value
        val displayTitle = note?.optString("title") ?: material?.optString("name") ?: initialName.ifBlank { "学习资料" }
        client.saveReadingPosition(filtered, displayTitle, pos) { positionPending = !it }
    }

    fun leave() {
        if (editing && dirty) confirm = true
        else { savePosition(); back() }
    }
    BackHandler { leave() }

    // Fetch note content
    LaunchedEffect(noteKey, retry) {
        if (noteKey.isNotBlank() && noteKey != "new") {
            noteLoading = true
            error = ""
            try {
                val n = try {
                    client.workspace("notes/$noteKey") as JSONObject
                } catch (e: java.io.IOException) {
                    if (e is SessionRejected || e is ApiRequestRejected) throw e
                    client.workspace("notes/$noteKey") as JSONObject
                }
                note = n
                val d = drafts.notes[noteKey]
                title = d?.title ?: n.getString("title")
                content = d?.content ?: n.getString("content")
                revision = d?.original?.revision ?: n.getInt("revision")
                if (d != null) editing = true
                val last = runCatching { client.apiCall("workspace/reading-state") as? JSONObject }.getOrNull()
                if (last?.optJSONObject("source")?.optString("note_id") == noteKey) {
                    noteInitialScrollY = last.optInt("position", 0)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                error = "笔记暂时无法读取，请稍后重试。"
            } finally {
                noteLoading = false
            }
        }
    }

    // Fetch image or plain text material (PDF uses ContinuousPdfView directly without slow page text polling!)
    LaunchedEffect(asset, page, retry, noteKey) {
        if (asset.isBlank() || noteKey.isNotBlank() || isPdfAsset) return@LaunchedEffect
        busy = true
        error = ""
        bitmap = null
        material = null
        try {
            if (isImageAsset) {
                bitmap = client.noteImage(asset)
            } else {
                val loaded = client.workspace("materials/$asset", page = page) as JSONObject
                material = loaded
                totalPages = loaded.optInt("pages", 1)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            error = "这份资料暂时无法读取，请重试。"
        } finally {
            busy = false
        }
    }

    // Persist reading position gently after scrolling/page change
    LaunchedEffect(noteScrollY, scroll.value, note?.optString("id"), page, canRemember, scrubbing) {
        if (!canRemember || scrubbing) return@LaunchedEffect
        delay(900)
        savePosition()
    }

    LaunchedEffect(title, content, editing) {
        if (editing && dirty) {
            drafts.notes[draftKey] = WorkspaceDrafts.NoteDraft(
                WorkspaceDrafts.Note(if (noteKey == "new") newId else noteKey, revision, note?.optString("title") ?: "", note?.optString("content") ?: ""),
                title, content, association(),
            )
        }
    }

    fun save(copy: Boolean = false) {
        if (busy || title.isBlank()) return
        busy = true; error = ""
        scope.launch {
            try {
                val body = JSONObject()
                    .put("title", if (copy) title.take(190) + " · 草稿副本" else title)
                    .put("content", content)
                val n = if (copy || (noteKey == "new" && note == null)) {
                    client.workspace(
                        "notes", "POST",
                        body.put("id", if (copy) UUID.randomUUID().toString() else newId)
                            .put("source", JSONObject().apply {
                                val course = association().optString("course_id")
                                if (course.isNotBlank()) put("course_id", course)
                            }),
                    )
                } else {
                    client.workspace("notes/${note?.optString("id") ?: noteKey}", "PUT", body.put("revision", revision))
                }
                note = n as JSONObject
                title = n.getString("title")
                revision = n.getInt("revision")
                drafts.notes.remove(draftKey)
                editing = false
                conflict = false
                if (copy) noteKey = n.getString("id")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ApiRequestRejected && e.status == 409) conflict = true
                error = e.message ?: "保存失败，内容已保留。"
            } finally {
                busy = false
            }
        }
    }

    fun update(work: suspend () -> Unit) {
        if (busy) return
        busy = true; error = ""
        scope.launch {
            try { work() } catch (e: CancellationException) { throw e }
            catch (e: Exception) { error = if (e is ApiRequestRejected) e.message.orEmpty() else "操作未完成，请重试。" }
            finally { busy = false }
        }
    }

    Column(Modifier.fillMaxSize().background(if (noteKey.isNotBlank() && !editing) Color(0xFFFFFEFA) else Color.White)) {
        val headerTitle = if (noteKey.isNotBlank()) {
            if (editing) (title.ifBlank { "新建笔记" })
            else (note?.optJSONObject("source")?.optString("course")?.takeIf { it.isNotBlank() } ?: initial.optString("course").ifBlank { "笔记" })
        } else {
            material?.optString("name") ?: initialName.ifBlank { "阅读资料" }
        }

        CalmHeader(headerTitle, ::leave) {
            if (isPdfAsset) TextButton(onClick = { selecting = !selecting }, enabled = !busy) {
                Text(if (selecting) "取消框选" else "框选")
            }
            if (noteKey.isNotBlank()) {
                if (note != null && !editing) CalmIcon("more", "笔记选项") { tools = true }
                TextButton(
                    onClick = { if (editing) save() else editing = true },
                    enabled = !busy && (note != null || noteKey == "new"),
                ) { Text(if (editing) "保存" else "编辑", fontSize = 14.sp) }
            }
        }

        if (selecting) Text("拖动框出要问的内容，选好后可以继续翻页。", color = CalmBlue, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 16.dp))
        else selectedRegion?.let { region ->
            Row(Modifier.padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically) {
                Text("已选第 ${region.page} 页的一处内容", Modifier.weight(1f), fontSize=13.sp, color=CalmBlue)
                TextButton(onClick={ jumpSeq++; jumpRequest=region.page to jumpSeq }){Text("定位")}
                CalmIcon("close","移除选区"){ selectedRegion=null }
            }
        }
        if (positionPending && canRemember) {
            Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("阅读位置还没同步。", Modifier.weight(1f), color = CalmMuted, fontSize = 13.sp)
                TextButton(onClick = ::savePosition) { Text("重试") }
            }
        }
        if (error.isNotBlank() && annotation == null) {
            Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(error, Modifier.weight(1f), color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                if (!editing) TextButton(onClick = { retry++ }) { Text("重试") }
            }
        }
        if (conflict) {
            Row(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(enabled = !busy, onClick = {
                    scope.launch {
                        try { latest = client.workspace("notes/${note?.optString("id") ?: noteKey}") as JSONObject }
                        catch (e: CancellationException) { throw e }
                        catch (e: Exception) { error = e.message ?: "最新版本暂时无法读取。" }
                    }
                }) { Text("对照最新版本") }
                TextButton(enabled = !busy, onClick = { save(copy = true) }) { Text("另存为新笔记") }
            }
        }
        if (busy || noteLoading) LinearProgressIndicator(Modifier.fillMaxWidth())

        if (!editing) note?.optJSONObject("source")?.let { src ->
            LinkedStudy(client, src, open = { savePosition(); open(it) }, ask = { text, hint -> savePosition(); studyAsk(text, hint) })
        }

        // Main Content Body
        if (noteKey.isNotBlank()) {
            if (editing) {
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll).padding(horizontal = 20.dp, vertical = 12.dp)) {
                    OutlinedTextField(
                        title, { if (it.length <= 200) title = it },
                        label = { Text("标题") }, modifier = Modifier.fillMaxWidth(),
                    )
                    Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilterChip(selected = !previewDraft, onClick = { previewDraft = false }, label = { Text("编辑正文") })
                        FilterChip(selected = previewDraft, onClick = { previewDraft = true }, label = { Text("排版预览") })
                    }
                    if (previewDraft) {
                        Box(Modifier.fillMaxWidth().heightIn(min = 360.dp, max = 560.dp)) {
                            NoteDocumentView(
                                title = title, course = "", content = content, fontSize = noteFontSize,
                                initialScrollY = 0, jumpToHeading = null, client = client,
                                onOutline = {}, onScroll = {},
                            )
                        }
                    } else {
                        OutlinedTextField(
                            content, { if (it.length <= 64000) content = it },
                            label = { Text("正文（支持 Markdown 与 LaTeX 公式）") },
                            modifier = Modifier.fillMaxWidth().padding(top = 8.dp), minLines = 10,
                        )
                    }
                    TextButton(onClick = { if (dirty) confirm = true else editing = false }) { Text("取消编辑") }
                }
            } else if (note != null) {
                // Zero-ANR single-WebView NoteDocumentView!
                NoteDocumentView(
                    title = note!!.getString("title"),
                    course = note?.optJSONObject("source")?.optString("course")?.takeIf { it.isNotBlank() } ?: initial.optString("course"),
                    content = note!!.getString("content"),
                    fontSize = noteFontSize,
                    initialScrollY = noteInitialScrollY,
                    jumpToHeading = jumpHeading,
                    client = client,
                    onOutline = { outline = it },
                    onScroll = { noteScrollY = it },
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                )
            } else {
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    Text(if (noteLoading) "正在读取笔记…" else "", fontSize = 14.sp, color = CalmMuted)
                }
            }
        } else if (isPdfAsset) {
            // Smooth Continuous Vertical Scroll PDF/PPT Viewer!
            ContinuousPdfView(
                client = client,
                assetId = asset,
                initialPage = page,
                jumpRequest = jumpRequest,
                onPageChanged = { p, rendered ->
                    shownPdfPage = if (rendered) p else 0
                    page = p
                    if (!scrubbing) scrubValue = p.toFloat()
                },
                onTotalPages = { total -> totalPages = total },
                selecting = selecting, region = selectedRegion,
                onSelect = { selectedRegion = it; selecting = false },
                onRevision = { pdfRevision = it },
                modifier = Modifier.weight(1f).fillMaxWidth(),
            )
        } else if (isImageAsset) {
            val image = bitmap
            BoxWithConstraints(
                Modifier.weight(1f).fillMaxWidth().background(Color(0xFF12151C)).clipToBounds(),
                contentAlignment = Alignment.Center,
            ) {
                if (image != null) {
                    val viewport = constraints
                    Image(
                        image.asImageBitmap(), initialName.ifBlank { "图片" },
                        Modifier.fillMaxSize().pointerInput(asset) {
                            detectTransformGestures { _, pan, zoom, _ ->
                                scale = (scale * zoom).coerceIn(1f, 4f)
                                val maxX = viewport.maxWidth * (scale - 1f) / 2f
                                val maxY = viewport.maxHeight * (scale - 1f) / 2f
                                val move = offset + pan
                                offset = Offset(move.x.coerceIn(-maxX, maxX), move.y.coerceIn(-maxY, maxY))
                            }
                        }.graphicsLayer(scaleX = scale, scaleY = scale, translationX = offset.x, translationY = offset.y),
                    )
                } else if (!busy) {
                    Text("图片无法预览", color = Color.White.copy(alpha = 0.7f))
                }
            }
        } else {
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll).padding(18.dp)) {
                material?.let { LearningText(it.optString("text")) }
            }
        }

        // Bottom Reader Controls
        if (!editing) {
            HorizontalDivider(color = Color(0xFFECEEF2))
            Column(Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 14.dp, vertical = 6.dp)) {
                // Draggable Page Scrubber for multi-page PDFs (instant jump across 353-page textbooks!)
                if (isPdfAsset && totalPages > 1) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(
                            onClick = { targetPage = page.toString(); jump = true },
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp),
                        ) {
                            Text("${if (scrubbing) scrubValue.roundToInt() else page} / $totalPages", fontSize = 12.sp)
                        }
                        Slider(
                            value = (if (scrubbing) scrubValue else page.toFloat()).coerceIn(1f, totalPages.toFloat()),
                            onValueChange = { scrubbing = true; scrubValue = it },
                            onValueChangeFinished = {
                                val target = scrubValue.roundToInt().coerceIn(1, totalPages)
                                scrubbing = false
                                page = target
                                jumpSeq++
                                jumpRequest = target to jumpSeq
                            },
                            valueRange = 1f..totalPages.toFloat(),
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
                if (resume != null) TextButton(onClick = resume) { Text("回到补读") }
                Row(
                    Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (noteKey.isNotBlank()) {
                            if (outline.isNotEmpty()) {
                                TextButton(onClick = { outlineOpen = true }) { Text("目录 (${outline.size})", fontSize = 13.sp) }
                            }
                            TextButton(onClick = { noteFontSize = when (noteFontSize) { 15 -> 17; 17 -> 19; else -> 15 } }) {
                                Text("Aa $noteFontSize", fontSize = 13.sp)
                            }
                        } else if (!isImageAsset) {
                            val capture by Recorder.captureState.collectAsState()
                            if (capture.phase == CapturePhase.IDLE) {
                                TextButton(enabled = !busy && canRemember && !scrubbing,
                                    onClick = { markPage(asset, page) }) { Text("这步没跟上", fontSize = 13.sp) }
                            } else ClassroomPageStep(client, asset, page, canRemember && !scrubbing)
                            TextButton(enabled = !busy && canRemember && !scrubbing, onClick = {
                                val selectedPage = page
                                update {
                                    val m = client.workspace("materials/$asset", page = selectedPage, annotationOnly = true) as JSONObject
                                    if (m.optInt("page") != selectedPage || m.optString("asset_id") != asset)
                                        throw java.io.IOException("课件页已变化，请重新打开批注。")
                                    annotationMeta = m
                                    annotation = m.optString("annotation").orEmpty()
                                }
                            }) { Text("本页批注", fontSize = 13.sp) }
                        }
                    }
                    TextButton(onClick = {
                        savePosition()
                        val s = JSONObject()
                        val a = association()
                        listOf("course", "course_id", "asset_id", "page", "recording_id", "segment", "start_ms").forEach { if (!a.isNull(it)) s.put(it, a.get(it)) }
                        if (note != null) {
                            s.put("note_id", note!!.getString("id"))
                            s.put("note_title", note!!.getString("title"))
                        }
                        if (asset.isNotBlank()) s.put("asset_name", material?.optString("name") ?: initialName)
                        if (isPdfAsset || noteKey.isBlank() && ext in setOf("txt", "md")) {
                            val selected = selectedRegion
                            val target = selected?.page ?: page
                            val at = page
                            val version = pdfRevision
                            update {
                                val snapshot = client.snapshot(asset, target, version, selected?.selection())
                                s.put("page",target).put("workspace_ref",snapshot.getString("workspace_ref"))
                                    .put("workspace",snapshot).put("resume_page",at)
                                s.remove("recording_id")
                                s.remove("segment")
                                ask(s)
                            }
                        } else ask(s)
                    }) { Text("问阿蓝 ↗", fontSize = 14.sp, fontWeight = FontWeight.Medium) }
                }
            }
        }
    }

    if (outlineOpen) {
        ModalBottomSheet(onDismissRequest = { outlineOpen = false }, containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 10.dp).verticalScroll(rememberScrollState())) {
                Text("本文目录", fontSize = 18.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(bottom = 12.dp))
                outline.forEach { item ->
                    Row(
                        Modifier.fillMaxWidth().clickable {
                            outlineOpen = false
                            headingSeq++
                            jumpHeading = item.index to headingSeq
                        }.padding(start = ((item.level - 1).coerceAtLeast(0) * 14).dp, top = 11.dp, bottom = 11.dp),
                    ) {
                        Text(
                            item.title,
                            fontSize = if (item.level <= 2) 15.sp else 14.sp,
                            fontWeight = if (item.level <= 2) FontWeight.Medium else FontWeight.Normal,
                            maxLines = 2, overflow = TextOverflow.Ellipsis,
                        )
                    }
                    HorizontalDivider(color = Color(0xFFF1F3F6))
                }
                Spacer(Modifier.height(20.dp))
            }
        }
    }

    if (jump) {
        val maxP = maxOf(totalPages, material?.optInt("pages") ?: 0)
        AlertDialog(
            onDismissRequest = { jump = false },
            title = { Text("跳到页码") },
            text = { OutlinedTextField(targetPage, { targetPage = it.filter(Char::isDigit).take(5) }, singleLine = true, label = { Text("页码（1 ~ $maxP）") }) },
            confirmButton = {
                TextButton(
                    enabled = targetPage.toIntOrNull() in 1..maxP,
                    onClick = {
                        val target = targetPage.toInt()
                        page = target
                        scrubValue = target.toFloat()
                        jumpSeq++
                        jumpRequest = target to jumpSeq
                        jump = false
                    },
                ) { Text("跳转") }
            },
            dismissButton = { TextButton(onClick = { jump = false }) { Text("取消") } },
        )
    }

    annotation?.let { draft ->
        val markedPage = annotationMeta?.getInt("page") ?: return@let
        AlertDialog(
            onDismissRequest = { if (!busy) annotation = null },
            title = { Text("第 $markedPage 页批注") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    annotationMeta?.optJSONArray("highlights")?.let { marks ->
                        if (marks.length() > 0) Column(Modifier.heightIn(max = 144.dp).verticalScroll(rememberScrollState())) {
                            repeat(marks.length()) { i ->
                                val mark = marks.getJSONObject(i)
                                Text(mark.optString("quote"), Modifier.background(Color(0xFFFFF2BD)), fontSize = 14.sp)
                                if (mark.optString("note").isNotBlank()) Text(mark.getString("note"), fontSize = 13.sp)
                            }
                        }
                    }
                    OutlinedTextField(draft, { if (it.length <= 8000) annotation = it }, enabled = !busy,
                        label = { Text("批注") }, minLines = 3)
                    if (busy) Text("正在同步批注，首次保存大文件可能需要一点时间。", fontSize = 13.sp)
                    if (draft.length >= 7800) Text("${draft.length} / 8000", fontSize = 13.sp)
                    if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                }
            },
            confirmButton = {
                TextButton(enabled = !busy, onClick = {
                    update {
                        val body = JSONObject().put("asset_id", asset).put("page", markedPage)
                            .put("version", annotationMeta?.getString("annotation_version"))
                            .put("content", draft)
                        client.workspace("annotation", "PUT", body)
                        annotation = null
                    }
                }) { Text("保存") }
            },
            dismissButton = { TextButton(enabled = !busy, onClick = { annotation = null }) { Text("取消") } },
        )
    }

    if (tools) {
        ModalBottomSheet(onDismissRequest = { tools = false }, containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().padding(20.dp)) {
                TextButton(enabled = !busy, onClick = { update { versions = (client.workspace("notes/$noteKey/history") as JSONArray).objects(); tools = false } }) { Text("历史版本") }
                TextButton(enabled = !busy, onClick = { update { assignments = (client.apiCall("classroom/courses") as JSONArray).objects(); tools = false } }) { Text("更改课程归属") }
                TextButton(onClick = { tools = false; deleting = true }) { Text("删除笔记", color = MaterialTheme.colorScheme.error) }
                Spacer(Modifier.height(16.dp))
            }
        }
    }

    versions?.let { list ->
        AlertDialog(
            onDismissRequest = { versions = null },
            title = { Text("历史版本") },
            text = {
                Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState())) {
                    if (list.isEmpty()) Text("暂无历史版本")
                    list.forEach { item ->
                        TextButton(enabled = !busy, onClick = {
                            update {
                                historical = client.workspace("notes/$noteKey/history/" + item.getInt("revision")) as JSONObject
                                versions = null
                            }
                        }) { Text(item.getString("title") + " · 版本 " + item.getInt("revision")) }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { versions = null }) { Text("关闭") } },
        )
    }

    historical?.let { old ->
        AlertDialog(
            onDismissRequest = { historical = null },
            title = { Text(old.getString("title")) },
            text = {
                Box(Modifier.fillMaxWidth().height(340.dp)) {
                    NoteDocumentView(
                        title = "", course = "", content = old.getString("content"), fontSize = 15,
                        initialScrollY = 0, jumpToHeading = null, client = client,
                        onOutline = {}, onScroll = {},
                    )
                }
            },
            confirmButton = {
                TextButton(enabled = !busy, onClick = {
                    update {
                        client.workspace("notes/$noteKey/restore", "POST", JSONObject().put("revision", old.getInt("revision")).put("expected_revision", revision))
                        historical = null; retry++
                    }
                }) { Text("恢复此版本") }
            },
            dismissButton = { TextButton(onClick = { historical = null }) { Text("取消") } },
        )
    }

    assignments?.let { list ->
        AlertDialog(
            onDismissRequest = { assignments = null },
            title = { Text("所属课程") },
            text = {
                Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState())) {
                    (listOf(JSONObject().put("id", JSONObject.NULL).put("name", "未归属课程")) + list).forEach { item ->
                        TextButton(enabled = !busy, onClick = {
                            update {
                                client.workspace("notes/$noteKey/assignment", "PATCH", JSONObject().put("course_id", item.get("id")))
                                assignments = null; retry++
                            }
                        }) { Text(item.getString("name")) }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { assignments = null }) { Text("关闭") } },
        )
    }

    if (deleting) {
        AlertDialog(
            onDismissRequest = { deleting = false },
            title = { Text("删除这篇笔记？") },
            confirmButton = {
                TextButton(enabled = !busy, onClick = {
                    update { client.workspace("notes/$noteKey", "DELETE"); drafts.notes.remove(draftKey); deleting = false; back() }
                }) { Text("删除") }
            },
            dismissButton = { TextButton(onClick = { deleting = false }) { Text("取消") } },
        )
    }

    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("有未保存的内容") },
            text = { Text("可以返回继续编辑，或者保留草稿后离开。") },
            confirmButton = { TextButton(onClick = { confirm = false; editing = false; back() }) { Text("保留草稿并离开") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("继续编辑") } },
        )
    }

    latest?.let { n ->
        AlertDialog(
            onDismissRequest = { latest = null },
            title = { Text("另一端的最新版本") },
            text = {
                Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
                    Text(n.getString("title"), fontWeight = FontWeight.SemiBold)
                    SelectionContainer { Text(n.getString("content")) }
                }
            },
            confirmButton = { TextButton(onClick = { latest = null }) { Text("返回草稿") } },
        )
    }
}
