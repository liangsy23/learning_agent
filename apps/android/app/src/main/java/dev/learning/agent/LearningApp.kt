package dev.learning.agent

import android.Manifest
import android.app.AlarmManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.font.FontWeight
import java.text.DateFormat
import java.util.Date
import org.json.JSONObject

private val learningColors = lightColorScheme(
    primary = Color(0xFF2864D7),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFEAF0FC),
    onPrimaryContainer = Color(0xFF25272C),
    secondaryContainer = Color(0xFFF5F6F7),
    onSecondaryContainer = Color(0xFF25272C),
    background = Color(0xFFFFFFFF),
    surface = Color(0xFFFFFFFF),
    surfaceVariant = Color(0xFFF5F6F7),
    onSurface = Color(0xFF25272C),
    onSurfaceVariant = Color(0xFF7D828C),
    outline = Color(0xFF8C949E),
    outlineVariant = Color(0xFFECEEF1),
    error = Color(0xFFB42334),
    errorContainer = Color(0xFFFBE6E5),
)

private enum class Page(val label: String) {
    CHAT("对话"),
    ADVICE("跟进"),
    COURSES("课表"),
    FILES("资料"),
    WORKSPACE("学习工作空间"),
    SETTINGS("设置"),
}

private val tabs = listOf(Page.CHAT, Page.ADVICE, Page.COURSES)
private val previewable = setOf("pdf", "ppt", "pptx", "txt", "md")

@Composable
internal fun LearningApp(client: Client, adviceTarget: String?, onAdviceOpened: () -> Unit) {
    androidx.activity.compose.ReportDrawnWhen { !client.restoring }
    MaterialTheme(colorScheme = learningColors) {
        Surface(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
            when {
                client.restoring -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Text("阿蓝", style = MaterialTheme.typography.titleLarge, color = CalmBlue)
                }
                !client.signedIn -> Login(client)
                else -> CalmSignedIn(client, adviceTarget, onAdviceOpened)
            }
        }
    }
}

@Composable
private fun Login(client: Client) {
    var password by remember { mutableStateOf("") }
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Spacer(Modifier.height(16.dp))
        Image(painterResource(R.drawable.alan_portrait), contentDescription = null, contentScale = ContentScale.Crop,
            modifier = Modifier.size(72.dp).clip(RoundedCornerShape(20.dp)))
        Text("阿蓝", style = MaterialTheme.typography.headlineSmall)
        Text(
            "你的个人学习伙伴",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        OutlinedTextField(
            client.origin,
            { client.origin = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("服务地址") },
            singleLine = true,
            enabled = !client.busy,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
        )
        OutlinedTextField(
            client.account,
            { client.account = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("账号") },
            singleLine = true,
            enabled = !client.busy,
        )
        OutlinedTextField(
            password,
            { password = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("密码") },
            singleLine = true,
            enabled = !client.busy,
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        )
        Button(
            onClick = { client.login(password) },
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(999.dp),
            enabled = !client.busy && client.account.isNotBlank() && password.isNotEmpty(),
        ) {
            Text("登录")
        }
        if (client.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (client.notice.isNotBlank()) Text(client.notice, color = MaterialTheme.colorScheme.error)
    }
}

@Composable
private fun SignedInApp(client: Client, openAdvice: Boolean, onAdviceOpened: () -> Unit) {
    val context = LocalContext.current
    var page by rememberSaveable { mutableStateOf(Page.CHAT) }
    var menuParent by rememberSaveable { mutableStateOf(Page.CHAT) }
    var workspaceParent by rememberSaveable { mutableStateOf(Page.CHAT) }
    var sourceJson by rememberSaveable { mutableStateOf("{}") }
    var menuOpen by remember { mutableStateOf(false) }
    var preferenceOpen by rememberSaveable { mutableStateOf(false) }
    var recordingDetails by rememberSaveable { mutableStateOf(false) }
    var recordingNotice by remember { mutableStateOf("") }
    val workspaceDrafts = remember { WorkspaceDrafts() }
    val capture by Recorder.captureState.collectAsState()
    val recordings = rememberRecordingItems(client)
    val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) client.upload(context.contentResolver, uri)
    }
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val selected = client.selected
        if (uri != null && selected != null) client.save(context.contentResolver, uri, selected)
        client.selected = null
    }
    val download: (Asset) -> Unit = {
        client.selected = it
        save.launch(it.name)
    }
    val openWorkspace: (JSONObject) -> Unit = {
        sourceJson = it.toString()
        workspaceParent = page
        page = Page.WORKSPACE
    }
    val back: () -> Unit = {
        page = when (page) {
            Page.WORKSPACE -> workspaceParent
            Page.FILES, Page.SETTINGS -> menuParent
            else -> Page.CHAT
        }
    }
    BackHandler(enabled = page != Page.CHAT && page != Page.WORKSPACE, onBack = back)
    LaunchedEffect(openAdvice) {
        if (openAdvice) {
            onAdviceOpened()
            menuParent = Page.CHAT
            page = Page.ADVICE
        }
    }
    LaunchedEffect(page, client.busy) {
        when (page) {
            Page.CHAT -> if (!client.chatLoaded && client.chatNotice.isBlank()) client.loadChat()
            Page.ADVICE -> if (!client.adviceLoaded && !client.busy && client.notice.isBlank()) client.loadAdvice()
            else -> Unit
        }
    }
    LaunchedEffect(page) {
        when (page) {
            Page.CHAT -> if (!client.adviceLoaded) client.loadAdvice()
            Page.COURSES -> {
                client.syncClasses()
                if (!client.filesLoaded) client.loadFiles()
            }
            Page.FILES -> if (!client.filesLoaded) client.loadFiles()
            else -> Unit
        }
    }

    Scaffold(
        containerColor = learningColors.background,
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        topBar = {
            Surface(color = learningColors.surface) {
                Column {
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box {
                            IconButton(
                                onClick = { menuOpen = true },
                                modifier = Modifier.semantics { contentDescription = "更多" },
                            ) {
                                Canvas(Modifier.size(22.dp)) {
                                    for (y in listOf(.26f, .5f, .74f)) {
                                        drawLine(
                                            color = learningColors.onSurface,
                                            start = Offset(size.width * .12f, size.height * y),
                                            end = Offset(size.width * .88f, size.height * y),
                                            strokeWidth = 1.9.dp.toPx(),
                                        )
                                    }
                                }
                            }
                            DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                                DropdownMenuItem(text = { Text("学习建议") }, onClick = {
                                    menuOpen = false
                                    if (page in tabs) menuParent = page
                                    page = Page.ADVICE
                                    client.loadAdvice()
                                })
                                DropdownMenuItem(text = { Text("学习工作空间") }, onClick = {
                                    menuOpen = false
                                    if (page != Page.WORKSPACE) openWorkspace(JSONObject())
                                })
                                DropdownMenuItem(text = { Text("关于你 · 学习偏好") }, onClick = {
                                    menuOpen = false
                                    preferenceOpen = true
                                })
                                DropdownMenuItem(text = { Text("资料文件库") }, onClick = {
                                    menuOpen = false
                                    if (page in tabs) menuParent = page
                                    page = Page.FILES
                                })
                                DropdownMenuItem(text = { Text("刷新对话") }, onClick = {
                                    menuOpen = false
                                    page = Page.CHAT
                                    client.loadChat()
                                })
                                DropdownMenuItem(text = { Text("录音详情") }, onClick = {
                                    menuOpen = false
                                    recordingDetails = true
                                })
                                DropdownMenuItem(text = { Text("设置") }, onClick = {
                                    menuOpen = false
                                    if (page in tabs) menuParent = page
                                    page = Page.SETTINGS
                                })
                            }
                        }
                        Text(
                            "阿蓝",
                            style = MaterialTheme.typography.titleLarge,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(
                            onClick = { preferenceOpen = true },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Text("关于你", style = MaterialTheme.typography.labelLarge)
                        }
                        RecordingButton(capture) { recordingNotice = it }
                    }
                    RecordingStatus(capture, recordings.firstOrNull(), recordingNotice) { recordingDetails = true }
                    HorizontalDivider(color = learningColors.outlineVariant)
                }
            }
        },
        bottomBar = {
            if (page in tabs) {
                NavigationBar(
                    containerColor = learningColors.surface,
                    tonalElevation = 0.dp,
                    windowInsets = WindowInsets(0, 0, 0, 0),
                ) {
                    tabs.forEach { tab ->
                        val unread = if (tab == Page.ADVICE) client.unreadAdviceCount else 0
                        NavigationBarItem(
                            selected = page == tab,
                            onClick = {
                                page = tab
                                if (tab == Page.ADVICE) client.loadAdvice()
                            },
                            icon = {
                                if (unread > 0) {
                                    BadgedBox(badge = { Badge { Text(unread.toString()) } }) {
                                        TabIcon(tab)
                                    }
                                } else {
                                    TabIcon(tab)
                                }
                            },
                            label = { Text(tab.label) },
                        )
                    }
                }
            }
        },
    ) { insets ->
        Box(Modifier.fillMaxSize().padding(insets).padding(horizontal = 16.dp)) {
            when (page) {
                Page.CHAT -> StudyChat(client, openWorkspace) {
                    page = Page.ADVICE
                    client.loadAdvice()
                }
                Page.COURSES -> TimetableAndMaterialsPage(
                    recordings = recordings,
                    openRecordings = { recordingDetails = true },
                    client = client,
                    upload = { open.launch(arrayOf("*/*")) },
                    openWorkspace = openWorkspace,
                    download = download,
                    openSettings = {
                        menuParent = Page.COURSES
                        page = Page.SETTINGS
                    },
                )
                Page.FILES -> CourseFiles(client, FileAssignment(), openWorkspace, download)
                Page.ADVICE -> AdviceInbox(client, back, openWorkspace, download) { prompt ->
                    client.chatDraft = prompt
                    page = Page.CHAT
                }
                Page.WORKSPACE -> {
                    val source = remember(sourceJson) { JSONObject(sourceJson) }
                    key(sourceJson) {
                        StudentWorkspace(client, source, back, workspaceDrafts, openWorkspace) { text, hint ->
                            client.askStudy(text, hint)
                            page = Page.CHAT
                        }
                    }
                }
                Page.SETTINGS -> SettingsPage(client, back, capture.phase == CapturePhase.IDLE)
            }
        }
    }
    if (preferenceOpen) LearningPreferences(client, close={preferenceOpen = false})
    if (recordingDetails) RecordingDetails(client, capture, recordings) { recordingDetails = false }
}

@Composable
private fun TabIcon(tab: Page) {
    val ink = LocalContentColor.current
    Canvas(Modifier.size(22.dp)) {
        val stroke = Stroke(width = 1.7.dp.toPx())
        val w = size.width
        val h = size.height
        when (tab) {
            Page.CHAT -> {
                drawRoundRect(ink, Offset(.11f * w, .17f * h), Size(.78f * w, .58f * h), CornerRadius(5.dp.toPx()), style = stroke)
                drawLine(ink, Offset(.32f * w, .75f * h), Offset(.21f * w, .87f * h), stroke.width)
            }
            Page.ADVICE -> {
                drawCircle(ink, radius = .38f * w, center = Offset(.5f * w, .5f * h), style = stroke)
                drawLine(ink, Offset(.34f * w, .52f * h), Offset(.46f * w, .64f * h), stroke.width)
                drawLine(ink, Offset(.46f * w, .64f * h), Offset(.68f * w, .38f * h), stroke.width)
            }
            else -> {
                drawRoundRect(ink, Offset(.14f * w, .18f * h), Size(.72f * w, .68f * h), CornerRadius(4.dp.toPx()), style = stroke)
                drawLine(ink, Offset(.15f * w, .39f * h), Offset(.85f * w, .39f * h), stroke.width)
                for (x in listOf(.31f, .69f)) drawLine(ink, Offset(x * w, .1f * h), Offset(x * w, .3f * h), stroke.width)
            }
        }
    }
}

@Composable
private fun TimetableAndMaterialsPage(
    recordings: List<LocalRecording>,
    openRecordings: () -> Unit,
    client: Client,
    upload: () -> Unit,
    openWorkspace: (JSONObject) -> Unit,
    download: (Asset) -> Unit,
    openSettings: () -> Unit,
) {
    var fileAssignment by remember { mutableStateOf(FileAssignment()) }
    var subTab by rememberSaveable { mutableStateOf(0) }
    Column(Modifier.fillMaxSize().padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = subTab == 0,
                onClick = { subTab = 0 },
                label = { Text("课程安排") },
            )
            FilterChip(
                selected = subTab == 1,
                onClick = {
                    subTab = 1
                    if (!client.filesLoaded) client.loadFiles()
                },
                label = { Text("我的文件 (${client.files.size})") },
            )
        }
        if (subTab == 0) {
            WeekSchedule(client, recordings, openSettings, openRecordings) { assignment ->
                fileAssignment = assignment
                subTab = 1
            }
        } else {
            CourseFiles(client, fileAssignment, openWorkspace, download)
        }
    }
}

@Composable
private fun TimetablePage(client: Client, openSettings: () -> Unit) {
    val context = LocalContext.current
    val date = remember { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT) }
    val nowSec = System.currentTimeMillis() / 1000
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("我的课表", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
            TextButton(onClick = client::syncClasses, enabled = !client.timetableBusy) { Text("刷新课表") }
        }
        if (client.timetableBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (client.timetableNotice.isNotBlank()) Text(client.timetableNotice, color = MaterialTheme.colorScheme.error)
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            TextButton(onClick = openSettings) { Text("开启课堂提醒通知") }
        }
        if (client.timetableLoaded && client.timetable.isEmpty() && !client.timetableBusy && client.timetableNotice.isBlank()) {
            Text("还没有课次，可以在 Web 端添加或导入整学期课表。")
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(client.timetable, key = { it.getString("id") }) { lesson ->
                val sSec = lesson.getLong("starts")
                val eSec = lesson.getLong("ends")
                val starts = date.format(Date(sSec * 1000))
                val ends = date.format(Date(eSec * 1000))
                val ongoing = !lesson.getBoolean("cancelled") && sSec <= nowSec && eSec > nowSec
                val details = buildList {
                    add(lesson.getString("term"))
                    if (!lesson.isNull("teaching_week")) {
                        val pattern = when (lesson.optString("week_pattern")) {
                            "odd" -> "单周"
                            "even" -> "双周"
                            else -> "每周"
                        }
                        add("第 ${lesson.getInt("teaching_week")} 教学周（$pattern）")
                    }
                    lesson.optString("teacher").takeIf { it.isNotBlank() }?.let { add("教师 $it") }
                    lesson.optString("location").takeIf { it.isNotBlank() }?.let { add("地点 $it") }
                    if (lesson.getBoolean("cancelled")) add("已取消")
                }
                OutlinedCard(
                    Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                ) {
                    Column(Modifier.padding(13.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(lesson.getString("course"), style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                            if (ongoing) {
                                Surface(color = Color(0xFFFCF0D5), shape = RoundedCornerShape(999.dp)) {
                                    Text("● 上课中", modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp), style = MaterialTheme.typography.labelSmall, color = Color(0xFF8B4C0B))
                                }
                            }
                        }
                        Text("$starts — $ends", style = MaterialTheme.typography.bodySmall)
                        Text(details.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

@Composable
private fun FilesPage(client: Client, upload: () -> Unit, openWorkspace: (JSONObject) -> Unit, download: (Asset) -> Unit) {
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("我的文件 · ${client.account}", style = MaterialTheme.typography.titleMedium)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = upload, shape = RoundedCornerShape(999.dp), enabled = !client.filesBusy) { Text("上传文件") }
            TextButton(onClick = client::loadFiles, enabled = !client.filesBusy) { Text("刷新") }
        }
        if (client.filesBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (client.filesNotice.isNotBlank()) {
            Text(
                client.filesNotice,
                color = if (client.filesError) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (client.filesLoaded && client.files.isEmpty() && !client.filesBusy && !client.filesError) {
            Text("还没有上传课程资料")
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(client.files, key = { it.id }) { asset ->
                val canRead = asset.name.substringAfterLast('.').lowercase() in previewable
                OutlinedCard(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(asset.name, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            Text(formatSize(asset.size), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        if (canRead) TextButton(onClick = { openWorkspace(JSONObject().put("asset_id", asset.id).put("page", 1)) }) {
                            Text("阅读")
                        }
                        TextButton(onClick = { download(asset) }, enabled = !client.filesBusy) { Text("保存") }
                    }
                }
            }
        }
    }
}

internal fun formatSize(bytes: Long): String = when {
    bytes >= 1024 * 1024 -> "%.1f MB".format(bytes.toDouble() / (1024 * 1024))
    bytes >= 1024 -> "%.1f KB".format(bytes.toDouble() / 1024)
    else -> "$bytes B"
}

@Composable
internal fun SettingsPage(client: Client, back: () -> Unit, canLogout: Boolean, status: @Composable () -> Unit = {}) {
    val context = LocalContext.current
    var hasNotifications by remember {
        mutableStateOf(
            Build.VERSION.SDK_INT < 33 ||
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        )
    }
    val manager = remember { context.getSystemService(AlarmManager::class.java) }
    var hasExactAlarms by remember { mutableStateOf(Build.VERSION.SDK_INT < 31 || manager.canScheduleExactAlarms()) }
    val alarmSettings = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        hasExactAlarms = Build.VERSION.SDK_INT < 31 || manager.canScheduleExactAlarms()
        hasNotifications = Build.VERSION.SDK_INT < 33 ||
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (hasExactAlarms || hasNotifications) client.retryRecordings()
    }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasNotifications = granted
        if (granted) client.retryRecordings()
    }
    val classes = remember(context) { Classes(context) }
    var automatic by remember { mutableStateOf(classes.automaticRecording) }
    var chooseMode by remember { mutableStateOf(false) }
    var micNotice by remember { mutableStateOf(false) }
    fun setAutomatic(value: Boolean) {
        classes.automaticRecording = value
        automatic = classes.automaticRecording
        micNotice = false
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) setAutomatic(true) else micNotice = true
    }
    if (chooseMode) AlertDialog(onDismissRequest = { chooseMode = false },
        title = { Text("课堂录音方式") },
        text = { Text("按课表录音会在上课时开始、下课时结束。手机限制后台麦克风时，你会收到手动开始的提醒。") },
        confirmButton = { TextButton(onClick = {
            chooseMode = false
            if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) setAutomatic(true)
            else micPermission.launch(Manifest.permission.RECORD_AUDIO)
        }) { Text("按课表录音") } },
        dismissButton = { TextButton(onClick = { chooseMode = false; setAutomatic(false) }) { Text("每节课确认") } })
    var showOrigin by remember { mutableStateOf(false) }
    var confirmLogout by remember { mutableStateOf(false) }
    if (confirmLogout) AlertDialog(
        onDismissRequest={confirmLogout=false}, title={Text("退出当前账号？")},
        confirmButton={TextButton(enabled=canLogout,onClick={confirmLogout=false;client.logout()}){Text("退出登录")}},
        dismissButton={TextButton(onClick={confirmLogout=false}){Text("取消")}},
    )
    val version = remember { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() }
    CalmSecondaryPage("设置", back, status) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(top = 16.dp, bottom = 28.dp)) {
            Surface(color = Color(0xFFF5F6F8), shape = RoundedCornerShape(18.dp)) {
                Row(Modifier.fillMaxWidth().padding(18.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Surface(color = Color.White, shape = CircleShape, modifier = Modifier.size(46.dp)) {
                        Box(contentAlignment = Alignment.Center) { Text(client.account.take(1).uppercase(), fontSize = 20.sp, color = CalmBlue) }
                    }
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(client.account, fontSize = 19.sp, fontWeight = FontWeight.Medium)
                        Text("当前账号", fontSize = 12.sp, color = CalmMuted)
                    }
                }
            }
            CalmLabel("课堂提醒")
            CalmSettingRow("通知提醒", if (hasNotifications) "已开启" else "未开启") {
                if (!hasNotifications && Build.VERSION.SDK_INT >= 33) notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                else alarmSettings.launch(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
            }
            CalmSettingRow("准时提醒", if (hasExactAlarms) "已开启" else "未开启") {
                if (Build.VERSION.SDK_INT >= 31) alarmSettings.launch(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:" + context.packageName)))
            }
            CalmSettingRow("课堂录音方式", if (automatic) "按课表录音" else "每节课确认") { chooseMode = true }
            if (micNotice) Text("需要麦克风权限才能按课表录音。", fontSize = 12.sp, color = CalmMuted)
            CalmLabel("应用")
            CalmSettingRow("服务连接", Uri.parse(client.origin).host ?: client.origin) { showOrigin = !showOrigin }
            if (showOrigin) Text(client.origin, fontSize = 12.sp, color = CalmMuted, modifier = Modifier.padding(vertical = 12.dp))
            Row(Modifier.fillMaxWidth().padding(vertical = 17.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("版本", fontSize = 16.sp, modifier = Modifier.weight(1f))
                Text(version, fontSize = 13.sp, color = CalmMuted)
            }
            CalmDivider()
            if (client.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (client.notice.isNotBlank()) Text(client.notice, fontSize = 13.sp, modifier = Modifier.padding(top = 12.dp))
            TextButton(onClick = { confirmLogout = true }, enabled = !client.busy && canLogout,
                colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error),
                modifier = Modifier.fillMaxWidth().padding(top = 28.dp).heightIn(min = 48.dp)) { Text("退出登录") }
            if (!canLogout) Text("停止录音后可退出账号。", fontSize = 12.sp, color = CalmMuted, modifier = Modifier.padding(top = 4.dp))
        }
    }
}
