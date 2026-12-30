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
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.TextRange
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

internal fun workbookSelection(asset:String, name:String, page:Int, courseId:String?, selection:JSONObject):JSONObject {
    val source=JSONObject().put("asset_id",asset).put("page",page).put("name",name)
        .put("selection",selection).put("course_id",courseId?.takeIf{it.isNotBlank()})
    val result=JSONObject().put("source",source)
    if(selection.optString("kind")=="text")result.put("text",selection.getString("text"))
    return result
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmReader(
    client: Client,
    initial: JSONObject,
    drafts: WorkspaceDrafts,
    back: () -> Unit,
    returnLabel: String,
    ask: (JSONObject) -> Unit,
    companionVisible:Boolean=false,
    closeCompanion:()->Unit={},
    open: (JSONObject) -> Unit,
    studyAsk: StudyQuestion,
    book: ((JSONObject)->Unit)?=null,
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
    val draftKey = if (noteKey == "new") "new:" + initial.optString("course_id") +
        (initial.optionalText("asset_id")?.let { ":$it:" + initial.optInt("page",1) } ?: "") else noteKey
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
    var savingNote by remember { mutableStateOf(false) }
    var leaveAfterSave by remember { mutableStateOf(false) }
    var tools by remember { mutableStateOf(false) }
    var jump by remember { mutableStateOf(false) }
    var targetPage by remember { mutableStateOf("") }
    var annotation by remember { mutableStateOf<String?>(null) }
    var latestAnnotation by remember { mutableStateOf<JSONObject?>(null) }
    var selectionDialog by remember { mutableStateOf<JSONObject?>(null) }
    var highlights by remember(asset) { mutableStateOf(emptyList<JSONObject>()) }
    var highRevision by remember(asset) { mutableIntStateOf(0) }
    var undoRevision by remember(initial) { mutableIntStateOf(initial.optInt("undo_revision",-1)) }
    var removedNote by remember { mutableStateOf<String?>(null) }
    val viewport = remember(asset) { JSONObject() }
    var savedExcerpt by remember { mutableStateOf<JSONObject?>(null) }
    val sideKey = "reading:$asset"
    var sideOpen by rememberSaveable(asset) { mutableStateOf(false) }
    LaunchedEffect(asset,highRevision) {
        if (isPdfAsset) try { highlights = (client.workspace("materials/$asset/highlights") as JSONArray).objects() }
        catch(e:CancellationException){throw e}
        catch(_:Exception){ /* A failed annotation request must not block local PDF reading. */ }
    }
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
    var selecting by rememberSaveable(asset) { mutableStateOf(false) }
    var selectedRegion by rememberSaveable(asset, stateSaver = androidx.compose.runtime.saveable.Saver<PdfRegion?, FloatArray>(
        save = { r -> r?.let { floatArrayOf(it.page.toFloat(), it.x, it.y, it.w, it.h) } ?: floatArrayOf() },
        restore = { a -> if (a.size == 5) PdfRegion(a[0].toInt(),a[1],a[2],a[3],a[4]) else null }
    )) { mutableStateOf(PdfRegion.from(initial.optJSONObject("workspace") ?: initial.takeIf{it.optBoolean("preview")})) }
    var pdfRevision by remember(asset) { mutableStateOf<String?>(null) }
    val local=androidx.compose.ui.platform.LocalContext.current
    val paper=remember(asset,pdfRevision,client.paperOwner){
        if(isPdfAsset && !pdfRevision.isNullOrBlank() && client.paperOwner.isNotEmpty())
            PaperInk(local.applicationContext,client.paperOwner,asset,pdfRevision!!) else null
    }
    var pen by rememberSaveable(asset){mutableStateOf("")}
    // A reference opened from history is just a visual marker, never a fresh question.
    var boxId by rememberSaveable(asset){mutableStateOf("")}
    LaunchedEffect(client.lastConsumedRef,boxId) {
        if(boxId.isNotBlank() && client.lastConsumedRef==boxId){selectedRegion=null;boxId=""}
    }
    val courseForPaper = initial.optionalText("course_id")
    val pageFromBox: (PdfRegion?) -> JSONObject = { box ->
        val material=JSONObject().put("revision",pdfRevision)
        if(box!=null && paper!=null)material.put("selection",paper.selection(box))
        JSONObject().put("_paper",true).put("_box",boxId).put("workspace",material)
            .put("asset_id",asset).put("asset_name",initialName)
            .put("course_id",courseForPaper).put("page",box?.page?:page)
            .put("resume_page",box?.page?:page).put("resume_viewport",JSONObject(viewport.toString()))
    }
    fun pageQuestion()=pageFromBox(selectedRegion?.takeIf{boxId.isNotBlank()})
    LaunchedEffect(companionVisible,boxId,page,paper?.version,pdfRevision,client.lastConsumedRef) {
        if(companionVisible && paper!=null && (boxId.isBlank() || boxId!=client.lastConsumedRef))
            client.chatContext=pageQuestion()
    }
    var positionPending by remember { mutableStateOf(false) }
    val canRemember = when {
        noteKey.isNotBlank() -> note?.optionalText("id") != null
        isImageAsset -> bitmap != null
        isPdfAsset -> shownPdfPage == page
        else -> material?.optInt("page") == page
    }
    LaunchedEffect(canRemember, page, pdfRevision, noteLoading) {
        if (!canRemember || !initial.has("_action") || noteLoading) return@LaunchedEffect
        val confirmed=when{
            isPdfAsset -> pdfRevision
            noteKey.isNotBlank() -> null
            else -> runCatching { (client.workspace("materials/$asset/revision") as JSONObject).getString("revision") }.getOrNull()
        }
        if(isPdfAsset && confirmed==null)return@LaunchedEffect
        withFrameNanos { }
        client.actionReady(initial,page,confirmed)
    }
    val displayTitle = note?.optString("title") ?: material?.optString("name") ?: initialName.ifBlank { "学习资料" }
    val savePosition: () -> Unit = save@{
        if (!canRemember || scrubbing) return@save
        val s = association()
        val filtered = JSONObject()
        listOf("note_id", "asset_id", "course_id", "course", "name", "page", "recording_id", "segment").forEach {
            if (!s.isNull(it)) filtered.put(it, s.get(it))
        }
        val pos = if (noteKey.isNotBlank()) noteScrollY else scroll.value
        client.saveReadingPosition(filtered, displayTitle, pos) { positionPending = !it }
    }

    fun leave() {
        if (sideOpen) { sideOpen=false; focus.clearFocus(); keyboard?.hide() }
        else if (latest != null) latest = null
        else if (savingNote) leaveAfterSave = true
        else if (editing && dirty) confirm = true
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
                revision = d?.original?.revision?.takeIf { it >= 0 } ?: n.getInt("revision")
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
        if (busy || title.isBlank() || (noteKey != "new" && (note == null || revision < 0))) return
        val submittedTitle = title
        val submittedContent = content
        busy = true; savingNote = true; error = ""
        scope.launch {
            try {
                val body = JSONObject()
                    .put("title", if (copy) submittedTitle.take(190) + " · 草稿副本" else submittedTitle)
                    .put("content", submittedContent)
                val n = if (copy || (noteKey == "new" && note == null)) {
                    client.workspace(
                        "notes", "POST",
                        body.put("id", if (copy) UUID.randomUUID().toString() else newId)
                            .put("source", JSONObject().apply {
                                val origin = association()
                                for (field in listOf("course_id","asset_id","page","recording_id","segment","link_id"))
                                    if (!origin.isNull(field)) put(field,origin.get(field))
                            }),
                    )
                } else {
                    client.workspace("notes/${note?.optString("id") ?: noteKey}", "PUT", body.put("revision", revision))
                }
                note = n as JSONObject
                revision = n.getInt("revision")
                drafts.notes.remove(draftKey)
                conflict = false
                latest = null
                noteKey = n.getString("id")
                // A reply only commits the draft that was sent. Retain edits made in flight.
                if (title == submittedTitle) title = n.getString("title")
                if (content == submittedContent) content = n.getString("content")
                editing = title != n.getString("title") || content != n.getString("content")
                if (editing) {
                    drafts.notes[noteKey] = WorkspaceDrafts.NoteDraft(
                        WorkspaceDrafts.Note(noteKey, revision, n.getString("title"), n.getString("content")),
                        title, content, association(),
                    )
                    confirm = leaveAfterSave
                } else if (leaveAfterSave) {
                    savePosition()
                    back()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ApiRequestRejected && e.status == 409) conflict = true
                error = e.message ?: "保存失败，内容已保留。"
            } finally {
                leaveAfterSave = false
                savingNote = false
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
            if (editing) (if(noteKey=="new") "新建笔记" else "编辑笔记")
            else (note?.optJSONObject("source")?.optString("course")?.takeIf { it.isNotBlank() } ?: initial.optString("course").ifBlank { "笔记" })
        } else {
            material?.optString("name") ?: initialName.ifBlank { "阅读资料" }
        }

        CalmHeader(headerTitle, ::leave, returnLabel) {
            if (isPdfAsset) {
                TextButton(onClick={pen="";selecting=!selecting},enabled=!busy && paper!=null) {
                    Text(if (selecting)"取消" else "框选")
                }
                if(paper!=null)CalmIcon("edit",if(pen.isEmpty())"手写" else "收起手写"){
                    selecting=false;pen=if(pen.isEmpty())"#235BD5" else ""
                }
                TextButton(enabled=paper!=null&&!busy,onClick={
                    if(companionVisible) closeCompanion()
                    else {savePosition();selecting=false;pen="";ask(pageQuestion())}
                }){Text(if(companionVisible)"收起" else "问阿蓝")}
            }
            if (noteKey.isNotBlank()) {
                if (note != null && !editing) CalmIcon("more", "笔记选项") { tools = true }
                TextButton(
                    onClick = {
                        if (editing) save()
                        else if (noteKey == "new" || (note != null && revision >= 0)) editing = true
                    },
                    enabled = !busy && (noteKey == "new" || (note != null && revision >= 0)),
                ) { Text(if (editing) "保存" else "编辑", fontSize = 14.sp) }
            }
        }

        initial.optionalText("book_excerpt")?.takeIf { initial.optInt("page",1)==page }?.let { excerpt ->
            var expanded by remember(initial) { mutableStateOf(false) }
            TextButton(onClick={expanded=!expanded}){Text(if(expanded)"收起作业选文" else "查看作业选文")}
            if(expanded)SelectionContainer{
                Text(excerpt,Modifier.heightIn(max=128.dp).verticalScroll(rememberScrollState()).padding(horizontal=16.dp))
            }
        }
        if(pen.isNotBlank()&&paper!=null){
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal=10.dp),verticalAlignment=Alignment.CenterVertically){
                for((code,label) in listOf("#235BD5" to "蓝笔","#C6392F" to "红笔","erase" to "擦除")){
                    TextButton(onClick={pen=code},colors=ButtonDefaults.textButtonColors(
                        contentColor=if(code=="erase")CalmMuted else Color(android.graphics.Color.parseColor(code)),
                        containerColor=if(pen==code)Color(0xffedf3ff) else Color.Transparent)){Text(label)}
                }
                TextButton(enabled=paper.canUndo(page),onClick={paper.undo(page)}){Text("撤销")}
                TextButton(onClick={pen=""}){Text("完成")}
                Text("保存在本机",color=CalmMuted,fontSize=12.sp)
            }
            if(paper.warning.isNotEmpty())Text(paper.warning,color=MaterialTheme.colorScheme.error)
        }
        if (selecting) Text("拖动框出要问的地方，只用于下一问。", color = CalmBlue, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 16.dp))
        else if(pen.isBlank())selectedRegion?.let { region ->
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically) {
                Text("第 ${region.page} 页选区", fontSize=13.sp, color=CalmBlue)
                TextButton(enabled=!busy, onClick={update{
                    selectionDialog = client.snapshot(asset,region.page,pdfRevision,region.selection())
                }}){Text("选字与摘录")}
                TextButton(enabled=!busy, onClick={update{
                    selectionDialog = client.snapshot(asset,region.page,pdfRevision,region.selection()).put("highlight",true)
                }}){Text("保存高亮")}
                TextButton(onClick={ jumpSeq++; jumpRequest=region.page to jumpSeq }){Text("定位")}
                if(book!=null)TextButton(onClick={
                    savePosition()
                    book(workbookSelection(asset,initialName,region.page,association().optionalText("course_id"),region.selection()))
                }){Text("放进作业")}
                CalmIcon("close","移除选区"){ selectedRegion=null;boxId="" }
            }
        }
        if (positionPending && canRemember) {
            Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("阅读位置还没同步。", Modifier.weight(1f), color = CalmMuted, fontSize = 13.sp)
                TextButton(onClick = savePosition) { Text("重试") }
            }
        }
        if (error.isNotBlank() && annotation == null) {
            Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(error, Modifier.weight(1f), color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                if (!editing) TextButton(onClick = { retry++ }) { Text("重试") }
            }
        }
        if (conflict && editing) {
            val remote = latest
            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    if (remote == null) {
                        TextButton(enabled = !busy, onClick = {
                            focus.clearFocus()
                            keyboard?.hide()
                            update {
                                latest = client.workspace("notes/${note?.optString("id") ?: noteKey}") as JSONObject
                            }
                        }) { Text("对照最新版本") }
                        TextButton(enabled = !busy, onClick = { save(copy = true) }) { Text("另存为新笔记") }
                    } else {
                        Text("另一端的最新版本", Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
                        TextButton(onClick = { latest = null }) { Text("返回草稿") }
                    }
                }
                if (remote != null) {
                    Column(Modifier.fillMaxWidth().heightIn(max = 144.dp)
                        .background(Color(0xfff2f5f9), RoundedCornerShape(12.dp))
                        .verticalScroll(rememberScrollState()).padding(12.dp)) {
                        Text(remote.getString("title"), fontWeight = FontWeight.SemiBold)
                        SelectionContainer { Text(remote.getString("content")) }
                    }
                }
            }
        }
        if (busy || noteLoading) LinearProgressIndicator(Modifier.fillMaxWidth())

        if (!editing && undoRevision >= 0 && note?.optionalText("id") == noteKey && note?.optInt("revision") == undoRevision) {
            Row {
                TextButton(enabled=!busy,onClick={update{
                    client.apiCall("workspace/notes/$noteKey","DELETE",query="expected_revision" to undoRevision.toString())
                    undoRevision=-1
                    removedNote=noteKey
                }}){Text("已保存 · 撤销本次写入")}
                TextButton(onClick={undoRevision=-1}){Text("保留")}
            }
        }
        if (!editing) note?.optJSONObject("source")?.let { src ->
            if(src.optionalText("asset_id")!=null) TextButton(onClick={update{
                val ref=src.optionalText("snapshot_id")
                val target=if(ref!=null)client.openSnapshot(ref) else JSONObject(src.toString()).apply{remove("note_id")}
                savePosition();open(target)
            }}){Text("查看出处 · 第 "+src.optInt("page",1)+" 页")}
            LinkedStudy(client, src, open = { savePosition(); open(it) }, ask = { text, hint -> savePosition(); studyAsk(text, hint) })
        }

        if (!editing) note?.optJSONArray("additions")?.objects()?.takeIf{it.isNotEmpty()}?.let{ entries->
            var selected by remember(noteKey,revision){mutableIntStateOf(0)}
            var showList by remember{mutableStateOf(false)}
            var showLinks by remember{mutableStateOf(false)}
            val item=entries.getOrElse(selected){entries.first()}
            val from=item.getJSONObject("source")
            val links=from.optJSONArray("links")?.objects().orEmpty()
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically){
                if(entries.size>1)Box{
                    TextButton(onClick={showList=true}){Text("添加记录 ↓")}
                    DropdownMenu(expanded=showList,onDismissRequest={showList=false}){
                        entries.forEachIndexed{i,entry->
                            val ref=entry.getJSONObject("source")
                            DropdownMenuItem(text={ Text((if(i==0)"最近 · " else "")+ref.optString("name",entry.optString("title"))+
                                if(ref.has("number"))" 第 "+ref.optInt("number")+" 页" else "") },
                                onClick={selected=i;showList=false})
                        }
                    }
                }
                if(book!=null && from.has("book_id"))TextButton(onClick={
                    savePosition()
                    book(JSONObject().put("id",from.getString("book_id")).put("pageId",from.getString("page_id")))
                }){Text("原作业 · "+from.optString("name").take(16)+" · 第 "+from.optInt("number")+" 页")}
                if(links.isNotEmpty())Box{
                    TextButton(onClick={showLinks=true}){Text("查看依据 · "+links.size)}
                    DropdownMenu(expanded=showLinks,onDismissRequest={showLinks=false}){
                        links.forEach{l->DropdownMenuItem(text={Text(l.getString("label"))},
                            onClick={showLinks=false;savePosition();open(l.getJSONObject("source"))})}
                    }
                }
                if(item.optBoolean("intact"))TextButton(enabled=!busy,onClick={update{
                    val n=client.apiCall("workspace/note-additions/"+item.getString("id")+"/undo","POST",JSONObject()) as JSONObject
                    check(n.optString("id")==noteKey)
                    note=n;revision=n.getInt("revision");title=n.getString("title");content=n.getString("content")
                }}){Text("撤销这次添加",color=CalmMuted)}
                else Text("内容已变动，请在原文核对",color=CalmMuted,fontSize=13.sp)
            }
        }

        // Main Content Body
        if (noteKey.isNotBlank()) {
            if (editing) {
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll).padding(horizontal = 20.dp, vertical = 12.dp)) {
                    if(!previewDraft)OutlinedTextField(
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
                        NoteEditor(client, content, {content=it}, explain={spoken->
                            val draft = listOf(client.chatDraft,spoken).filter{it.isNotBlank()}.distinct().joinToString("\n\n")
                            if (draft.length > 16000) {
                                error="请先缩短所选内容或对话草稿，合计最多 16000 字。"
                            } else {
                                drafts.notes[draftKey] = WorkspaceDrafts.NoteDraft(
                                    WorkspaceDrafts.Note(if (noteKey == "new") newId else noteKey, revision,
                                        note?.optString("title") ?: "", note?.optString("content") ?: ""),
                                    title, content, association())
                                client.chatDraft=draft
                                client.chooseMode(LearningMode.Feynman)
                                ask(JSONObject().put("course_id",association().optionalText("course_id")))
                            }
                        })
                    }
                    TextButton(enabled = !savingNote, onClick = { if (dirty) confirm = true else editing = false }) { Text("取消编辑") }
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
                selecting = selecting, region = selectedRegion, highlights = highlights, paper=paper,pen=if(paper!=null)pen else "",
                resumeViewport = initial.optJSONObject("resume_viewport"),
                onViewport = { value -> value.keys().forEach { key -> viewport.put(key,value.get(key)) } },
                onSelect = { box ->
                    selectedRegion=box;selecting=false;boxId=java.util.UUID.randomUUID().toString()
                    savePosition();ask(pageFromBox(box))
                },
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

        if (sideOpen && !editing) drafts.notes[sideKey]?.let { draft ->
            // The draft owns its original page. Scrolling the PDF must not rebind it.
            InlineReaderNote(draft,busy,{drafts.notes[sideKey]=it},{
                sideOpen=false;focus.clearFocus();keyboard?.hide()
            },{
                update {
                    val payload=JSONObject().put("id",draft.original.id).put("title",draft.title)
                        .put("content",draft.content).put("source",draft.source)
                    savedExcerpt=client.workspace("notes","POST",payload) as JSONObject
                    drafts.notes.remove(sideKey)
                    sideOpen=false;focus.clearFocus();keyboard?.hide()
                }
            })
        }
        // Bottom Reader Controls
        if (!editing && (!sideOpen || drafts.notes[sideKey]==null)) {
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
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()),verticalAlignment = Alignment.CenterVertically) {
                        if (noteKey.isNotBlank()) {
                            if (outline.isNotEmpty()) {
                                TextButton(onClick = { outlineOpen = true }) { Text("目录 (${outline.size})", fontSize = 13.sp) }
                            }
                            TextButton(onClick = { noteFontSize = when (noteFontSize) { 15 -> 17; 17 -> 19; else -> 15 } }) {
                                Text("Aa $noteFontSize", fontSize = 13.sp)
                            }
                        } else if (!isImageAsset) {
                            if (isPdfAsset || ext in setOf("txt","md")) {
                                TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),enabled=!busy&&canRemember,onClick={
                                    val at=page
                                    update{
                                        val raw=(client.workspace("materials/$asset",page=at) as JSONObject).optString("text")
                                        selectionDialog=JSONObject().put("target",JSONObject().put("page",at))
                                            .put("selection",JSONObject().put("kind","text").put("text",raw))
                                    }
                                }) { Text("选文字") }
                                // A draft belongs to its author even if the source has been withdrawn.
                                TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),enabled=!busy && (canRemember || drafts.notes.containsKey(sideKey)),onClick={
                                    if (canRemember) savePosition()
                                    drafts.notes.getOrPut(sideKey) {
                                        val target=JSONObject().put("asset_id",asset).put("page",page)
                                            .put("course_id",association().optionalText("course_id"))
                                        if(initial.optInt("page",1)==page && initial.optionalText("recording_id")!=null) {
                                            for(field in listOf("recording_id","segment","link_id"))
                                                if(!initial.isNull(field))target.put(field,initial.get(field))
                                        }
                                        WorkspaceDrafts.NoteDraft(WorkspaceDrafts.Note(),
                                            initialName.take(150)+" · 第 "+page+" 页笔记","",target)
                                    }
                                    sideOpen=true
                                }) { Text(if(drafts.notes.containsKey(sideKey))"继续写笔记" else "写长笔记") }
                            }
                            val capture by Recorder.captureState.collectAsState()
                            if (capture.phase == CapturePhase.IDLE) {
                                TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),enabled = !busy && canRemember && !scrubbing,
                                    onClick = { markPage(asset, page) }) { Text("这步没跟上", fontSize = 13.sp) }
                            } else ClassroomPageStep(client, asset, page, canRemember && !scrubbing)
                            TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),enabled = !busy && canRemember && !scrubbing, onClick = {
                                val selectedPage = page
                                update {
                                    val m = client.workspace("materials/$asset", page = selectedPage, annotationOnly = true) as JSONObject
                                    if (m.optInt("page") != selectedPage || m.optString("asset_id") != asset)
                                        throw java.io.IOException("课件页已变化，请重新打开批注。")
                                    latestAnnotation = null
                                    annotationMeta = m
                                    annotation = m.optString("annotation").orEmpty()
                                }
                            }) { Text("本页批注", fontSize = 13.sp) }
                        }
                    }
                    if(!isPdfAsset)FilledTonalButton(onClick = {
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
                                    .put("workspace",snapshot).put("resume_page",at).put("resume_viewport",viewport)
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

    selectionDialog?.let { chosen ->
        val at = chosen.getJSONObject("target").getInt("page")
        val original=chosen.getJSONObject("selection")
        val rects=original.optJSONArray("rects")
        val quote=original.optString("text")
        var excerpt by remember(chosen) { mutableStateOf(TextFieldValue(quote,
            if(rects==null)TextRange.Zero else TextRange(0,quote.length))) }
        val range=excerpt.selection
        val text=quote.substring(range.min,range.max).trim()
        val highlight=chosen.optBoolean("highlight")
        var memo by remember(chosen){mutableStateOf("")}
        val eligible=!busy && text.length in 1..2000
        fun submit(action:String) {
            update {
                val selection=JSONObject().put("kind","text").put("text",text).put("rects",rects)
                val snapshot=client.snapshot(asset,at,pdfRevision,selection)
                val target=JSONObject().put("asset_id",asset).put("page",at)
                    .put("course_id",association().optionalText("course_id"))
                val ref=snapshot.getString("workspace_ref")
                when(action){
                    "ask"->{
                        savePosition()
                        ask(target.put("workspace",snapshot).put("workspace_ref",ref).put("asset_name",initialName)
                            .put("resume_page",page).put("resume_viewport",viewport))
                    }
                    "highlight"->{
                        val box=requireNotNull(rects).getJSONArray(0)
                        val x=box.getDouble(0)
                        val y=box.getDouble(1)
                        val location=JSONArray().put(x).put(y).put((x+box.getDouble(2)).coerceAtMost(1.0))
                            .put((y+box.getDouble(3)).coerceAtMost(1.0))
                        client.workspace("materials/$asset/highlights/"+UUID.randomUUID(),"PUT",
                            JSONObject().put("page",at).put("quote",text).put("note",memo)
                                .put("rects",JSONArray().put(location)))
                        highRevision++
                        selectedRegion=null
                    }
                    else->{
                        val saved=client.workspace("notes","POST", JSONObject().put("id",UUID.randomUUID().toString())
                            .put("title",initialName.take(140)+" · 第 "+at+" 页摘录")
                            .put("content",text).put("source",target).put("snapshot_id",ref)) as JSONObject
                        savedExcerpt=saved
                    }
                }
                selectionDialog=null
            }
        }
        EdgePanel(onDismissRequest={if(!busy)selectionDialog=null},
            title={Text("第 $at 页 · "+if(highlight)"高亮和附注" else "选择原文")},
            text={Column(Modifier.heightIn(max=420.dp).verticalScroll(rememberScrollState())){
                if(quote.isBlank()) Text("这处没有可提取的文字，可返回使用框选提问。")
                else {
                    Text("长按并拖动选择文字，已选 "+text.length+" / 2000 字")
                    OutlinedTextField(excerpt,{excerpt=it},readOnly=true,modifier=Modifier.heightIn(max=225.dp))
                    if(!highlight && book!=null)TextButton(enabled=eligible,onClick={
                        val selected=JSONObject().put("kind","text").put("text",text).put("rects",rects)
                        val entry=workbookSelection(asset,initialName,at,association().optionalText("course_id"),selected)
                        selectionDialog=null
                        savePosition()
                        book(entry)
                    }){Text("放进作业")}
                    if(highlight)OutlinedTextField(memo,{memo=it.take(2000)},label={Text("附注（选填）")})
                }
                if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
            }},
            confirmButton={Row{
                if(highlight)TextButton(enabled=eligible,onClick={submit("highlight")}){Text("保存高亮")}
                else{
                    TextButton(enabled=eligible,onClick={submit("save")}){Text("存入笔记")}
                    TextButton(enabled=eligible,onClick={submit("ask")}){Text("问选段")}
                }
            }},
            dismissButton={TextButton(enabled=!busy,onClick={selectionDialog=null}){Text("关闭")}})
    }
    savedExcerpt?.let { saved ->
        EdgePanel(onDismissRequest={savedExcerpt=null},title={Text("笔记已保存")},
            confirmButton={TextButton(onClick={savedExcerpt=null;open(JSONObject(saved.getJSONObject("source").toString())
                .put("note_id",saved.getString("id")))}){Text("打开笔记")}},
            dismissButton={TextButton(onClick={savedExcerpt=null}){Text("继续阅读")}})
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
                            lineHeight = 22.sp,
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
        EdgePanel(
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
        EdgePanel(
            onDismissRequest = { if (!busy) annotation = null },
            title = { Text("第 $markedPage 页批注") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    latestAnnotation?.let { latest ->
                        Text("另一端的批注", color=CalmBlue)
                        Text(latest.optString("annotation"),Modifier.heightIn(max=96.dp).verticalScroll(rememberScrollState()))
                        Row {
                            TextButton(onClick={ annotationMeta=latest;latestAnnotation=null }) { Text("保留本稿继续编辑") }
                            TextButton(onClick={ annotationMeta=latest;annotation=latest.optString("annotation");latestAnnotation=null }) { Text("采用另一稿") }
                        }
                    }
                    annotationMeta?.optJSONArray("highlights")?.let { marks ->
                        if (marks.length() > 0) Column(Modifier.heightIn(max = 144.dp).verticalScroll(rememberScrollState())) {
                            repeat(marks.length()) { i ->
                                val mark = marks.getJSONObject(i)
                                Text(mark.optString("quote"), Modifier.background(Color(0xFFFFF2BD)), fontSize = 14.sp)
                                if (mark.optString("note").isNotBlank()) Text(mark.getString("note"), fontSize = 13.sp)
                                TextButton(enabled=!busy,onClick={update{
                                    client.workspace("materials/$asset/highlights/"+mark.getString("id"),"DELETE")
                                    highRevision++
                                    marks.remove(i)
                                    annotationMeta=JSONObject(annotationMeta.toString())
                                }}){Text("删除高亮和附注")}
                            }
                        }
                    }
                    OutlinedTextField(draft, { if (it.length <= 8000) annotation = it }, enabled = !busy,
                        label = { Text("批注") }, minLines = 3)
                    annotationMeta?.takeIf { it.has("previous_annotation") && latestAnnotation==null && draft==it.optString("annotation") }?.let { base ->
                        val previous=base.getString("previous_annotation")
                        Text("写入前 · "+previous.ifBlank{"原来没有批注"},maxLines=2,overflow=TextOverflow.Ellipsis,color=CalmMuted)
                        TextButton(enabled=!busy,onClick={update{
                            val body=JSONObject().put("asset_id",asset).put("page",markedPage)
                                .put("version",base.getString("annotation_version")).put("content",previous)
                            try {
                                client.workspace("annotation","PUT",body)
                                annotation=null
                            } catch(e:ApiRequestRejected) {
                                if(e.status!=409)throw e
                                latestAnnotation=client.workspace("materials/$asset",page=markedPage,annotationOnly=true) as JSONObject
                                error="批注已更新，未撤销。"
                            }
                        }}){ Text("撤销上次写入") }
                    }
                    if (busy) Text("正在同步批注，首次保存大文件可能需要一点时间。", fontSize = 13.sp)
                    if (draft.length >= 7800) Text("${draft.length} / 8000", fontSize = 13.sp)
                    if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                }
            },
            confirmButton = {
                TextButton(enabled = !busy && latestAnnotation==null, onClick = {
                    update {
                        val body = JSONObject().put("asset_id", asset).put("page", markedPage)
                            .put("version", annotationMeta?.getString("annotation_version"))
                            .put("content", draft)
                        if (latestAnnotation != null) return@update
                        try {
                            client.workspace("annotation", "PUT", body)
                            annotation = null
                        } catch(e:ApiRequestRejected) {
                            if(e.status!=409) throw e
                            latestAnnotation=client.workspace("materials/$asset",page=markedPage,annotationOnly=true) as JSONObject
                            error="批注已更新，请对照后选择。"
                        }
                    }
                }) { Text("保存") }
            },
            dismissButton = { TextButton(enabled = !busy, onClick = { annotation = null }) { Text("取消") } },
        )
    }

    if (tools) {
        ModalBottomSheet(onDismissRequest = { tools = false }, containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(20.dp)) {
                TextButton(enabled = !busy, onClick = { update { versions = (client.workspace("notes/$noteKey/history") as JSONArray).objects(); tools = false } }) { Text("历史版本") }
                TextButton(enabled = !busy, onClick = { update { assignments = (client.apiCall("classroom/courses") as JSONArray).objects(); tools = false } }) { Text("更改课程归属") }
                HorizontalDivider(color=Color(0xFFE9EDF2),modifier=Modifier.padding(vertical=6.dp))
                TextButton(onClick = { tools = false; deleting = true }) { Text("删除笔记", color = MaterialTheme.colorScheme.error) }
                Spacer(Modifier.height(16.dp))
            }
        }
    }

    versions?.let { list ->
        EdgePanel(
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
        EdgePanel(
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
        EdgePanel(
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

    removedNote?.let { key ->
        EdgePanel(onDismissRequest=back,title={Text("笔记已移到回收站")},
            text={Text(error.ifBlank{"也可以在「我的笔记」中恢复。"})},
            confirmButton={TextButton(enabled=!busy,onClick={update{
                client.workspace("notes/$key/undelete","POST",JSONObject())
                removedNote=null;retry++
            }}){Text("撤销删除")}},
            dismissButton={TextButton(enabled=!busy,onClick=back){Text("返回")}})
    }
    if (deleting) {
        EdgePanel(
            onDismissRequest = { deleting = false },
            title = { Text("删除这篇笔记？") },
            confirmButton = {
                TextButton(enabled = !busy, onClick = {
                    update {
                        client.apiCall("workspace/notes/$noteKey","DELETE",query="expected_revision" to revision.toString())
                        drafts.notes.remove(draftKey); deleting = false; removedNote=noteKey
                    }
                }) { Text("删除") }
            },
            dismissButton = { TextButton(onClick = { deleting = false }) { Text("取消") } },
        )
    }

    if (confirm) {
        EdgePanel(
            onDismissRequest = { confirm = false },
            title = { Text("有未保存的内容") },
            text = { Text("可以返回继续编辑，或者保留草稿后离开。") },
            confirmButton = { TextButton(onClick = { confirm = false; editing = false; back() }) { Text("保留草稿并离开") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("继续编辑") } },
        )
    }
}


@Composable
internal fun InlineReaderNote(draft:WorkspaceDrafts.NoteDraft,busy:Boolean,
    change:(WorkspaceDrafts.NoteDraft)->Unit,close:()->Unit,save:()->Unit) {
    HorizontalDivider()
    Column(Modifier.fillMaxWidth().padding(horizontal=14.dp).imePadding()) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Text("出处 · 第 "+draft.source.getInt("page")+" 页",Modifier.weight(1f),fontSize=13.sp,color=CalmMuted)
            TextButton(onClick=close,enabled=!busy){Text("收起草稿")}
            TextButton(onClick=save,enabled=!busy && draft.title.isNotBlank() && draft.content.isNotBlank()){Text("保存笔记")}
        }
        OutlinedTextField(draft.title,{change(draft.copy(title=it.take(200)))},enabled=!busy,
            modifier=Modifier.fillMaxWidth(),singleLine=true,label={Text("笔记标题")})
        OutlinedTextField(draft.content,{if(it.length<=64000)change(draft.copy(content=it))},
            enabled=!busy,modifier=Modifier.fillMaxWidth(),minLines=2,maxLines=5,label={Text("笔记正文")})
    }
}
