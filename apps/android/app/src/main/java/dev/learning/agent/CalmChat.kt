package dev.learning.agent

import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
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
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CalmChat(client: Client, record: () -> Unit, upload: () -> Unit) {
    val list = rememberLazyListState()
    var query by rememberSaveable { mutableStateOf("") }
    var add by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<String?>(null) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val following by remember { derivedStateOf { !list.canScrollBackward } }
    val visibleMessages = remember(client.messages, query) {
        client.messages.filter { query.isBlank() || it.text.contains(query, true) }.asReversed()
    }

    LaunchedEffect(client.messages.size, client.partial, client.chatBusy) {
        // Streaming updates can arrive during Scaffold's measure pass. Defer the
        // position change to the next layout instead of forcing a nested measure.
        if (following && list.layoutInfo.totalItemsCount > 0) list.requestScrollToItem(0)
    }

    fun send() {
        if (client.chatDraft.isBlank() || client.chatBusy || !client.chatLoaded || client.chatRunning || client.chatNeedsRefresh) return
        keyboard?.hide()
        focus.clearFocus()
        query = ""
        list.requestScrollToItem(0)
        client.ask()
    }

    Column(Modifier.fillMaxSize()) {
        if (client.chatSearchOpen) TextField(
            query, { query = it }, placeholder = { Text("搜索对话…") }, singleLine = true,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            shape = RoundedCornerShape(18.dp), colors = calmSearchColors(),
        )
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
                    else Text("正在思考…", fontSize = 14.sp, color = CalmMuted,
                        modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp))
                }
                items(visibleMessages) { message ->
                    CalmBubble(message.text, message.role == "user") { selected = it }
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
        // A raised, borderless surface works on every supported Android version.
        // Blur is deliberately not applied to the input or the message text.
        Surface(
            shape = RoundedCornerShape(28.dp), color = Color.White,
            shadowElevation = 3.dp, tonalElevation = 0.dp,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
        ) {
            Row(Modifier.padding(horizontal = 4.dp, vertical = 5.dp), verticalAlignment = Alignment.Bottom) {
                BasicTextField(
                    value = client.chatDraft,
                    onValueChange = { if (it.length <= 4000) client.chatDraft = it },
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
                val canSend = client.chatLoaded && !client.chatRunning && !client.chatNeedsRefresh && client.chatDraft.isNotBlank()
                val action = when {
                    client.chatBusy && client.chatLoaded -> "stop"
                    client.chatDraft.isBlank() -> "plus"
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
    if (add) ModalBottomSheet(onDismissRequest = { add = false }, containerColor = Color.White) {
        Column(Modifier.padding(24.dp)) {
            Text("添加", style = MaterialTheme.typography.titleLarge)
            TextButton(onClick = { add = false; record() }) { Text("课堂录音") }
            TextButton(onClick = { add = false; upload() }) { Text("上传学习资料") }
            Spacer(Modifier.height(20.dp))
        }
    }
    if (selected != null) ModalBottomSheet(onDismissRequest = { selected = null }, containerColor = Color.White) {
        Column(Modifier.padding(24.dp)) {
            TextButton(onClick = { clipboard.setText(AnnotatedString(selected!!)); selected = null }) { Text("复制") }
            TextButton(onClick = { selected = null }) { Text("关闭") }
            Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable
private fun CalmBubble(text: String, mine: Boolean, onLongPress: (String) -> Unit) {
    val clipboard = LocalClipboardManager.current
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val bubbleWidth = if (mine) Modifier.widthIn(max = maxWidth * .87f) else Modifier.fillMaxWidth()
        Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
            Surface(
                color = if (mine) Color(0xFFEAF0FC) else Color(0xFFF6F6F7),
                shape = RoundedCornerShape(22.dp),
                modifier = bubbleWidth.pointerInput(text) { detectTapGestures(onLongPress = { onLongPress(text) }) }
                    .semantics { customActions = listOf(CustomAccessibilityAction("复制消息") {
                        clipboard.setText(AnnotatedString(text)); true
                    }) },
            ) {
                SelectionContainer {
                    Box(Modifier.padding(horizontal = 17.dp, vertical = 15.dp)) {
                        if (mine) Text(text, fontSize = 17.sp, lineHeight = 28.sp) else LearningText(text)
                    }
                }
            }
        }
    }
}
