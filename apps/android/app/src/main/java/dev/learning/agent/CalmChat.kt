package dev.learning.agent

import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmChat(client: Client, openExam: () -> Unit, record: () -> Unit, upload: () -> Unit, openFile: (org.json.JSONObject) -> Unit, saveFile: (Asset) -> Unit, showGoal: (String) -> Unit = {}, quiet: Boolean = false, camera: () -> Unit = {}, pendingMessage:String="", consumed:()->Unit={}, resumeReader:(()->Unit)?=null, dismissResume:()->Unit={}) {
    val list = key(client.conversationId) { rememberLazyListState() }
    var query by rememberSaveable { mutableStateOf("") }
    var add by remember { mutableStateOf(false) }
    var speech by remember { mutableStateOf(false) }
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
    var scrollOnSend by remember(list) { mutableStateOf(false) }
    val showLive = contextPage == null && query.isBlank()
    // The message list only needs to know when the composer becomes empty.
    // Reading the entire draft here invalidates the conversation on every key.
    val draftEmpty by remember(client) { derivedStateOf { client.chatDraft.isEmpty() } }
    val mayContinue = showLive && client.chatLoaded && !client.chatBusy && !client.chatWaiting &&
        !client.chatSearchOpen && !client.chatHistoryOpen && draftEmpty && !quiet &&
        client.mode == LearningMode.Auto && client.chatContext == null && client.chatAttachmentIds.isEmpty() && !speech && !add && selected == null
    val showLoading = !client.chatLoaded && client.chatNotice.isBlank()
    val showEmpty = client.chatLoaded && client.messages.isEmpty() && contextPage == null
    val previewRun = client.chatPreviewRunId.takeIf { showLive && client.chatLoaded && client.chatBusy }
    val showQuestion = showLive && client.chatWaiting
    val visibleMessages = remember(contextPage, client.messages, showQuestion, client.chatPreviewRunId) {
        (contextPage ?: client.messages).asReversed().filterNot { message ->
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
    LaunchedEffect(pendingPage, client.conversationId) {
        while (pendingPage) {
            kotlinx.coroutines.delay(10_000)
            if (window.hasWindowFocus()) client.refreshPageRequests()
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
                }}){Text(item.getString("text").take(135),maxLines=2,overflow=TextOverflow.Ellipsis)}
            }
        }
        if(contextPage!=null)TextButton(onClick={contextPage=null;focused="";list.requestScrollToItem(0)}){Text("回到最新消息")}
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
                        return@items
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
                        return@items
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
                        return@items
                    }
                    CalmBubble(if (message.data.optJSONArray("products")?.objects()?.any { it.has("visualization")||it.has("research_report") } == true) "" else message.text, message.role == "user", highlighted = focused==message.id, extra = {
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
                        val location = message.data.optJSONObject("study_source")
                        message.data.optJSONObject("study_prompt")?.let { original ->
                            var expanded by rememberSaveable(message.id) { mutableStateOf(false) }
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                TextButton(onClick = { expanded = !expanded }) {
                                    Text(if (expanded) "收起原题" else "查看原题与选项")
                                }
                                if (!assessment && !message.data.isNull("study_receipt") && location?.optBoolean("unavailable") != true && location?.optBoolean("changed") != true) {
                                    TextButton(enabled = client.canAskStudy, onClick = {
                                        query = ""; contextPage = null; focused = ""
                                        client.askStudy("换个条件，再考我一道变式题", org.json.JSONObject()
                                            .put("activity_id", message.data.getString("study_receipt")))
                                        scrollOnSend = true
                                    }) { Text("再练一道") }
                                }
                            }
                            if (expanded) {
                                LearningText(original.getString("question"))
                                val choices = original.getJSONArray("options")
                                repeat(choices.length()) { n -> LearningText(('A' + n) + "  " + choices.getString(n)) }
                            }
                        }
                        location?.let { StudyLocation(it, openFile) }
                        message.data.optJSONArray("reminders")?.objects()?.forEach { goal ->
                            ReminderReceipt(client, goal, showGoal)
                        }
                        message.data.optJSONArray("products")?.objects()?.forEach { product ->
                            product.optJSONObject("mastery_question")?.let { card -> AgentMasteryCard(client, card) }
                            product.optJSONObject("research_outline")?.let { outline -> AgentResearchOutline(client, message, outline) }
                            product.optJSONObject("visualization")?.let { value -> AgentVisualization(value) }
                            product.optJSONObject("research_report")?.let { AgentReport(client,message) }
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
                                    val source=client.chatContext?.optionalText("course_id")
                                    if(source!=null)body.put("course_id",source)
                                    val result=client.apiCall("agent/conversations/${client.conversationId}/messages/${message.id}/collect","POST",body) as org.json.JSONObject
                                    openFile((result.optJSONObject("source")?:org.json.JSONObject()).put("note_id",result.getString("id")))
                                }catch(e:kotlinx.coroutines.CancellationException){throw e}
                                catch(_:Exception){searchError="学习成果暂时无法保存"}
                            }}
                            if(report)TextButton(onClick={action(null)}){Text("收进资料库")}
                            repeat(visuals){index->TextButton(onClick={action(index)}){Text(if(visuals>1)"保存图 "+(index+1)+" 到资料库" else "收进资料库")}}
                        }
                        message.data.optJSONArray("files")?.objects()?.forEach { file ->
                            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                                TextButton(onClick={openFile(org.json.JSONObject().put("asset_id",file.getString("id")).put("name",file.getString("name")))},modifier=Modifier.weight(1f)){
                                    Column {
                                        Text(file.getString("name"),color=MaterialTheme.colorScheme.onSurface)
                                        file.optString("preparation").takeIf { it.isNotBlank() }?.let {
                                            Text(it,fontSize=12.sp,lineHeight=17.sp,color=CalmMuted)
                                        }
                                    }
                                }
                                TextButton(onClick={saveFile(Asset(file.getString("id"),file.getString("name"),file.getLong("size")))}){Text("保存")}
                            }
                        }
                    }) { selectedMessage = message.takeIf { it.ordinal > 0 && it.role in setOf("user","assistant") }; selected = it }
                    val snapshot = message.data.optJSONObject("context")?.optJSONObject("workspace")
                    if (snapshot != null) {
                        val target = snapshot.optJSONObject("target")
                        TextButton(onClick = { scope.launch {
                            try { openFile(client.openSnapshot(snapshot.getString("workspace_ref"))) }
                            catch (e: kotlinx.coroutines.CancellationException) { throw e }
                            catch (_: Exception) { searchError = "暂时无法打开原页，请检查网络和资料权限。" }
                        } }) { Text("查看" + (if (snapshot.has("selection")) "选区" else "原件") +
                            " · " + snapshot.optString("title") + " 第 " + target?.optInt("page") + " 页") }
                    }
                    if(message.role!="user"&&message.text.isNotBlank()&&message.data.optString("kind") !in listOf("question","scheduled_result")&&
                        message.data.optJSONArray("products")?.objects()?.none{it.has("visualization")||it.has("research_report")}!=false){
                        val source=message.data.optJSONObject("study_source")
                        AnswerActions(client,message.text,source,!assessment&&!message.data.has("study_prompt")&&!message.data.has("study_now")&&
                            source?.optBoolean("unavailable")!=true&&source?.optBoolean("changed")!=true&&
                            (message.data.optJSONArray("reminders")?.length()?:0)==0,openFile,message.data.optionalText("study_skill").orEmpty()){prompt->
                            query="";contextPage=null;focused=""
                            client.askStudy(prompt,null)
                            scrollOnSend=true
                        }
                    }
                }
                if(contextPage==null&&client.olderChatBefore>0)item(key = "chat-older") {
                    TextButton(enabled=!client.olderChatBusy,onClick=client::loadOlderChat){
                        Text(if(client.olderChatBusy)"正在读取…" else "查看更早消息")
                    }
                }
            }
            androidx.compose.animation.AnimatedVisibility(
                visible = !following && query.isBlank() && client.messages.isNotEmpty() && (newestStudy == null || list.firstVisibleItemIndex > 0),
                modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 12.dp),
                enter = fadeIn(), exit = fadeOut(),
            ) {
                Surface(shape = CircleShape, color = Color.White.copy(alpha = .97f),
                    shadowElevation = 3.dp, tonalElevation = 0.dp) {
                    CalmIcon("down", "回到最新消息") { scope.launch { list.animateScrollToItem(0) } }
                }
            }
        }
        if(searchError.isNotBlank()&&!client.chatSearchOpen)Text(searchError,Modifier.padding(horizontal=20.dp),color=MaterialTheme.colorScheme.error,fontSize=13.sp)
        if (client.chatNotice.isNotBlank()) Row(
            Modifier.padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(client.chatNotice, Modifier.weight(1f), fontSize = 13.sp, color = CalmMuted)
            TextButton(onClick = client::loadChat) { Text("重试") }
        }
        if (!showEmpty && client.messages.isNotEmpty()) key(client.conversationId) {
            val tail = visibleMessages.firstOrNull()?.data
            val unfinished = tail?.has("page_wait") == true || tail?.has("study_pages") == true ||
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
        Column(Modifier.heightIn(max = 210.dp).verticalScroll(rememberScrollState())) {
            ChatContextAndFiles(client)
        }
        ChatComposer(client, add = { add = true }, send = ::send)
    }
    if (add) ChatAddSheet(client, upload, record, camera, openExam, speak = { speech = true }, close = { add = false })
    if (speech) SpeechPractice(client, { speech = false }) { reviewed ->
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
                TextButton(onClick = { client.quote = item; selected = null }) { Text("“ 引用这条消息") }
            }
            TextButton(onClick = {
                val source = org.json.JSONObject().put("note_id","new").put("draft_title","学习笔记")
                    .put("draft_content",selected.orEmpty().take(64000))
                client.chatContext?.let { ctx -> if(!ctx.isNull("course_id"))source.put("course_id",ctx.getString("course_id")) }
                selected=null;openFile(source)
            }) { Text("补入笔记") }
            TextButton(onClick = { selected = null }) { Text("关闭") }
            Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable
private fun ChatContextAndFiles(client: Client) {
    val context = androidx.compose.ui.platform.LocalContext.current
    client.quote?.let { item ->
        Row(Modifier.padding(horizontal=20.dp),verticalAlignment=Alignment.CenterVertically) {
            Text("“ " + item.text, Modifier.weight(1f), maxLines=2, overflow=TextOverflow.Ellipsis, color=CalmMuted)
            CalmIcon("close","移除引用"){ client.quote=null }
        }
    }
    if (client.mode != LearningMode.Auto) MethodPanel(client)
    client.chatContext?.let { ctx ->
        Row(Modifier.padding(start = 24.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(ctx.optString("note_title", ctx.optString("asset_name", ctx.optString("course", "当前资料"))) +
                if (ctx.has("asset_id") && ctx.has("page")) " · 第 " + ctx.optInt("page") + " 页" +
                    (if (ctx.optJSONObject("workspace")?.has("selection") == true) "选区" else "") else "",
                Modifier.weight(1f), fontSize = 12.sp, color = CalmMuted, maxLines = 2)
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
                            uploadTask != null -> "正在上传…"
                            else -> "文件已移除"
                        }
                        if (status != null) Text(status, fontSize = 12.sp, color = CalmMuted)
                    }
                    if (uploadTask?.state == FileUploadState.FAILED) {
                        TextButton(onClick = { client.retryFile(context.contentResolver, id) }) { Text("重试") }
                    }
                    if ((file != null || uploadTask == null || uploadTask.state == FileUploadState.FAILED) && !client.chatNeedsRefresh) {
                        CalmIcon("close", "从消息移除附件") { client.removeChatAttachment(id) }
                    }
                }
            }
        }
    }
}

@Composable
private fun ChatComposer(client: Client, add: () -> Unit, send: () -> Unit) {
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    // A raised, borderless surface works on every supported Android version.
    // Blur is deliberately not applied to the input or the message text.
    Surface(
        shape = RoundedCornerShape(28.dp), color = Color.White,
        shadowElevation = 3.dp, tonalElevation = 0.dp,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
    ) {
        Row(Modifier.padding(horizontal = 4.dp, vertical = 5.dp), verticalAlignment = Alignment.Bottom) {
            if (client.chatLoaded && !client.chatWaiting && !client.chatBusy && !client.chatNeedsRefresh &&
                !client.chatSubmitting
            ) {
                CalmIcon("plus", "添加附件") {
                    keyboard?.hide()
                    focus.clearFocus()
                    add()
                }
            }
            BasicTextField(
                value = client.chatDraft,
                onValueChange = { if (it.length <= 16000) client.chatDraft = it },
                textStyle = LocalTextStyle.current.copy(fontSize = 17.sp, lineHeight = 27.sp),
                maxLines = 4, keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { send() }),
                modifier = Modifier.weight(1f).padding(start = 15.dp, end = 4.dp, top = 11.dp, bottom = 11.dp)
                    .semantics { contentDescription = "向阿蓝提问" },
                decorationBox = { inner ->
                    if (client.chatDraft.isEmpty()) Text(when {
                        client.chatWaiting -> "回复阿蓝…"
                        client.mode == LearningMode.Research -> "写下研究问题和范围…"
                        client.mode == LearningMode.Visual -> "描述想交互探索的现象…"
                        client.mode == LearningMode.Socratic -> if (client.teaching?.step == 0) "说说你卡在哪一步…" else "回答刚才的问题…"
                        client.mode == LearningMode.Feynman -> if (client.teaching?.step == 0) "用自己的话讲一个概念…" else "根据反馈再讲一遍…"
                        else -> "发消息…"
                    }, color = Color(0xFF969CA5), fontSize = 17.sp, maxLines = 2)
                    inner()
                },
            )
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChatAddSheet(
    client: Client,
    upload: () -> Unit,
    record: () -> Unit,
    camera: () -> Unit,
    openExam: () -> Unit,
    speak: () -> Unit,
    close: () -> Unit,
) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val tools = listOfNotNull(
        if (client.chatAttachmentIds.size < 5) Triple("拍照解题", "camera", camera) else null,
        if (client.chatAttachmentIds.size < 5) Triple("添加图片或文件", "file", upload) else null,
        Triple("选学习资料", "book") { client.chatKnowledgeOpen = true },
        Triple("课堂录音", "mic", record),
        Triple("英语口述", "chat") { speak() },
    )
    ModalBottomSheet(onDismissRequest = { close() }, sheetState = sheet, containerColor = Color.White) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)
            .padding(bottom = 18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            tools.chunked(2).forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { (label, icon, run) ->
                        FilledTonalButton(onClick = { close(); run() }, Modifier.weight(1f)) {
                            CalmGlyph(icon, Modifier.size(19.dp))
                            Spacer(Modifier.width(6.dp))
                            Text(label)
                        }
                    }
                }
            }
            Text("学习方法", color = CalmMuted, fontSize = 13.sp)
            LearningMode.entries.chunked(2).forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { choice ->
                        FilterChip(selected = client.mode == choice, onClick = {
                            close()
                            if (choice == LearningMode.Exam) openExam()
                            else if (client.mode != choice) client.chooseMode(choice)
                        }, label = { Text(choice.label) }, modifier = Modifier.weight(1f))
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
internal fun ChatPreferences(client: Client) {
    Text("帮助程度", color=CalmMuted, fontSize=13.sp)
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
        listOf("light" to "轻度", "medium" to "中度", "deep" to "深度").forEach { (id, name) ->
            FilterChip(selected=client.helpLevel==id, onClick={client.changeHelp(level=id)}, label={ Text(name) })
        }
    }
    Text("思考投入", color=CalmMuted, fontSize=13.sp)
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
        listOf("auto" to "自动", "high" to "深度思考").forEach { (id, name) ->
            FilterChip(selected=client.reasoningEffort==id, onClick={client.changeHelp(effort=id)}, label={ Text(name) })
        }
    }
}
