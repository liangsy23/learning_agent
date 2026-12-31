package dev.learning.agent

import org.json.JSONObject
import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import kotlinx.coroutines.flow.collect
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

internal fun studyWriteTarget(receipt:org.json.JSONObject):org.json.JSONObject? {
    val note=receipt.optString("kind")=="note"
    if(!note && receipt.optString("kind")!="annotation")return null
    val key=if(note)"note_id" else "asset_id"
    val id=receipt.optionalText(key) ?: return null
    if(runCatching{java.util.UUID.fromString(id).toString()}.getOrNull()!=id)return null
    val target=org.json.JSONObject().put(key,id)
    if(note) {
        if(receipt.opt("created")==true && receipt.opt("revision")==1)
            target.put("undo_revision",1)
    } else {
        val page=receipt.optInt("page")
        if(page<=0)return null
        target.put("page",page)
    }
    return target
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmChat(client: Client, openExam: (String,Boolean) -> Unit, record: () -> Unit, upload: () -> Unit, openFile: (org.json.JSONObject) -> Unit, saveFile: (Asset) -> Unit, showGoal: (String) -> Unit = {}, quiet: Boolean = false, camera: () -> Unit = {}, pendingMessage:String="", consumed:()->Unit={}, resumeReader:(()->Unit)?=null, dismissResume:()->Unit={}, readingId:String="") {
    val list = key(client.conversationId) { rememberLazyListState() }
    var query by rememberSaveable { mutableStateOf("") }
    var add by remember { mutableStateOf(false) }
    var speech by remember { mutableStateOf(false) }
    var dictation by remember { mutableStateOf(false) }
    var materials by remember { mutableStateOf(false) }
    var html by remember(client.conversationId) {mutableStateOf<org.json.JSONObject?>(null)}
    html?.let { file -> ChatHtml(client,file){html=null} }
    var selected by remember { mutableStateOf<String?>(null) }
    var selectedMessage by remember { mutableStateOf<ChatMessage?>(null) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val following by remember(list) { derivedStateOf { !list.canScrollBackward } }
    var searchMatches by remember { mutableStateOf(emptyList<org.json.JSONObject>()) }
    var focused by remember { mutableStateOf("") }
    var searchError by remember { mutableStateOf("") }
    var contextPage by remember { mutableStateOf<List<ChatMessage>?>(null) }
    // Preserve intentional reading above the tail. Layout changes, including a
    // replaced optimistic message, are not a user scroll.
    var readingOlder by remember(list) { mutableStateOf(false) }
    LaunchedEffect(list) {
        snapshotFlow { list.isScrollInProgress to list.canScrollBackward }.collect { (moving, away) ->
            if (!away) readingOlder = false else if (moving) readingOlder = true
        }
    }
    var scrollOnSend by remember(list) { mutableStateOf(false) }
    val showLive = contextPage == null && query.isBlank()
    // The message list only needs to know when the composer becomes empty.
    // Reading the entire draft here invalidates the conversation on every key.
    val draftEmpty by remember(client) { derivedStateOf { client.chatDraft.isEmpty() } }
    val mayContinue = showLive && client.chatLoaded && !client.chatBusy && !client.chatWaiting &&
        !client.chatSearchOpen && !client.chatHistoryOpen && draftEmpty && !quiet &&
        client.mode == LearningMode.Auto && client.chatContext == null && client.chatAttachmentIds.isEmpty() && !speech && !add && selected == null
    val showLoading = !client.chatLoaded && client.chatNotice.isBlank()
    val clip=client.chatContext?.takeIf{it.has("recording_id")&&it.has("segment")}
    val focusKey=if(clip==null)readingId else clip.optString("recording_id")+":"+clip.optInt("segment")
    val showEmpty = client.chatLoaded && client.messages.isEmpty() && contextPage == null && focusKey.isBlank()
    var allSubjects by rememberSaveable(client.conversationId,focusKey){mutableStateOf(false)}
    val firstForPaper=remember(client.conversationId,focusKey,client.chatLoaded){
        if(focusKey.isBlank() || !client.chatLoaded)0 else {
            val rows=client.messages
            val index=rows.indexOfLast{row ->
                val context=row.data.optJSONObject("context")
                val src=context?.optJSONObject("source")
                if(readingId.startsWith("exam:")){
                    val exam=context?.optJSONObject("exam_ref")
                    return@indexOfLast row.role=="user" && exam!=null &&
                        "exam:"+(exam.optionalText("question")?:exam.optionalText("paper"))==readingId
                }
                row.role=="user" && src!=null && if(clip==null)src.optString("asset_id")==readingId
                else src.optString("recording_id")==clip.optString("recording_id") && src.optInt("segment",-1)==clip.optInt("segment")
            }
            if(index>=rows.size-2 && index>=0)index else rows.size
        }
    }
    val filtered=focusKey.isNotBlank()&&!allSubjects&&contextPage==null&&!client.chatSearchOpen
    val previewRun = client.chatPreviewRunId.takeIf { showLive && client.chatLoaded && client.chatBusy }
    val showQuestion = showLive && client.chatWaiting
    val visibleMessages = remember(contextPage,client.messages,showQuestion,client.chatPreviewRunId,filtered,firstForPaper) {
        (contextPage ?: if(filtered)client.messages.drop(firstForPaper) else client.messages).asReversed().filterNot { message ->
            showQuestion && message.data.optString("kind") == "question" && message.runId == client.chatPreviewRunId
        }
    }
    LaunchedEffect(client.chatSearchOpen) { if (!client.chatSearchOpen) query = "" }
    LaunchedEffect(query,client.conversationId,client.chatSearchOpen) {
        if(query.isBlank()||client.conversationId.isBlank()||!client.chatSearchOpen){searchMatches=emptyList();return@LaunchedEffect}
        kotlinx.coroutines.delay(200)
        try {
            searchMatches=(client.apiCall("agent/conversations/${client.conversationId}/search",
                query="q" to query.trim().take(200)) as org.json.JSONArray).objects()
        } catch(e:kotlinx.coroutines.CancellationException){throw e}
        catch(_:Exception){searchMatches=emptyList()}
    }
    val pendingPage = mayContinue && client.messages.takeLast(60).any { it.data.has("page_wait") }
    val window = androidx.compose.ui.platform.LocalView.current
    DisposableEffect(client,client.conversationId) {onDispose{client.leaveChatView()}}
    val requested=client.pendingWorkspaceAction
    LaunchedEffect(requested) {
        val action=requested ?: return@LaunchedEffect
        if(!window.hasWindowFocus() || client.chatSearchOpen || client.chatHistoryOpen || add || speech || materials ||
            contextPage!=null || selected!=null || !following){
            client.acknowledgeWorkspace(action,"deferred");return@LaunchedEffect
        }
        try {
            val target=action.getJSONObject("target")
            val source=when(action.optString("op")) {
                "open_page","focus_region"->client.openSnapshot(action.getString("workspace_ref")).also{
                    require(it.getString("asset_id")==target.getString("id") && it.getInt("page")==target.getInt("page") &&
                        it.getJSONObject("workspace").getJSONObject("target").getString("revision")==target.getString("revision"))
                }
                "open_note"->org.json.JSONObject().put("note_id",target.getString("id"))
                "open_recording","open_html"->org.json.JSONObject(target.toString())
                else->{client.acknowledgeWorkspace(action,"rejected");return@LaunchedEffect}
            }
            if(!window.hasWindowFocus() || !client.startWorkspace(action)) {
                client.acknowledgeWorkspace(action,"deferred");return@LaunchedEffect
            }
            source.put("_action",action.getString("action_id"))
            if (action.optString("op")=="open_html") html=source else openFile(source)
        }catch(e:kotlinx.coroutines.CancellationException){throw e}
        catch(_:Exception){client.acknowledgeWorkspace(action,"failed");searchError="未能定位，原件可能已变更。"}
    }
    LaunchedEffect(pendingPage, client.conversationId) {
        while (pendingPage) {
            kotlinx.coroutines.delay(10_000)
            if (window.hasWindowFocus()) client.refreshPageRequests()
        }
    }
    var backFromQuote by remember(client.conversationId) { mutableStateOf<(() -> Unit)?>(null) }
    fun followQuote(id:String) {
        val history=contextPage
        val pos=list.firstVisibleItemIndex
        val offset=list.firstVisibleItemScrollOffset
        val cid=client.conversationId
        scope.launch {
            try {
                val page=if(visibleMessages.none { it.id==id })
                    (client.apiCall("agent/conversations/$cid/messages/$id/context") as org.json.JSONObject)
                    .getJSONArray("messages").objects().map(ChatMessage::from) else history
                if(cid!=client.conversationId)return@launch
                backFromQuote={
                    focused="";contextPage=history;backFromQuote=null
                    list.requestScrollToItem(pos,offset)
                }
                contextPage=page;focused=id
            } catch(e:kotlinx.coroutines.CancellationException){throw e}
            catch(_:Exception){searchError="这条引用消息暂时无法读取"}
        }
    }
    LaunchedEffect(client.conversationId){contextPage=null;focused=""}
    LaunchedEffect(client.conversationId,pendingMessage){
        if(pendingMessage.isBlank())return@LaunchedEffect
        if(client.conversationId.isBlank())return@LaunchedEffect
        try{
            val page=client.apiCall("agent/conversations/${client.conversationId}/messages/$pendingMessage/context") as org.json.JSONObject
            contextPage=page.getJSONArray("messages").objects().map(ChatMessage::from)
            focused=pendingMessage
        }catch(e:kotlinx.coroutines.CancellationException){throw e}
        catch(_:Exception){searchError="这段对话暂时无法读取"}
        consumed()
    }
    LaunchedEffect(scrollOnSend) {
        if (scrollOnSend) {
            readingOlder = false
            list.requestScrollToItem(0)
            scrollOnSend = false
        }
    }
    // The reversed list anchors live messages at the bottom. A new lesson,
    // however, starts at its title. Allow for late formula measurement, then
    // release control immediately on a drag, text input or leaving the item.
    val pendingGuide = visibleMessages.firstOrNull()?.data?.let { message ->
        message.optJSONObject("study_guide")?.takeIf {
            message.optJSONArray("activities")?.objects()?.any { card ->
                card.optString("kind") == "quiz" && card.isNull("answer") &&
                    card.optJSONObject("draft")?.optBoolean("skipped") != true
            } == true
        }
    }
    val newestStudy = visibleMessages.firstOrNull()?.takeIf {
        showLive && previewRun == null && !showQuestion && it.data.optJSONArray("activities")?.length()?.let { count -> count > 0 } == true
    }
    LaunchedEffect(list, previewRun, visibleMessages.firstOrNull()?.id, showQuestion) {
        if (showLive && !readingOlder && focused.isBlank() && newestStudy == null && backFromQuote == null)
            list.requestScrollToItem(0)
    }
    var touchedStudy by remember(list, newestStudy?.id) { mutableStateOf(false) }
    LaunchedEffect(list, newestStudy?.id, touchedStudy) {
        val item = newestStudy ?: return@LaunchedEffect
        if (touchedStudy || list.firstVisibleItemIndex != 0 || list.firstVisibleItemScrollOffset != 0) return@LaunchedEffect
        val key = chatItemKey(item)
        kotlinx.coroutines.withTimeoutOrNull(6000) {
            snapshotFlow {
                val layout = list.layoutInfo
                val first = layout.visibleItemsInfo.firstOrNull { it.key == key }
                val viewport = layout.viewportSize.height - layout.beforeContentPadding - layout.afterContentPadding
                if (first != null && viewport > 0) (first.size - viewport).coerceAtLeast(0) else null
            }.collect { offset ->
                if (offset != null && !touchedStudy && list.firstVisibleItemIndex == 0 && offset != list.firstVisibleItemScrollOffset) {
                    list.requestScrollToItem(0, offset)
                }
            }
        }
    }
    LaunchedEffect(focused,contextPage) {
        if(focused.isNotBlank()){
            val index=visibleMessages.indexOfFirst{it.id==focused}
            val leading = listOf(showLoading, showEmpty, previewRun != null, showQuestion).count { it }
            if(index>=0)list.requestScrollToItem(index + leading)
        }
    }

    fun send() {
        if (!client.canSendChatDraft || client.methodError != null || client.chatBusy || !client.chatLoaded || client.chatRunning || client.chatNeedsRefresh) return
        keyboard?.hide()
        focus.clearFocus()
        query = "";contextPage=null;focused=""
        client.ask()
        scrollOnSend = true
    }

    Column(Modifier.fillMaxSize()) {
        var assessment by remember { mutableStateOf(false) }
        AssessmentNotice(client){assessment=it}
        client.researchRun?.let { run -> key(run.optString("id")) { BackgroundResearch(client, run) } }
        if (client.chatSearchOpen) TextField(
            query, { query = it }, placeholder = { Text("搜索对话…") }, singleLine = true,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            shape = RoundedCornerShape(18.dp), colors = calmSearchColors(),
        )
        if(client.chatSearchOpen&&query.isNotBlank())Column(Modifier.heightIn(max=168.dp).verticalScroll(rememberScrollState()).padding(horizontal=16.dp)){
            if(searchError.isNotBlank())Text(searchError,color=MaterialTheme.colorScheme.error)
            else if(searchMatches.isEmpty())Text("暂无匹配消息",color=CalmMuted)
            searchMatches.forEach { item ->
                TextButton(onClick={scope.launch {
                    val id=item.getString("id")
                    try {
                        if(visibleMessages.none{it.id==id}){
                            val page=client.apiCall("agent/conversations/${client.conversationId}/messages/$id/context") as org.json.JSONObject
                            contextPage=page.getJSONArray("messages").objects().map(ChatMessage::from)
                        }
                        query="";client.chatSearchOpen=false;focused=id
                    } catch(e:kotlinx.coroutines.CancellationException){throw e}
                    catch(_:Exception){searchError="这段对话暂时无法读取"}
                }}){Text(searchPreview(item.getString("text"),query),maxLines=3,overflow=TextOverflow.Ellipsis)}
            }
        }
        if(backFromQuote!=null)TextButton(onClick={backFromQuote?.invoke()}){Text("返回引用处")}
        else if(contextPage!=null)TextButton(onClick={contextPage=null;focused="";list.requestScrollToItem(0)}){Text("回到最新消息")}
        Box(Modifier.weight(1f).fillMaxWidth()) {
            LazyColumn(
                state = list, reverseLayout = true, modifier = Modifier.fillMaxSize().testTag("chat-messages").pointerInput(newestStudy?.id) {
                    if (newestStudy != null) awaitPointerEventScope {
                        awaitPointerEvent(androidx.compose.ui.input.pointer.PointerEventPass.Initial)
                        touchedStudy = true
                    }
                },
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 20.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp),
            ) {
                if (showLoading) item(key = "chat-loading") { Text("正在载入对话…", fontSize = 14.sp, color = CalmMuted) }
                if (showEmpty) item(key = "chat-empty") {
                    key(client.conversationId) { StudyNow(client, NextPlace.Welcome, openFile, active = mayContinue) }
                }
                if (previewRun != null) item(key = "answer:$previewRun") {
                    if (client.partial.isNotBlank()) Box(Modifier.testTag("chat-live-reply")) {
                        CalmBubble(client.partial, false, streaming = true) { selectedMessage = null; selected = it }
                    } else Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        Text(when {
                        client.checkingExplanation -> "正在核对推导…"
                        client.studyProgress != null -> client.studyProgress.orEmpty()
                        client.activeAgentRun?.optString("capability") == "deep_research" -> "正在拟定研究提纲…"
                        client.activeAgentRun?.optString("capability") == "visualize" -> "正在制作交互图…"
                        client.activeAgentRun?.optString("capability") == "deep_question" -> "正在根据你的要求出题…"
                        else -> "正在思考…"
                    }, fontSize = 14.sp, color = CalmMuted,
                        modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp))
                        ReadingNow(client.readingPages, openFile)
                    }
                }
                if (showQuestion) item(key = "chat-clarification") {
                    Surface(color = Color(0xFFF6F6F7), shape = RoundedCornerShape(22.dp)) {
                        Box(Modifier.padding(17.dp)) { AgentClarification(client) }
                    }
                }
                items(visibleMessages, key = ::chatItemKey) { message ->
                    // Reverse only turn order. Compose otherwise reverses separate children in each item too.
                    Column(Modifier.fillMaxWidth()) messageContent@{
                        val teaching = message.data.optJSONObject("teaching")
                        val opportunity = message.data.optJSONObject("opportunity")?.takeUnless { assessment }
                        val cards = message.data.optJSONArray("activities")?.objects().orEmpty().filter { studyNames.containsKey(it.optString("kind")) }
                        val quizzes = cards.filter { it.optString("kind") == "quiz" }
                        val issue = message.data.optJSONObject("study_issue")
                        val retrySkill = message.data.optString("study_retry").takeIf { it.isNotEmpty() }
                        val materials = message.data.optJSONArray("study_materials")?.objects().orEmpty()
                        val found = message.data.optJSONArray("study_pages")?.objects().orEmpty()
                        if (found.isNotEmpty()) {
                            StudyPages(client, message, found, pendingGuide != null, openFile) { text, hint ->
                                query = ""; contextPage = null; focused = ""
                                client.askStudy(text, hint)
                                scrollOnSend = true
                            }
                            if (opportunity != null) ExperimentCard(client, opportunity, openFile)
                            AnswerActions(client,message,assessment,{target->
                                if(target.optString("name").substringAfterLast('.').lowercase() in setOf("html","htm"))
                                    html=org.json.JSONObject(target.toString()).put("id",target.getString("asset_id"))
                                else openFile(target)
                            }){searchError=it}
                            return@messageContent
                        }
                        val resumed = message.data.has("study_resumed")
                        val guide = message.data.optJSONObject("study_guide")
                        if (guide != null && cards.size == 1) {
                            val clue = pendingGuide != null && guide.optString("root") == pendingGuide.optString("root") &&
                                guide.optInt("step") < pendingGuide.optInt("step")
                            var expanded by rememberSaveable(message.id, clue) { mutableStateOf(!clue) }
                            if (clue) TextButton(onClick = { expanded = !expanded }) {
                                Text(if (expanded) "收起提示" else "回看第 " + guide.optInt("step") + " 步 · 含解题线索",
                                    color = CalmBlue)
                            }
                            if (expanded) GuidedStep(client, guide, message.text, cards.first(), openFile) { text, hint ->
                                query = ""; contextPage = null; focused = ""
                                client.askStudy(text, hint)
                                scrollOnSend = true
                            }
                            if (expanded && teaching != null) TeachingCard(client, teaching, openFile)
                            if (expanded && opportunity != null) ExperimentCard(client, opportunity, openFile)
                            AnswerActions(client,message,assessment,{target->
                                if(target.optString("name").substringAfterLast('.').lowercase() in setOf("html","htm"))
                                    html=org.json.JSONObject(target.toString()).put("id",target.getString("asset_id"))
                                else openFile(target)
                            }){searchError=it}
                            return@messageContent
                        }
                        if (cards.isNotEmpty() || issue != null || retrySkill != null || resumed || materials.isNotEmpty()) {
                            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                                val ask: StudyQuestion = { text, hint ->
                                    query = ""; contextPage = null; focused = ""
                                    client.askStudy(text, hint)
                                    scrollOnSend = true
                                }
                                StudyMaterials(client, message, materials, ask, openFile)
                                if (quizzes.isNotEmpty()) {
                                    var current by rememberSaveable(message.id) {
                                        mutableIntStateOf(quizzes.indexOfFirst { it.isNull("answer") && it.optJSONObject("draft")?.optBoolean("skipped") != true }.coerceAtLeast(0))
                                    }
                                    val index = current.coerceIn(quizzes.indices)
                                    if (quizzes.size > 1) StudyPager(index, quizzes.size, "题") { current = it }
                                    val quiz = quizzes[index]
                                    key(quiz.getString("id")) { StudySheet(client, quiz, openFile, ask) }
                                }
                                cards.filterNot { it.optString("kind") == "quiz" }.forEach { card ->
                                    key(card.getString("id")) {
                                        var expanded by rememberSaveable { mutableStateOf(quizzes.isEmpty()) }
                                        if (quizzes.isNotEmpty()) TextButton(onClick = { expanded = !expanded }) {
                                            Text(if (expanded) "收起提示" else "查看" + studyNames[card.getString("kind")] + " · 含解题线索")
                                        }
                                        if (expanded) StudySheet(client, card, openFile, ask)
                                    }
                                }
                                if (resumed) Text("已在后面的消息中继续", color = CalmMuted, fontSize = 14.sp)
                                if (retrySkill != null) {
                                    Text(message.text, color = CalmMuted)
                                    TextButton(enabled = client.canAskStudy, onClick = {
                                        ask("重试刚才的" + (studyNames[retrySkill] ?: "学习活动"),
                                            org.json.JSONObject().put("retry_skill", message.runId))
                                    }) { Text("用原资料重试") }
                                }
                                if (issue != null) {
                                    Text(issue.getString("message"), color = CalmMuted)
                                    TextButton(enabled = client.canAskStudy,
                                        onClick = { ask("只补剩下的题", org.json.JSONObject().put("retry_run", message.runId)) }) {
                                        Text("只补 " + issue.optInt("missing") + " 道")
                                    }
                                }
                            }
                            if (opportunity != null) ExperimentCard(client, opportunity, openFile)
                            AnswerActions(client,message,assessment,{target->
                                if(target.optString("name").substringAfterLast('.').lowercase() in setOf("html","htm"))
                                    html=org.json.JSONObject(target.toString()).put("id",target.getString("asset_id"))
                                else openFile(target)
                            }){searchError=it}
                            return@messageContent
                        }
                        val semester=message.data.optJSONObject("semester")
                        val mainText=when{
                            semester?.optString("state")=="ready"->"按能核对到的材料整理了复习提纲。"
                            message.data.optJSONArray("products")?.objects()?.any { it.has("visualization")||it.has("research_report") } == true->""
                            else->message.text
                        }
                        CalmBubble(mainText, message.role == "user", highlighted = focused==message.id, extra = {
                            message.data.optJSONObject("lesson_change")?.let{ change -> LessonChange(client,change) }
                            message.data.optJSONObject("classroom_clip")?.let { clip -> ClassroomReplay(clip,openFile) }
                            message.data.optJSONObject("comparison")?.let { pair ->
                                ComparisonSources(client,message,pair,openFile)
                            }
                            message.data.optJSONObject("line_plot")?.let { parameters ->
                                key(message.id) { InlineLinePlot(message.id,parameters){client.lineTrial=it} }
                            }
                            message.data.optJSONObject("context")?.optJSONObject("line_state")?.let { parameters ->
                                TextButton(onClick={followQuote(parameters.optString("message_id"))}){
                                    Text(lineCaption(parameters),color=CalmBlue)
                                }
                            }
                            if(semester!=null)SemesterReceipt(client,message,semester,openFile)
                            message.data.optJSONObject("exam")?.let { card ->
                                ExamInConversation(client,message,card,openExam)
                            }
                            if (message.data.has("guide_retry") || message.data.has("guide_options") || message.data.has("guide_material")) {
                                GuideChoices(client, message.data) { text, hint ->
                                    query = ""; contextPage = null; focused = ""
                                    client.askStudy(text, hint)
                                    scrollOnSend = true
                                }
                            }
                            if (teaching != null) TeachingCard(client, teaching, openFile)
                            if (opportunity != null) ExperimentCard(client, opportunity, openFile)
                            message.data.optJSONObject("study_now")?.let {
                                StudyNow(client, NextPlace.Link, openFile, link = it)
                            }
                            message.data.optionalText("study_week")?.let {
                                StudyWeek(client, openFile, anchor = it)
                            }
                            val references = message.data.optJSONArray("reference_pages")?.objects().orEmpty()
                            if (references.isNotEmpty()) {
                                val fallback = message.data.optBoolean("page_fallback")
                                var expanded by rememberSaveable(message.id, pendingGuide != null) {
                                    mutableStateOf(fallback && pendingGuide == null)
                                }
                                TextButton(onClick = { expanded = !expanded }) {
                                    Text(when {
                                        expanded -> "收起参考原文"
                                        pendingGuide != null -> "回看参考原文 · 含解题线索"
                                        fallback -> "查到的原页"
                                        else -> "本次参考 · 查看原文或接着练"
                                    }, color = CalmBlue)
                                }
                                if (expanded) StudyPages(client, message, references, false, openFile) { text, hint ->
                                    query = ""; contextPage = null; focused = ""
                                    client.askStudy(text, hint)
                                    scrollOnSend = true
                                }
                            }
                            message.data.optJSONObject("study_prompt")?.let { original ->
                                var expanded by rememberSaveable(message.id) { mutableStateOf(false) }
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    TextButton(onClick = { expanded = !expanded }) {
                                        Text(if (expanded) "收起原题" else "查看原题与选项")
                                    }
                                }
                                if (expanded) {
                                    LearningText(original.getString("question"))
                                    val choices = original.getJSONArray("options")
                                    repeat(choices.length()) { n -> LearningText(('A' + n) + "  " + choices.getString(n)) }
                                }
                            }
                            message.data.optJSONObject("context")?.optJSONObject("method_state")?.takeIf{it.optString("kind")=="wave"}?.let{state->
                                WaveTrial.read(state)?.let{wave->
                                    var expanded by remember(message.id){mutableStateOf(false)}
                                    WavePreview(wave)
                                    TextButton(onClick={expanded=true}){Text("放大交互图 · "+wave.zl+" Ω")}
                                    if(expanded)WaveDialog(org.json.JSONObject().put("state",state).put("back","返回消息"),client){expanded=false}
                                }
                            }
                            message.data.optJSONObject("study_source")?.let { StudyLocation(it, openFile) }
                            if(message.role=="assistant")message.data.optJSONArray("receipts")?.objects()?.forEach { receipt ->
                                studyWriteTarget(receipt)?.let { target ->
                                    val label=if(target.has("note_id"))"查看已保存的笔记" else "查看原页批注"
                                    val page=receipt.optInt("page")
                                    TextButton(onClick={openFile(target)}) {
                                        Text(label+if(page>0)" · 第 $page 页" else "")
                                    }
                                }
                            }
                            message.data.optJSONArray("reminders")?.objects()?.forEach { goal ->
                                ReminderReceipt(client, goal, showGoal)
                            }
                            message.data.optJSONArray("products")?.objects()?.forEachIndexed { index,product ->
                                product.optJSONObject("mastery_question")?.let { card -> AgentMasteryCard(client, card) }
                                product.optJSONObject("research_outline")?.let { outline -> AgentResearchOutline(client, message, outline) }
                                product.optJSONObject("visualization")?.let { value -> AgentVisualization(client,"${client.conversationId}/${message.id}/$index",value) }
                                product.optJSONObject("research_report")?.let { AgentReport(client,message,openFile=openFile) }
                                if (product.optJSONObject("research_report")?.optBoolean("partial") == true) Text("部分研究未完成，可补充资料后继续。", color = CalmMuted)
                            }
                            if(message.data.optString("kind")=="scheduled_result")Text(message.data.optString("title","安排的工作")+" · "+when(message.data.optString("state")){"success"->"运行结果";"error"->"运行未成功";"cancelled"->"已停止";else->"运行结果"},fontSize=12.sp,color=CalmMuted)
                            val products=message.data.optJSONArray("products")?.objects().orEmpty()
                            val visuals=products.count{ it.has("visualization") }
                            val report=products.any{ it.has("research_report") }
                            if(visuals>0||report){
                                val action:(Int?)->Unit={index->scope.launch{
                                    try{
                                        val body=org.json.JSONObject()
                                        if(index!=null)body.put("visualization",index)
                                        val result=client.apiCall("agent/conversations/${client.conversationId}/messages/${message.id}/collect","POST",body) as org.json.JSONObject
                                        openFile((result.optJSONObject("source")?:org.json.JSONObject()).put("note_id",result.getString("id")))
                                    }catch(e:kotlinx.coroutines.CancellationException){throw e}
                                    catch(_:Exception){searchError="学习成果暂时无法保存"}
                                }}
                                if(report)TextButton(onClick={action(null)}){Text("收进资料库")}
                                if(visuals>1)repeat(visuals){index->TextButton(onClick={action(index)}){Text(if(visuals>1)"保存图 "+(index+1)+" 到资料库" else "收进资料库")}}
                            }
                            message.data.optJSONArray("files")?.objects()?.forEach { file ->
                                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                                    TextButton(onClick={
                                        if(file.getString("name").substringAfterLast('.').lowercase() in setOf("html","htm")) html=file
                                        else openFile(org.json.JSONObject().put("asset_id",file.getString("id")).put("name",file.getString("name")))
                                    },modifier=Modifier.weight(1f)){
                                        Column {
                                            Text(file.getString("name"),color=MaterialTheme.colorScheme.onSurface)
                                            file.optString("preparation").takeIf { it.isNotBlank() }?.let {
                                                Text(it,fontSize=12.sp,lineHeight=17.sp,color=CalmMuted)
                                            }
                                        }
                                    }
                                    TextButton(onClick={saveFile(Asset(file.getString("id"),file.getString("name"),file.getLong("size")))}){Text("保存")}
                                }
                                file.optJSONObject("coverage")?.let{ coverage ->
                                    var expanded by remember { mutableStateOf(false) }
                                    val missing=coverage.optString("missing")
                                    var page by remember{mutableStateOf(coverage.optInt("first").toString())}
                                    TextButton(onClick={expanded=!expanded}){Text("缺页或部分正文 · $missing")}
                                    if(expanded) {
                                        Text("已附正文或页图 · "+coverage.optString("included").ifBlank{"无"})
                                        OutlinedTextField(page,{page=it.filter(Char::isDigit).take(6)},label={Text("补读页码")},singleLine=true)
                                        TextButton(onClick={
                                            client.ask(org.json.JSONObject().put("engine","qwenpaw").put("capability","chat")
                                                .put("config",org.json.JSONObject().put("auto_route",false))
                                                .put("quoted_message_id",message.id)
                                                .put("attachment_ids",org.json.JSONArray().put(file.getString("id"))),
                                                "请补读第 $page 页，核对补读内容是否影响原问题的结论。")
                                        },enabled=client.canAskStudy && (page.toIntOrNull()?:0) in 1..coverage.getInt("count")){Text("补读这一页")}
                                    }
                                }
                            }
                        }) { selectedMessage = message.takeIf { it.ordinal > 0 && it.role in setOf("user","assistant") }; selected = it }
                        if (message.role == "user" && message.data.optBoolean("can_restore")) {
                            val retry = message.data.optBoolean("can_retry") && message == client.messages.lastOrNull()
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.End) {
                                Text(message.data.optString("failure_reason").ifBlank { "回复未完成。" },
                                    modifier = Modifier.weight(1f, fill = false), fontSize = 13.sp,
                                    lineHeight = 19.sp, color = CalmMuted)
                                TextButton(onClick = {
                                    if (retry) client.retryQuestion(message) else client.restoreQuestion(message)
                                }, enabled = !client.chatBusy && !client.chatSubmitting &&
                                    !client.chatWaiting && !client.chatNeedsRefresh) {
                                    Text(if (retry) "重试" else "取回草稿", color = CalmBlue)
                                }
                            }
                        }
                        val reference = message.data.optJSONObject("context")
                        ResearchProgress(message.data.optJSONObject("research_progress"))
                        if(message.data.has("research_from")&&message.data.optString("research_state")!="completed")
                            ContinueResearch(client,message)
                        reference?.optionalText("quoted_message_id")?.let { id ->
                            TextButton(onClick={followQuote(id)}) {Text("“ " + (client.messages.find{it.id==id}?.text?.take(56)?:"查看引用消息"),maxLines=2)}
                        }
                        if(reference?.optBoolean("workspace_unavailable")==true)Text("引用的原件已不可用",color=CalmMuted)
                        reference?.optionalText("note_id")?.let { note ->
                            TextButton(onClick={openFile(org.json.JSONObject().put("note_id",note))}) {Text("查看笔记")}
                        }
                        val snapshot = reference?.optJSONObject("workspace")
                        if (snapshot != null && !message.data.has("comparison")) {
                            val target = snapshot.optJSONObject("target")
                            TextButton(onClick = { scope.launch {
                                try { openFile(client.openSnapshot(snapshot.getString("workspace_ref"))) }
                                catch (e: kotlinx.coroutines.CancellationException) { throw e }
                                catch (_: Exception) { searchError = "暂时无法打开原页，请检查网络和资料权限。" }
                            } }) { Text("查看" + (if (snapshot.has("selection")) "选区" else "原件") +
                                " · " + snapshot.optString("title") + " 第 " + target?.optInt("page") + " 页") }
                        }
                        AnswerActions(client,message,assessment,{target->
                                if(target.optString("name").substringAfterLast('.').lowercase() in setOf("html","htm"))
                                    html=org.json.JSONObject(target.toString()).put("id",target.getString("asset_id"))
                                else openFile(target)
                            }){searchError=it}
                    }
                }
                if(filtered && visibleMessages.isEmpty() && !showLoading && previewRun==null)item(key="paper-empty"){
                    Column(Modifier.fillParentMaxHeight(.95f).padding(vertical=18.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
                        val selectedBox=client.chatContext?.optJSONObject("workspace")?.has("selection")==true
                        val suggestion=when {readingId.startsWith("exam:")->"帮我看看思路哪里出了问题。";clip!=null->"老师在这里强调了什么？";selectedBox->"这里是怎么推出来的？";else->"这一页在讲什么？"}
                        Text(when{readingId.startsWith("exam:")->"想从哪一步开始复盘？";clip!=null->"关于这段课堂原声";selectedBox->"想问框里的哪一步？";else->"一起看看？"},
                            fontSize=18.sp,fontWeight=androidx.compose.ui.text.font.FontWeight.SemiBold)
                        if(client.chatDraft.isBlank())OutlinedButton(onClick={client.extendDraft(suggestion)}){Text(suggestion)}
                        if(firstForPaper>0)TextButton(onClick={allSubjects=true}){Text("此前对话",color=CalmMuted)}
                    }
                }else if(filtered && firstForPaper>0)item(key="paper-older"){
                    TextButton(onClick={allSubjects=true}){Text("展开此前对话",color=CalmMuted)}
                }else if(contextPage==null&&client.olderChatBefore>0)item(key = "chat-older") {
                    TextButton(enabled=!client.olderChatBusy,onClick=client::loadOlderChat){
                        Text(if(client.olderChatBusy)"正在读取…" else "查看更早消息")
                    }
                }
            }
            if (showLive && !following && client.messages.isNotEmpty() && backFromQuote == null &&
                (newestStudy == null || list.firstVisibleItemIndex > 0)) {
                Surface(Modifier.align(Alignment.BottomCenter).padding(bottom = 12.dp), shape = CircleShape,
                    color = Color.White.copy(alpha = .97f), shadowElevation = 3.dp) {
                    CalmIcon("down", "回到最新消息") { scope.launch { list.animateScrollToItem(0); readingOlder=false } }
                }
            }
        }
        // Keep the composer and send button outside the scrollable context tray.
        val short = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp < 480
        val typing = WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current)>0
        val trayLimit = when { short && typing -> 42.dp; short -> 96.dp; typing -> 128.dp; else -> 228.dp }
        Column(Modifier.heightIn(max=trayLimit).verticalScroll(rememberScrollState())) {
        if(searchError.isNotBlank()&&!client.chatSearchOpen)Text(searchError,Modifier.padding(horizontal=20.dp),color=MaterialTheme.colorScheme.error,fontSize=13.sp)
        if (client.chatNotice.isNotBlank()) Row(
            Modifier.padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(displayChatNotice(client.chatNotice), Modifier.weight(1f), fontSize = 13.sp, color = CalmMuted)
            TextButton(onClick = client::loadChat) { Text("重试") }
        }
        if (!showEmpty && client.messages.isNotEmpty()) key(client.conversationId) {
            val tail = visibleMessages.firstOrNull()?.data
            val unfinished = tail?.optJSONArray("products")?.objects()?.any { it.has("visualization") } == true ||
                tail?.has("page_wait") == true || tail?.has("study_pages") == true ||
                tail?.has("reference_pages") == true || tail?.optJSONObject("study_guide")?.optString("status") == "active" ||
                tail?.has("guide_material") == true || tail?.has("guide_retry") == true || tail?.has("study_retry") == true ||
                (tail?.optJSONArray("guide_options")?.length() ?: 0) > 0 ||
                tail?.optJSONArray("activities")?.objects().orEmpty().any {
                    when (it.optString("kind")) {
                        "quiz" -> it.isNull("answer") && it.optJSONObject("draft")?.optBoolean("skipped") != true
                        "worked" -> (it.optJSONObject("answer")?.optInt("revealed") ?: 0) <
                            (it.optJSONObject("product")?.optJSONArray("steps")?.length() ?: 0)
                        else -> false
                    }
                }
            StudyNow(client, NextPlace.Strip, openFile,
                active = mayContinue && following && !unfinished && tail?.has("study_now") != true)
        }
        if (resumeReader != null) Row(Modifier.padding(horizontal=16.dp), verticalAlignment=Alignment.CenterVertically) {
            TextButton(onClick=resumeReader){ Text("返回刚才阅读的位置") }
            Spacer(Modifier.weight(1f))
            CalmIcon("close","收起阅读入口",dismissResume)
        }
            ChatContextAndFiles(client, openFile, ::followQuote)
            client.rejectedDraft?.let { saved ->
                Row(Modifier.padding(horizontal=16.dp), verticalAlignment=Alignment.CenterVertically) {
                    Text("上条未发送 · " + saved.take(40), Modifier.weight(1f), maxLines=2)
                    TextButton(onClick={client.rejectedDraft=client.chatDraft.takeIf{it.isNotBlank()};client.chatDraft=saved}){Text("切换草稿")}
                    CalmIcon("close","移除未发送的草稿"){client.rejectedDraft=null}
                }
            }
        if (!client.chatWaiting && !client.supportsHigh && client.chatNotice.isBlank() &&
            (client.reasoningEffort=="high" || client.mode==LearningMode.Research))
            Text(if(client.mode==LearningMode.Research) "深度研究需要支持深度思考的账号。当前输入会保留。" else "当前账号不支持深度思考，请改选自动思考。",
                modifier=Modifier.padding(horizontal=18.dp),fontSize=13.sp,color=CalmMuted)
        }
        if(client.mode!=LearningMode.Exam && client.mode!=LearningMode.Research && !client.chatWaiting &&
            client.chatContext?.has("recording_id")!=true && client.chatContext?.optJSONObject("workspace")?.optJSONObject("selection")==null)client.lineTrial?.let { trial ->
            Row(Modifier.padding(start=14.dp).background(Color(0xffedf4ff),RoundedCornerShape(14.dp)),
                verticalAlignment=Alignment.CenterVertically) {
                TextButton(onClick={followQuote(trial.optString("message_id"))}){Text(lineCaption(trial))}
                CalmIcon("close","本次不带圆图参数"){client.lineTrial=null}
            }
        }
        ChatComposer(client, add={add=true}, dictate={dictation=true},send=::send)
    }
    if (add) ChatAddSheet(client, upload, record, camera, { materials=true;client.loadFiles() },
        speak = { speech = true }, close = { add = false })
    if (dictation) SpeechPractice(client, {dictation=false}, dictation=true, submitLabel="放入草稿") { reviewed ->
        client.extendDraft(reviewed)
    }
    if (materials) ChatMaterials(client) { materials=false }
    if (speech) SpeechPractice(client, { speech = false }) { reviewed ->
        if (client.mode == LearningMode.Feynman){client.chatDraft=reviewed;return@SpeechPractice}
        list.requestScrollToItem(0)
        client.ask(org.json.JSONObject().put("engine","qwenpaw").put("capability","chat")
            .put("config",org.json.JSONObject().put("speaking_practice",true)), utterance = reviewed)
    }
    if (client.chatHistoryOpen) AgentHistorySheet(client)
    if (client.chatKnowledgeOpen) AgentKnowledgeSheet(client)
    if (selected != null) ModalBottomSheet(onDismissRequest = { selected = null }, containerColor = Color.White) {
        Column(Modifier.padding(24.dp)) {
            TextButton(onClick = { clipboard.setText(AnnotatedString(selected!!)); selected = null }) { Text("复制") }
            selectedMessage?.let { item ->
                if(item.role=="user"&&client.mode==LearningMode.Feynman)TextButton(onClick={
                    client.chatDraft=item.text;client.quote=item;selected=null
                }){Text("用我的原话讲述")}
                TextButton(onClick = { client.quote = item; selected = null }) { Text("“ 引用这条消息") }
            }
            TextButton(onClick = {
                val source = org.json.JSONObject().put("note_id","new").put("draft_title","学习笔记")
                    .put("draft_content",selected.orEmpty().take(64000))
                client.chatContext?.takeUnless { it.optBoolean("_paper") && it.optJSONObject("workspace")?.has("selection")==true }?.let { ctx -> if(!ctx.isNull("course_id"))source.put("course_id",ctx.getString("course_id")) }
                selected=null;openFile(source)
            }) { Text("补入笔记") }
            TextButton(onClick = { selected = null }) { Text("关闭") }
            Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable
internal fun ChatContextAndFiles(client: Client, openFile: (org.json.JSONObject) -> Unit, followQuote:(String)->Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    client.quote?.let { item ->
        Row(Modifier.padding(horizontal=20.dp),verticalAlignment=Alignment.CenterVertically) {
            Text("“ " + item.text, Modifier.weight(1f).clickable{followQuote(item.id)}, maxLines=2, overflow=TextOverflow.Ellipsis, color=CalmMuted)
            CalmIcon("close","移除引用"){ client.quote=null }
        }
    }
    if(client.lineTrial==null && client.mode==LearningMode.Auto && client.chatContext==null) client.diagramReading?.let { values ->
        Row(Modifier.fillMaxWidth().padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically){
            Text(values,Modifier.weight(1f),fontSize=12.sp,color=CalmMuted,maxLines=2,overflow=TextOverflow.Ellipsis)
            CalmIcon("close","不带图中参数"){client.diagramReading=null}
        }
    }
    if (client.mode.teaching || client.mode==LearningMode.Research || client.mode==LearningMode.Visual) MethodPanel(client,openFile)
    client.chatContext?.takeUnless { it.optBoolean("_paper") && it.optJSONObject("workspace")?.has("selection")==true }?.let { ctx ->
        val scope=rememberCoroutineScope()
        var failure by remember(ctx){mutableStateOf("")}
        if (failure.isNotBlank()) Text(failure,color=MaterialTheme.colorScheme.error)
        Row(Modifier.padding(start = 24.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            val stamp=if(ctx.has("recording_id")&&ctx.has("start_ms")){
                val seconds=ctx.optLong("start_ms")/1000
                " · "+(seconds/60)+":"+(seconds%60).toString().padStart(2,'0')+" · 第 "+(ctx.optInt("segment")+1)+" 段"
            }else ""
            Text((ctx.optionalText("exam_label")?:ctx.optString("note_title", ctx.optString("asset_name", ctx.optString("course", "当前资料")))) + stamp +
                if (ctx.has("asset_id") && ctx.has("page")) " · 第 " + ctx.optInt("page") + " 页" +
                    (if (ctx.optJSONObject("workspace")?.has("selection") == true) "选区" else "") else "",
                Modifier.weight(1f), fontSize = 12.sp, color = CalmMuted, maxLines = 2)
            if(ctx.has("workspace_ref"))TextButton(enabled=client.canAskStudy,
                onClick={ client.explainSelection(ctx) }) { Text("讲解这里") }
            if(ctx.has("workspace_ref"))TextButton(onClick={scope.launch{
                runCatching{client.openSnapshot(ctx.getString("workspace_ref"))}
                    .onSuccess{openFile(it)}.onFailure{failure="原引用已失效或暂时无法读取，请重新选择。"}
            }}){Text("查看选区")}
            CalmIcon("close", "移除当前关联上下文") { client.chatContext = null }
        }
    }
    if(client.knowledgeIds.isNotEmpty())Row(Modifier.padding(horizontal=24.dp),verticalAlignment=Alignment.CenterVertically){
        TextButton(onClick={client.chatKnowledgeOpen=true},modifier=Modifier.weight(1f)){Text(client.knowledgeTitles.firstOrNull()?:"学习资料",fontSize=12.sp,maxLines=1)}
        CalmIcon("close","移除学习资料"){client.knowledgeIds=emptyList();client.knowledgeTitles=emptyList()}
    }
    if (client.chatAttachmentIds.isNotEmpty()) {
        Column(Modifier.fillMaxWidth().heightIn(max = 148.dp).verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)) {
            for (id in client.chatAttachmentIds) {
                val file = client.files.firstOrNull { it.id == id }
                val uploadTask = client.fileUploads.firstOrNull { it.id == id }
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(file?.name ?: uploadTask?.name ?: "附件", maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val status = uploadTask?.error ?: when {
                            file != null -> null
                            uploadTask?.state == FileUploadState.QUEUED -> "等待上传"
                            uploadTask != null -> "正在上传…"
                            else -> "文件已移除"
                        }
                        if (status != null) Text(status, fontSize = 12.sp, color = CalmMuted)
                    }
                    if (uploadTask?.state == FileUploadState.FAILED) {
                        TextButton(onClick = { client.retryFile(context.contentResolver, id) }) { Text("重试") }
                    } else if (uploadTask != null && !client.chatSubmitting) {
                        TextButton(onClick = { client.cancelChatUpload(id) }) { Text("取消上传") }
                    }
                    if (!client.chatNeedsRefresh && !client.chatSubmitting) {
                        CalmIcon("close", "从消息移除附件") { client.removeChatAttachment(id) }
                    }
                }
            }
        }
    }
}

@Composable
private fun ChatComposer(client: Client, add: () -> Unit, dictate:()->Unit, send: () -> Unit) {
    val compact = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp < 480
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    Surface(
        shape = RoundedCornerShape(22.dp), color=Color.White, shadowElevation=2.dp,
        border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xffdbe3ee)),
        modifier=Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=if(compact)3.dp else 8.dp)
    ) {
        Column(Modifier.padding(horizontal=5.dp,vertical=2.dp)){
            BasicTextField(
                value = client.chatDraft,
                onValueChange = { if (it.length <= 16000) client.chatDraft = it },
                textStyle = LocalTextStyle.current.copy(fontSize = 17.sp, lineHeight = 27.sp),
                maxLines = if(compact)2 else 4, keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { send() }),
                // Reserve the insertion handle's overhang above the action row.
                modifier = Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = 11.dp, bottom = 13.dp)
                    .semantics { contentDescription = "向阿蓝提问" },
                decorationBox = { inner ->
                    if (client.chatDraft.isEmpty()) Text(when {
                        client.chatWaiting -> "回复阿蓝…"
                        client.mode == LearningMode.Exam -> "想怎么考？说说范围或要求…"
                        client.chatContext?.has("exam_ref")==true -> "想问哪一步？"
                        client.chatContext?.optJSONObject("workspace")?.optJSONObject("selection")?.optString("kind")=="region" -> "问问框选的内容…"
                        client.mode == LearningMode.Research -> "写下研究问题和范围…"
                        client.mode == LearningMode.Visual -> "描述想交互探索的现象…"
                        client.mode == LearningMode.Socratic -> if (client.teaching?.step == 0) "说说你卡在哪一步…" else "回答刚才的问题…"
                        client.mode == LearningMode.Feynman -> if (client.teaching?.step == 0) "用自己的话讲一个概念…" else "根据反馈再讲一遍…"
                        else -> "发消息给阿蓝…"
                    }, color = Color(0xFF969CA5), fontSize = 17.sp, maxLines = 2)
                    inner()
                },
            )
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                if(client.chatLoaded&&!client.chatWaiting&&!client.chatBusy&&!client.chatNeedsRefresh&&!client.chatSubmitting)
                    CalmIcon("plus","添加附件"){keyboard?.hide();focus.clearFocus();add()}
                // Let the options own all flexible space. The two trailing
                // touch targets never depend on the length of a method name.
                BoxWithConstraints(Modifier.weight(1f)) {
                    if (!client.chatWaiting) {
                        val width = maxWidth.value / androidx.compose.ui.platform.LocalDensity.current.fontScale
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            PromptOptions(client, compact = width < 154f, iconsOnly = width < 120f)
                        }
                    }
                }
                CalmIcon("mic","语音输入"){keyboard?.hide();focus.clearFocus();dictate()}
                val canSend = client.chatLoaded && !client.chatRunning && !client.chatNeedsRefresh && client.canSendChatDraft && client.methodError == null
            val action = when {
                client.chatBusy && client.chatLoaded -> "stop"
                else -> "up"
            }
            val fill by animateColorAsState(when {
                action == "stop" -> Color(0xFF25272C)
                action == "up" && canSend -> CalmBlue
                else -> Color(0xFFF2F3F5)
            }, animationSpec = tween(120), label = "composer-action-color")
            val ink = when {
                action == "stop" || (action == "up" && canSend) -> Color.White
                action == "up" -> Color(0xFFA1A6AE)
                else -> Color(0xFF25272C)
            }
            IconButton(
                onClick = { when (action) { "stop" -> client.stopChat(); else -> send() } },
                enabled = action != "up" || canSend,
                modifier = Modifier.semantics { contentDescription = when (action) { "stop" -> "停止生成"; else -> "发送" } },
            ) {
                Box(Modifier.size(36.dp).background(fill, CircleShape), contentAlignment = Alignment.Center) {
                    CompositionLocalProvider(LocalContentColor provides ink) {
                        Crossfade(action, animationSpec = tween(120), label = "composer-action-icon") { glyph ->
                            CalmGlyph(glyph, Modifier.size(if (glyph == "stop") 17.dp else 22.dp))
                        }
                    }
                }
            }

        }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChatAddSheet(
    client: Client,
    upload: () -> Unit,
    record: () -> Unit,
    camera: () -> Unit,
    materials: () -> Unit,
    speak: () -> Unit,
    close: () -> Unit,
) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val tools = listOf(
        Triple("拍照解题", "camera", camera), Triple("添加图片或文件", "file", upload),
        Triple("已有资料", "book", materials),
        Triple("资料组", "book") { client.chatKnowledgeOpen = true },
        Triple("课堂录音", "audio", record), Triple("英语口述", "chat", speak),
    )
    val full = client.chatAttachmentIds.size >= 5
    ModalBottomSheet(onDismissRequest = { close() }, sheetState = sheet, containerColor = Color.White) {
        if (full) Text("本条已附 5 件。可先移除一件或分次发送。",Modifier.padding(16.dp))
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)
            .padding(bottom = 18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val columns = if(androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp>=610)3 else 2
            tools.chunked(columns).forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { (label, icon, run) ->
                        FilledTonalButton(onClick = { close(); run() }, Modifier.weight(1f),contentPadding=PaddingValues(8.dp),
                            enabled = label !in listOf("拍照解题","添加图片或文件","已有资料") ||
                                (!full && client.chatLoaded && !client.chatBusy && !client.chatWaiting && !client.chatNeedsRefresh)) {
                            CalmGlyph(icon, Modifier.size(19.dp))
                            Spacer(Modifier.width(6.dp))
                            Text(label,fontSize=14.sp)
                        }
                    }
                    repeat(columns-row.size){Spacer(Modifier.weight(1f))}
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChatMaterials(client: Client, close:()->Unit) {
    var search by remember { mutableStateOf("") }
    val files = client.files.filter { it.name.contains(search.trim(),ignoreCase=true) || it.course?.contains(search.trim(),true)==true }
    ModalBottomSheet(onDismissRequest=close, sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true)) {
        OutlinedTextField(search,{search=it},label={Text("按文件名查找，也可输入课程名")},singleLine=true,modifier=Modifier.fillMaxWidth().padding(horizontal=16.dp))
        if (files.isEmpty()) Text("没有匹配的资料",Modifier.padding(20.dp))
        LazyColumn(Modifier.heightIn(max=440.dp).imePadding()) {
            items(files,key={it.id}) { file ->
                TextButton(onClick={client.attachExisting(file.id);close()},enabled=file.id !in client.chatAttachmentIds,
                    modifier=Modifier.fillMaxWidth().padding(horizontal=12.dp)) {
                    Column(Modifier.fillMaxWidth()) {
                        Text(file.name)
                        Text(listOfNotNull(file.course ?: "未归课",file.term,formatSize(file.size).replace(' ','\u00A0')).joinToString(" · "),color=CalmMuted,fontSize=12.sp)
                    }
                }
            }
        }
    }
}

private fun chatItemKey(message: ChatMessage): String {
    if (message.runId.isBlank() || message.data.optBoolean("imported")) return message.id
    return when {
        message.role == "assistant" && message.data.has("engine") && !message.data.has("kind") -> "answer:${message.runId}"
        message.role == "user" && !message.data.has("reply_to") -> "prompt:${message.runId}"
        else -> message.id
    }
}

@Composable
private fun CalmBubble(text: String, mine: Boolean, highlighted:Boolean=false, streaming:Boolean=false, extra: (@Composable () -> Unit)? = null, onLongPress: (String) -> Unit) {
    val clipboard = LocalClipboardManager.current
    val currentText by rememberUpdatedState(text)
    val onSelect by rememberUpdatedState(onLongPress)
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val bubbleWidth = if (mine) Modifier.widthIn(max = maxWidth * .87f) else Modifier.fillMaxWidth()
        Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
            Surface(
                color = if(highlighted)Color(0xFFDAE8FF) else if (mine) Color(0xFFF1F3F5) else Color.White,
                shape = RoundedCornerShape(22.dp),
                modifier = bubbleWidth.pointerInput(Unit) { detectTapGestures(onLongPress = { onSelect(currentText) }) }
                    .semantics { customActions = listOf(CustomAccessibilityAction("复制消息") {
                        clipboard.setText(AnnotatedString(text)); true
                    }) },
            ) {
                SelectionContainer {
                    Column(Modifier.padding(horizontal = if(mine)17.dp else 3.dp, vertical = if(mine)15.dp else 5.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        if (text.isNotBlank()) {
                            if (mine) Text(text, fontSize = 17.sp, lineHeight = 28.sp)
                            else LearningText(text, streaming = streaming)
                        }
                        extra?.invoke()
                    }
                }
            }
        }
    }
}

@Composable
private fun ClassroomReplay(clip:JSONObject, open:(JSONObject)->Unit) {
    val label=remember(clip){
        java.text.SimpleDateFormat("M 月 d 日",java.util.Locale.CHINA).format(java.util.Date(clip.optLong("lesson_starts")*1000L))
    }
    Surface(onClick={open(clip)},shape=RoundedCornerShape(14.dp),color=Color(0xfff3f6fb),
        modifier=Modifier.padding(top=10.dp)) {
        Row(Modifier.padding(horizontal=14.dp,vertical=10.dp),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(12.dp)) {
            Box(Modifier.size(34.dp).background(Color(0xffe3ecfe), CircleShape),contentAlignment=Alignment.Center) {
                Text("▶",color=CalmBlue,fontSize=14.sp)
            }
            Column {
                Text(clip.optString("course")+" · "+label,fontSize=14.sp)
                Text("回听原声　"+recordingClock(clip.getLong("start_ms"))+"–"+recordingClock(clip.getLong("end_ms")),
                    color=CalmMuted,fontSize=13.sp)
            }
        }
    }
}
