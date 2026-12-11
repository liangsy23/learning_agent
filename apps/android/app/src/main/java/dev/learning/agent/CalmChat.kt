package dev.learning.agent

import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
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
internal fun CalmChat(client: Client, record: () -> Unit, upload: () -> Unit, openFile: (org.json.JSONObject) -> Unit, saveFile: (Asset) -> Unit) {
    val list = rememberLazyListState()
    var query by rememberSaveable { mutableStateOf("") }
    var add by remember { mutableStateOf(false) }
    var speech by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<String?>(null) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    val clipboard = LocalClipboardManager.current
    val context = androidx.compose.ui.platform.LocalContext.current
    val scope = rememberCoroutineScope()
    val following by remember { derivedStateOf { !list.canScrollBackward } }
    var searchMatches by remember { mutableStateOf(emptyList<org.json.JSONObject>()) }
    var focused by remember { mutableStateOf("") }
    var searchError by remember { mutableStateOf("") }
    var contextPage by remember { mutableStateOf<List<ChatMessage>?>(null) }
    val visibleMessages = (contextPage?:client.messages).asReversed()
    LaunchedEffect(query,client.conversationId,client.chatSearchOpen) {
        if(query.isBlank()||client.conversationId.isBlank()||!client.chatSearchOpen){searchMatches=emptyList();return@LaunchedEffect}
        kotlinx.coroutines.delay(200)
        try {
            searchMatches=(client.apiCall("agent/conversations/${client.conversationId}/search",
                query="q" to query.trim().take(200)) as org.json.JSONArray).objects()
        } catch(e:kotlinx.coroutines.CancellationException){throw e}
        catch(_:Exception){searchMatches=emptyList()}
    }
    LaunchedEffect(client.conversationId){contextPage=null;focused=""}
    LaunchedEffect(focused,contextPage) {
        if(focused.isNotBlank()){
            val index=visibleMessages.indexOfFirst{it.id==focused}
            if(index>=0)list.requestScrollToItem(index)
        }
    }

    LaunchedEffect(client.messages.size, client.partial, client.chatBusy) {
        // Streaming updates can arrive during Scaffold's measure pass. Defer the
        // position change to the next layout instead of forcing a nested measure.
        if (following && list.layoutInfo.totalItemsCount > 0) list.requestScrollToItem(0)
    }

    fun send() {
        if (!client.canSendChatDraft || client.chatBusy || !client.chatLoaded || client.chatRunning || client.chatNeedsRefresh) return
        keyboard?.hide()
        focus.clearFocus()
        query = "";contextPage=null;focused=""
        list.requestScrollToItem(0)
        client.ask()
    }

    Column(Modifier.fillMaxSize()) {
        AssessmentNotice(client)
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
                state = list, reverseLayout = true, modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 20.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp),
            ) {
                if (!client.chatLoaded && client.chatBusy) item { Text("正在载入对话…", fontSize = 14.sp, color = CalmMuted) }
                if (client.chatLoaded && client.messages.isEmpty()) item {
                    Text("今天想聊点什么？", color = CalmMuted, fontSize = 17.sp,
                        modifier = Modifier.fillMaxWidth().padding(vertical = 120.dp))
                }
                if (client.chatBusy && client.chatLoaded && query.isBlank()) item {
                    if (client.partial.isNotBlank()) CalmBubble(client.partial, false) { selected = it }
                    else Text(if (client.checkingExplanation) "正在核对推导…" else "正在思考…", fontSize = 14.sp, color = CalmMuted,
                        modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp))
                }
                if (client.chatWaiting && query.isBlank()) item {
                    Surface(color = Color(0xFFF6F6F7), shape = RoundedCornerShape(22.dp)) {
                        Box(Modifier.padding(17.dp)) { AgentClarification(client) }
                    }
                }
                items(visibleMessages, key = { it.id }) { message ->
                    if (!(client.chatWaiting && message.data.optString("kind") == "question" && message.runId == client.activeAgentRun?.optString("id")))
                    CalmBubble(if (message.data.optJSONArray("products")?.objects()?.any { it.has("visualization")||it.has("research_report") } == true) "" else message.text, message.role == "user", highlighted = focused==message.id, extra = {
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
                                TextButton(onClick={openFile(org.json.JSONObject().put("asset_id",file.getString("id")).put("name",file.getString("name")))},modifier=Modifier.weight(1f)){Text(file.getString("name"))}
                                TextButton(onClick={saveFile(Asset(file.getString("id"),file.getString("name"),file.getLong("size")))}){Text("保存")}
                            }
                        }
                    }) { selected = it }
                }
                if(contextPage==null&&client.olderChatBefore>0)item {
                    TextButton(enabled=!client.olderChatBusy,onClick=client::loadOlderChat){
                        Text(if(client.olderChatBusy)"正在读取…" else "查看更早消息")
                    }
                }
            }
            androidx.compose.animation.AnimatedVisibility(
                visible = !following && query.isBlank() && client.messages.isNotEmpty(),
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
        client.chatContext?.let { ctx ->
            Row(Modifier.padding(start = 24.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(ctx.optString("note_title", ctx.optString("asset_name", ctx.optString("course", "当前资料"))),
                    Modifier.weight(1f), fontSize = 12.sp, color = CalmMuted, maxLines = 2)
                CalmIcon("close", "移除当前关联上下文") { client.chatContext = null }
            }
        }
        if (client.chatMode != "chat") Row(Modifier.padding(horizontal = 24.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(agentModes[client.chatMode].orEmpty(), Modifier.weight(1f), color = CalmMuted)
            CalmIcon("close", "返回普通对话") { client.chatMode = "chat" }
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
        // A raised, borderless surface works on every supported Android version.
        // Blur is deliberately not applied to the input or the message text.
        Surface(
            shape = RoundedCornerShape(28.dp), color = Color.White,
            shadowElevation = 3.dp, tonalElevation = 0.dp,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
        ) {
            Row(Modifier.padding(horizontal = 4.dp, vertical = 5.dp), verticalAlignment = Alignment.Bottom) {
                if ((client.chatDraft.isNotBlank() || client.chatAttachmentIds.isNotEmpty()) &&
                    client.chatLoaded && !client.chatWaiting && !client.chatBusy && !client.chatNeedsRefresh &&
                    client.chatAttachmentIds.size < 5
                ) {
                    CalmIcon("file", "添加附件") {
                        keyboard?.hide()
                        focus.clearFocus()
                        add = true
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
                        if (client.chatDraft.isEmpty()) Text("发消息…", color = Color(0xFF969CA5), fontSize = 17.sp)
                        inner()
                    },
                )
                val canSend = client.chatLoaded && !client.chatRunning && !client.chatNeedsRefresh && client.canSendChatDraft
                val action = when {
                    client.chatBusy && client.chatLoaded -> "stop"
                    client.chatDraft.isBlank() && client.chatAttachmentIds.isEmpty() -> "plus"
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
                    onClick = { when (action) { "plus" -> { keyboard?.hide(); focus.clearFocus(); add = true }; "stop" -> client.stopChat(); else -> send() } },
                    enabled = action != "up" || canSend,
                    modifier = Modifier.semantics { contentDescription = when (action) { "plus" -> "添加"; "stop" -> "停止生成"; else -> "发送" } },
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
    if (add) {
        val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
        val tools = listOf(
            Triple("添加图片或文件", "file", upload),
            Triple("选学习资料", "book") { client.chatKnowledgeOpen = true },
            Triple("课堂录音", "mic", record),
            Triple("英语口述", "chat") { speech = true },
        )
        ModalBottomSheet(onDismissRequest = { add = false }, sheetState = sheet, containerColor = Color.White) {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)
                .padding(bottom = 18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                tools.chunked(2).forEach { row ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { (label, icon, run) ->
                            FilledTonalButton(onClick = { add = false; run() }, Modifier.weight(1f)) {
                                CalmGlyph(icon, Modifier.size(19.dp))
                                Spacer(Modifier.width(6.dp))
                                Text(label)
                            }
                        }
                    }
                }
                Text("学习方式", color = CalmMuted, fontSize = 13.sp)
                agentModes.entries.chunked(2).forEach { row ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { (id, label) ->
                            FilterChip(selected = client.chatMode == id, onClick = { client.chatMode = id; add = false },
                                label = { Text(label) }, modifier = Modifier.weight(1f))
                        }
                    }
                }
            }
        }
    }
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
private fun CalmBubble(text: String, mine: Boolean, highlighted:Boolean=false, extra: (@Composable () -> Unit)? = null, onLongPress: (String) -> Unit) {
    val clipboard = LocalClipboardManager.current
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val bubbleWidth = if (mine) Modifier.widthIn(max = maxWidth * .87f) else Modifier.fillMaxWidth()
        Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
            Surface(
                color = if(highlighted)Color(0xFFDAE8FF) else if (mine) Color(0xFFEAF0FC) else Color(0xFFF6F6F7),
                shape = RoundedCornerShape(22.dp),
                modifier = bubbleWidth.pointerInput(text) { detectTapGestures(onLongPress = { onLongPress(text) }) }
                    .semantics { customActions = listOf(CustomAccessibilityAction("复制消息") {
                        clipboard.setText(AnnotatedString(text)); true
                    }) },
            ) {
                SelectionContainer {
                    Column(Modifier.padding(horizontal = 17.dp, vertical = 15.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        if (text.isNotBlank()) { if (mine) Text(text, fontSize = 17.sp, lineHeight = 28.sp) else LearningText(text) }
                        extra?.invoke()
                    }
                }
            }
        }
    }
}
