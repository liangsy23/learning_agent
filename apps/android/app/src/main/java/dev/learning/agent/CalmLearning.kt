package dev.learning.agent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

private val coursePalette = listOf(
    Color(0xFF2563EB) to Color(0xFFEFF6FF),
    Color(0xFF0D9488) to Color(0xFFF0FDFA),
    Color(0xFF7C3AED) to Color(0xFFF5F3FF),
    Color(0xFFD97706) to Color(0xFFFFFBEB),
    Color(0xFFDB2777) to Color(0xFFFDF2F8),
    Color(0xFF475569) to Color(0xFFF1F5F9),
)

internal fun courseTint(name: String): Pair<Color, Color> =
    coursePalette[(name.hashCode() and Int.MAX_VALUE) % coursePalette.size]

private val naturalToken = Regex("""\d+|\D+""")

internal fun naturalCompare(a: String, b: String): Int {
    val ta = naturalToken.findAll(a.lowercase(Locale.ROOT)).map { it.value }.toList()
    val tb = naturalToken.findAll(b.lowercase(Locale.ROOT)).map { it.value }.toList()
    for (i in 0 until minOf(ta.size, tb.size)) {
        val na = ta[i].toLongOrNull()
        val nb = tb[i].toLongOrNull()
        val cmp = if (na != null && nb != null) na.compareTo(nb) else ta[i].compareTo(tb[i])
        if (cmp != 0) return cmp
    }
    return ta.size.compareTo(tb.size)
}

internal fun relativeNoteTime(epochSeconds: Double): String {
    if (epochSeconds <= 0.0) return ""
    val diff = ((System.currentTimeMillis() / 1000.0) - epochSeconds).toLong()
    return when {
        diff < 90 -> "刚刚"
        diff < 3600 -> "${diff / 60} 分钟前"
        diff < 86400 -> "${diff / 3600} 小时前"
        diff < 86400 * 7 -> "${diff / 86400} 天前"
        else -> SimpleDateFormat("M月d日", Locale.CHINA).format(Date((epochSeconds * 1000).toLong()))
    }
}

@Composable
internal fun calmSearchColors() = TextFieldDefaults.colors(
    focusedContainerColor = Color(0xFFF3F5F8), unfocusedContainerColor = Color(0xFFF3F5F8),
    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
    cursorColor = CalmBlue,
)

@Composable
internal fun CalmLearning(
    client: Client,
    notes: List<JSONObject>,
    recent: JSONObject?,
    error: String,
    searching: Boolean,
    query: String,
    onQuery: (String) -> Unit,
    onSearch: (Boolean) -> Unit,
    onSubpageChange: (Boolean) -> Unit,
    refresh: () -> Unit,
    read: (JSONObject) -> Unit,
    calendar: () -> Unit,
    manage: (FileAssignment) -> Unit,
    recordings: (String) -> Unit = { calendar() },
    showWeek: Boolean = false,
    toggleWeek: (Boolean) -> Unit = {},
    cancelSearch: () -> Unit = { onSearch(false) },
    onMessage: (String) -> Unit = {},
) {
    var course by rememberSaveable { mutableStateOf("") }
    var focusLesson by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(client.courseLesson,client.timetable) {
        val id=client.courseLesson
        if(id.isNotEmpty()){
            client.timetable.firstOrNull{it.optString("id")==id && !it.optBoolean("cancelled")}?.let{
                course=it.getString("course_id");focusLesson=id;client.courseLesson=""
            }
        }
    }
    var courseTab by rememberSaveable { mutableStateOf("notes") } // "notes" | "files" | "attachments"
    var chatHits by remember { mutableStateOf(emptyList<JSONObject>()) }
    var chatHint by remember { mutableStateOf("") }
    LaunchedEffect(query,searching,client.conversationId){
        chatHits=emptyList()
        chatHint=""
        if(!searching || query.isBlank())return@LaunchedEffect
        if(client.conversationId.isBlank()){chatHint="对话尚未载入";return@LaunchedEffect}
        kotlinx.coroutines.delay(220)
        try{
            chatHits=(client.apiCall("agent/conversations/${client.conversationId}/search",query="q" to query.trim().take(160)) as JSONArray).objects()
            if(chatHits.isEmpty())chatHint="没有找到相关对话"
        }catch(e:CancellationException){throw e}
        catch(_:Exception){chatHint="暂时无法搜索对话"}
    }
    var libFilter by rememberSaveable(searching) { mutableStateOf("all") }
    var selectedTerm by rememberSaveable { mutableStateOf("") }
    var termMenuOpen by remember { mutableStateOf(false) }

    var bodyMatches by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var bodySearching by remember { mutableStateOf(false) }

    val prefs=androidx.compose.ui.platform.LocalContext.current.getSharedPreferences("study-home-"+client.account,0)
    var layout by rememberSaveable { mutableIntStateOf(prefs.getInt("layout",0)) }
    val historyKey=recent?.optJSONObject("source")?.takeIf{it.optionalText("note_id")==null}?.optionalText("asset_id")
    val history=remember(historyKey,prefs){
        (listOfNotNull(historyKey)+prefs.getString("history","").orEmpty().split(',')).filter{it.isNotBlank()}.distinct().take(20)
    }
    LaunchedEffect(history){prefs.edit().putString("history",history.joinToString(",")).apply()}
    var catalogue by remember(client.account){mutableStateOf(emptyList<JSONObject>())}
    LaunchedEffect(client.account,client.timetable,client.timetableBusy){
        if(!client.timetableBusy)try{
            catalogue=(client.apiCall("classroom/courses") as JSONArray).objects().map{
                it.put("course_id",it.getString("id")).put("course",it.getString("name"))
            }
        }catch(e:CancellationException){throw e}catch(_:Exception){ /* Keep cached timetable entries offline. */ }
    }
    val allCourses=remember(catalogue,client.timetable){
        (catalogue+client.timetable).filter{it.optionalText("course_id")!=null}.distinctBy{it.getString("course_id")}
    }
    val terms = remember(allCourses) {
        allCourses.map { it.optString("term") }.filter { it.isNotBlank() }.distinct()
    }
    // Default to the term with the nearest upcoming/recent lesson
    LaunchedEffect(terms, client.timetable) {
        if (terms.isNotEmpty() && selectedTerm!="__ALL__" && selectedTerm !in terms) {
            val nowSec = System.currentTimeMillis() / 1000
            val nearest = client.timetable.filter { !it.optBoolean("cancelled") && it.optString("term") in terms }
                .minByOrNull { kotlin.math.abs(it.optLong("starts") - nowSec) }
            selectedTerm = nearest?.optString("term")?.takeIf { it.isNotBlank() } ?: terms.first()
        }
    }
    val visibleCourses = remember(allCourses, selectedTerm) {
        if (selectedTerm.isBlank() || selectedTerm == "__ALL__") allCourses
        else allCourses.filter { it.optString("term") == selectedTerm }
    }

    val selected = allCourses.find { it.optString("course_id") == course }
    val courseName = selected?.optString("course").orEmpty()
    val groupedIds = if(course.isBlank()) emptySet() else setOf(course)

    var weekShift by rememberSaveable { mutableIntStateOf(0) }
    var showProducts by remember { mutableStateOf(false) }
    if (showProducts && course.isNotBlank()) CourseProducts(client,course,read) { showProducts=false }
    var editStyle by remember { mutableStateOf(false) }
    if (showWeek && course.isBlank() && !searching) QuickWeek(client, weekShift, { weekShift = it },
        { course = it; courseTab = "notes" }, { toggleWeek(false); calendar() }, { toggleWeek(false) })
    if (editStyle && selected != null) CourseStyleDialog(client, selected, { editStyle=false }) { saved ->
        catalogue = catalogue.map { if (it.optString("course_id") == course)
            JSONObject(it.toString()).put("category", saved.optString("category")).put("cover", saved.optString("cover"))
            else it }
        editStyle=false
    }
    val inSubpage = course.isNotBlank() || searching
    LaunchedEffect(inSubpage) { onSubpageChange(inSubpage) }

    var searchHint by remember { mutableStateOf("") }
    var searchAttempt by remember { mutableIntStateOf(0) }
    LaunchedEffect(query, searching, searchAttempt) {
        val clean = query.trim()
        bodyMatches = emptyList()
        searchHint = ""
        if (!searching || clean.length < 2) {
            bodySearching = false
            return@LaunchedEffect
        }
        bodySearching = true
        val extra = mapOf("detail" to "true","expand" to "true")
        delay(220)
        try {
            for (attempt in 0..8) {
                val result = client.apiCall("workspace/library-search", query = "q" to clean.take(160), extraQuery = extra)
                val detail = result as? JSONObject
                val list = (detail?.optJSONArray("matches") ?: result as JSONArray).objects()
                bodyMatches = list
                bodySearching = false
                val pending = detail?.optInt("pending") ?: 0
                val incomplete = detail?.optInt("incomplete") ?: 0
                searchHint = listOfNotNull(
                    if (pending > 0) "还有 ${pending} 份资料正在提取正文。" else null,
                    if (incomplete > 0) "有 ${incomplete} 份正文未能完整检索，可按标题打开原件。" else null
                ).joinToString(" ")
                if (pending == 0 || attempt == 8) break
                delay(minOf(8_000L, 1_500L * (attempt + 1)))
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            bodySearching = false
            searchHint = "正文检索暂时不可用，仍可按标题查找。"
        }
    }

    val timezone = TimeZone.getTimeZone(client.adviceSettings?.optString("timezone")?.takeIf { it.isNotBlank() } ?: "Asia/Shanghai")
    val homeScroll=rememberLazyListState()
    val subScroll=rememberLazyListState()
    val list=if(inSubpage)subScroll else homeScroll
    val keyboard = LocalSoftwareKeyboardController.current

    BackHandler(inSubpage) {
        when {
            searching -> cancelSearch()
            course.isNotBlank() -> { course = ""; onQuery("") }
        }
    }
    val filterKey = listOf(query,course,courseTab,searching,libFilter).joinToString("|")
    var lastFilter by rememberSaveable { mutableStateOf(filterKey) }
    LaunchedEffect(filterKey) {
        if(lastFilter!=filterKey) { lastFilter=filterKey; if(inSubpage)list.scrollToItem(0) }
    }

    Column(Modifier.fillMaxSize().background(if (inSubpage) Color(0xFFFAFBFC) else Color.White)) {
        // Sticky Fixed Header for Course Detail or Full Library (NEVER scrolls off-screen!)
        if (!searching && course.isNotBlank()) {
            val (accent, _) = courseTint(courseName)
            Surface(color = Color.White, shadowElevation = 0.5.dp) {
                Column {
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = 54.dp).padding(horizontal = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CalmIcon("back", "返回课程列表") { course = ""; onQuery("") }
                        Box(Modifier.size(9.dp).background(accent, CircleShape))
                        Spacer(Modifier.width(8.dp))
                        Text(
                            courseName,
                            Modifier.weight(1f),
                            fontSize = 18.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        TextButton(onClick = {
                            read(JSONObject().put("note_id", "new").put("course_id", selected?.optString("course_id")).put("course", courseName))
                        }) { Text("新建", fontSize = 14.sp) }
                        CalmIcon("more", "管理课程资料") { manage(FileAssignment(selected?.optionalText("course_id"))) }
                    }
                    if(focusLesson.isNotBlank())CourseMeeting(client,course,focusLesson)
                    // Sticky Segmented Tabs: Notes | Courseware | Attachments
                    val cNotesCount = notes.count { it.optJSONObject("source")?.optString("course_id") in groupedIds }
                    val cFilesCount = client.files.count { it.courseId in groupedIds && !it.isAttachment() }
                    val cImgsCount = client.files.count { it.courseId in groupedIds && it.isAttachment() }
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)
                            .background(Color(0xFFF2F4F8), RoundedCornerShape(12.dp)).padding(3.dp),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        listOf(
                            Triple("notes", "笔记", cNotesCount),
                            Triple("files", "课件", cFilesCount),
                            Triple("attachments", "附件", cImgsCount),
                        ).forEach { (id, label, count) ->
                            val active = courseTab == id
                            Surface(
                                onClick = { courseTab = id },
                                color = if (active) Color.White else Color.Transparent,
                                shape = RoundedCornerShape(9.dp),
                                shadowElevation = if (active) 1.dp else 0.dp,
                                modifier = Modifier.weight(1f),
                            ) {
                                Box(Modifier.padding(vertical = 7.dp), contentAlignment = Alignment.Center) {
                                    Text(
                                        "$label ($count)",
                                        fontSize = 13.sp,
                                        fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal,
                                        color = if (active) Color(0xFF18202C) else CalmMuted,
                                    )
                                }
                            }
                        }
                    }
                    HorizontalDivider(color = Color(0xFFECEEF2))
                }
            }
        } else if (searching) {
            val focus=remember { FocusRequester() }
            LaunchedEffect(Unit){focus.requestFocus();keyboard?.show()}
            Surface(color = Color.White, shadowElevation = 0.5.dp) {
                Column {
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = 54.dp).padding(horizontal = 8.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CalmIcon("back", "返回") { cancelSearch() }
                        TextField(
                            query, onQuery,
                            placeholder = { Text("搜索对话、资料…", fontSize = 14.sp, maxLines = 1) },
                            singleLine = true,
                            modifier = Modifier.weight(1f).focusRequester(focus).padding(end = 8.dp),
                            shape = RoundedCornerShape(14.dp),
                            colors = calmSearchColors(),
                            trailingIcon = if (query.isNotEmpty()) {
                                { CalmIcon("close", "清空") { onQuery("") } }
                            } else null,
                        )
                    }
                    BoxWithConstraints(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=4.dp)) {
                        val filters=listOf("all" to "全部", "chat" to "对话", "files" to "资料", "notes" to "笔记",
                            "courses" to "课程", "audio" to "录音", "books" to "作业本", "unassigned" to "未归类")
                        val columns = if (maxWidth >= 480.dp * androidx.compose.ui.platform.LocalDensity.current.fontScale) 8 else 4
                        Column {
                            filters.chunked(columns).forEach { group ->
                                Row(Modifier.fillMaxWidth()) {
                                    group.forEach { (id,label) ->
                                        val active = libFilter == id
                                        Surface(selected=active,onClick={libFilter=id},modifier=Modifier.weight(1f),
                                            shape=RoundedCornerShape(10.dp),
                                            color=if(active) Color(0xFFEAF0FA) else Color.Transparent) {
                                            Box(Modifier.heightIn(min=36.dp),contentAlignment=Alignment.Center) {
                                                Text(label,fontSize=13.sp,color=if(active) CalmBlue else CalmMuted,
                                                    fontWeight=if(active) FontWeight.SemiBold else FontWeight.Normal)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    HorizontalDivider(color = Color(0xFFECEEF2))
                }
            }
        }

        LazyColumn(
            state = list,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 10.dp, bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (error.isNotBlank()) {
                item {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(error, Modifier.weight(1f), color = CalmMuted, fontSize = 13.sp)
                        TextButton(onClick = refresh) { Text("重试") }
                    }
                }
            }

            // ============ 1. LEARN HOME ============
            if (!inSubpage && query.isBlank()) {
                item { StudyStatus(client,timezone.toZoneId(),{toggleWeek(true)},{course=it;courseTab="notes"},read) }
                val src=recent?.optJSONObject("source")
                val lastNote=notes.filter{it.optionalText("id")!=src?.optionalText("note_id")}.maxByOrNull{it.optDouble("updated_at",0.0)}
                val previous=history.mapNotNull{id->client.files.find{it.id==id&&!it.isAttachment()&&it.id!=src?.optionalText("asset_id")}}.firstOrNull()
                if(src!=null||lastNote!=null||previous!=null)item {
                    HorizontalDivider(color=Color(0xffe6e8ec))
                    if(src!=null)Row(Modifier.fillMaxWidth().clickable{read(JSONObject(src.toString()))}.padding(vertical=13.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(15.dp)){
                        Surface(Modifier.size(49.dp,62.dp),shape=RoundedCornerShape(3.dp),color=Color.White,border=BorderStroke(1.dp,Color(0xffdae0e7))){
                            ReadingThumbnail(src.optionalText("course")?:allCourses.find{it.optString("course_id")==src.optString("course_id")}?.optString("course")?:recent.optString("title"))
                        }
                        Column{
                            Text("继续阅读",fontSize=12.sp,color=CalmMuted)
                            Text(recent.optString("title").ifBlank{src.optString("name")},fontWeight=FontWeight.SemiBold,fontSize=16.sp,maxLines=2,overflow=TextOverflow.Ellipsis)
                            Text(listOfNotNull(src.optionalText("course"),src.optInt("page").takeIf{it>0}?.let{"第 $it 页"}).joinToString(" · "),fontSize=13.sp,color=CalmMuted)
                        }
                    }
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)){
                        if(lastNote!=null)Column(Modifier.weight(1f).clickable{read(lastNote.asReaderNote())}.padding(vertical=8.dp)){
                            Row(verticalAlignment=Alignment.CenterVertically){CalmGlyph("edit",Modifier.size(14.dp));Spacer(Modifier.width(4.dp));Text("最近笔记",fontSize=12.sp,color=CalmMuted)}
                            Text(lastNote.optString("title"),fontSize=13.sp,maxLines=2,overflow=TextOverflow.Ellipsis)
                        }
                        if(previous!=null)Column(Modifier.weight(1f).clickable{read(previous.studySource())}.padding(vertical=8.dp)){
                            Row(verticalAlignment=Alignment.CenterVertically){CalmGlyph("file",Modifier.size(14.dp));Spacer(Modifier.width(4.dp));Text("最近查看",fontSize=12.sp,color=CalmMuted)}
                            Text(previous.name,fontSize=13.sp,maxLines=2,overflow=TextOverflow.Ellipsis)
                        }
                    }
                    HorizontalDivider(color=Color(0xffe6e8ec))
                }
                item {
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                        Text("我的课程",fontSize=17.sp,fontWeight=FontWeight.Bold,modifier=Modifier.weight(1f))
                        Row(Modifier.background(Color(0xfff1f2f4),RoundedCornerShape(10.dp)).padding(3.dp)){
                            listOf("书架","列表","紧凑").forEachIndexed{i,name->
                                Text(name,Modifier.background(if(i==layout)Color.White else Color.Transparent,RoundedCornerShape(7.dp)).clickable{layout=i;prefs.edit().putInt("layout",i).apply()}.padding(9.dp,7.dp),fontSize=13.sp,fontWeight=if(layout==i)FontWeight.SemiBold else FontWeight.Normal)
                            }
                        }
                    }
                    if(terms.size>1)Box{
                        Text((if(selectedTerm=="__ALL__")"全部学期" else selectedTerm)+" ▾",Modifier.clickable{termMenuOpen=true}.padding(vertical=6.dp),color=CalmMuted,fontSize=13.sp)
                        DropdownMenu(expanded=termMenuOpen,onDismissRequest={termMenuOpen=false}){
                            (terms+"__ALL__").forEach{t->DropdownMenuItem(text={Text(if(t=="__ALL__")"全部学期" else t)},onClick={selectedTerm=t;termMenuOpen=false})}
                        }
                    }
                }
                val cols=if(layout==1)1 else 2
                items(visibleCourses.chunked(cols)){pair->
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)){
                        pair.forEach{c->
                            val id=c.optString("course_id")
                            val n=notes.firstOrNull{it.optJSONObject("source")?.optionalText("course_id")==id}
                            val a=client.files.firstOrNull{it.courseId==id&&!it.isAttachment()}
                            val termOnly=selectedTerm=="__ALL__"&&terms.size>1
                            val caption=when {
                                termOnly -> c.optString("term")
                                n!=null -> "笔记 · "+n.optString("title")
                                a!=null -> "课件 · "+a.name
                                else -> c.optionalText("teacher")?.let{"教师 · $it"}.orEmpty()
                            }
                            val choose={course=id;courseTab="notes"}
                            Box(Modifier.weight(1f)){
                                ShelfCourse(c.optString("course"),visibleCourses.indexOf(c),layout,c.optionalText("category")?:caption,when{termOnly->"calendar";n!=null->"edit";a!=null->"file";else->"user"},choose,c.optionalText("cover")){
                                    when{termOnly->choose();n!=null->read(n.asReaderNote());a!=null->read(a.studySource());else->choose()}
                                }
                            }
                        }
                        if(pair.size<cols)Spacer(Modifier.weight(1f))
                    }
                }
                item {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement=Arrangement.spacedBy(8.dp)){
                        TextButton(onClick={manage(FileAssignment())}) { Text("管理课程资料") }
                        if(visibleCourses.isEmpty())TextButton(onClick=calendar){ Text("导入与管理课表") }
                    }
                }
            }

            // ============ 2. COURSE DETAIL (SEGMENTED TABS) ============
            else if (!searching && course.isNotBlank()) {
                item {
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                        TextButton(onClick = { recordings(course) },contentPadding=PaddingValues(horizontal=6.dp)) { Text("课堂录音与转写") }
                        TextButton(onClick = { showProducts=true },colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)) { Text("作业与成果") }
                        Spacer(Modifier.weight(1f))
                        Box {
                            var options by remember{mutableStateOf(false)}
                            CalmIcon("settings","课程设置"){options=true}
                            DropdownMenu(expanded=options,onDismissRequest={options=false}){
                                DropdownMenuItem(text={Text("分类与封面")},onClick={options=false;editStyle=true})
                                DropdownMenuItem(text={Text("管理课表")},onClick={options=false;calendar()})
                            }
                        }
                    }
                }
                when (courseTab) {
                    "notes" -> {
                        val courseNotes = notes.filter { it.optJSONObject("source")?.optString("course_id") in groupedIds }
                        if (courseNotes.isEmpty()) {
                            item { Text("这门课还没有笔记，点右上角「新建」记第一篇吧。", color = CalmMuted, fontSize = 14.sp, modifier = Modifier.padding(vertical = 24.dp)) }
                        } else {
                            items(courseNotes, key = { "cnote-" + it.optString("id") }) { n ->
                                NoteCardItem(n, showCourseBadge = false) {
                                    read(JSONObject(n.optJSONObject("source")?.toString() ?: "{}").put("note_id", n.optString("id")))
                                }
                            }
                        }
                    }
                    "files" -> {
                        val courseFiles = client.files
                            .filter { it.courseId in groupedIds && !it.isAttachment() }
                            .sortedWith { a, b -> naturalCompare(a.name, b.name) }
                        if (courseFiles.isEmpty()) {
                            item { Text("还没有课件或教材，点右上角 `···` 上传。", color = CalmMuted, fontSize = 14.sp, modifier = Modifier.padding(vertical = 24.dp)) }
                        } else {
                            items(courseFiles, key = { "cfile-" + it.id }) { a ->
                                CoursewareRowItem(a, showCourse = false) {
                                    read(JSONObject().put("asset_id", a.id).put("name", a.name).put("course_id", a.courseId).put("course", a.course).put("page", 1))
                                }
                            }
                        }
                    }
                    "attachments" -> {
                        val courseImgs = client.files
                            .filter { it.courseId in groupedIds && it.isAttachment() }
                            .sortedWith { a, b -> naturalCompare(a.name, b.name) }
                        if (courseImgs.isEmpty()) {
                            item { Text("暂无笔记粘贴图片或图片附件。", color = CalmMuted, fontSize = 14.sp, modifier = Modifier.padding(vertical = 24.dp)) }
                        } else {
                            item {
                                Text("笔记内联贴图与图片附件（点击直接大图预览，不干扰课件列表）", fontSize = 12.sp, color = CalmMuted)
                            }
                            items(courseImgs, key = { "cimg-" + it.id }) { a ->
                                CoursewareRowItem(a, showCourse = false) {
                                    read(JSONObject().put("asset_id", a.id).put("name", a.name).put("course_id", a.courseId).put("course", a.course).put("page", 1))
                                }
                            }
                        }
                    }
                }
            }

            // ============ 3. FULL LIBRARY & FULL-TEXT SEARCH ============
            else {
                val q = query.trim()
                if(libFilter=="chat" || libFilter=="all" && chatHits.isNotEmpty()){
                    if(libFilter=="all")item { Text("对话",fontSize=13.sp,color=CalmMuted) }
                    if(libFilter=="chat" && (q.isEmpty() || chatHint.isNotEmpty()))item { Text(if(q.isEmpty())"输入关键词查找对话" else chatHint,color=CalmMuted) }
                    items(chatHits,key={"chat-"+it.getString("id")}){hit->
                        Text(searchPreview(hit.optString("text"),q),Modifier.fillMaxWidth()
                            .clickable { onMessage(hit.getString("id")) }.padding(vertical=10.dp),
                            fontSize=15.sp,lineHeight=23.sp,maxLines=4,overflow=TextOverflow.Ellipsis)
                        HorizontalDivider(color=Color(0xFFE9EDF2))
                    }
                }
                if (libFilter=="courses" || libFilter=="all"&&q.isNotEmpty()) {
                    val matchedCourses = allCourses.filter { it.optString("course").contains(q, true) }
                    if (matchedCourses.isNotEmpty()) {
                        item { Text("课程", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = CalmMuted) }
                        items(matchedCourses, key = { "sc-" + it.optString("course_id") }) { c ->
                            CalmRow(c.optString("course"), c.optString("term")) {
                                course = c.optString("course_id"); courseTab = "notes"; onSearch(false)
                            }
                        }
                    }
                }

                val showNotes = libFilter in setOf("all", "notes", "unassigned")
                val showFiles = libFilter in setOf("all", "files", "unassigned")

                if (showNotes) {
                    val notesInBody=bodyMatches.mapNotNull { it.optJSONObject("source")?.optionalText("note_id") }.toSet()
                    val matchedNotes = notes.filter { n ->
                        val src = n.optJSONObject("source")
                        val matchesFilter = libFilter != "unassigned" || src?.optionalText("course_id") == null
                        val matchesQuery = q.isBlank() ||
                            n.optString("title").contains(q, true) ||
                            n.optString("excerpt").contains(q, true) ||
                            src?.optString("course")?.contains(q, true) == true
                        matchesFilter && matchesQuery && n.optString("id") !in notesInBody
                    }
                    if (matchedNotes.isNotEmpty()) {
                        item { Text("笔记 (${matchedNotes.size})", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = CalmMuted) }
                        items(matchedNotes, key = { "lnote-" + it.optString("id") }) { n ->
                            NoteCardItem(n, showCourseBadge = true) {
                                read(JSONObject(n.optJSONObject("source")?.toString() ?: "{}").put("note_id", n.optString("id")))
                            }
                        }
                    }
                }

                if (showFiles) {
                    val matchedFiles = client.files.filter { a ->
                        !a.isAttachment() &&
                            (libFilter != "unassigned" || a.courseId == null) &&
                            (q.isBlank() || a.name.contains(q, true) || a.course?.contains(q, true) == true)
                    }.sortedWith { a, b -> naturalCompare(a.name, b.name) }
                    if (matchedFiles.isNotEmpty()) {
                        item { Text("课件与教材 (${matchedFiles.size})", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = CalmMuted) }
                        items(matchedFiles, key = { "lfile-" + it.id }) { a ->
                            CoursewareRowItem(a, showCourse = true) {
                                read(JSONObject().put("asset_id", a.id).put("name", a.name).put("course_id", a.courseId).put("course", a.course).put("page", 1))
                            }
                        }
                    }
                }

                // Full-text body search hits from backend /api/workspace/library-search
                if (q.length >= 2 && (showFiles||showNotes||libFilter=="audio"||libFilter=="books")) {
                    val matches=bodyMatches.filter { hit->
                        val src=hit.optJSONObject("source")
                        val note=src?.optionalText("note_id")!=null
                        (when {
                            note -> showNotes
                            src?.optionalText("book_id")!=null -> libFilter=="all" || libFilter=="books"
                            src?.optionalText("recording_id")!=null -> libFilter=="all" || libFilter=="audio"
                            else -> showFiles
                        }) && (libFilter!="unassigned" || src?.optionalText("course_id")==null)
                    }
                    item {
                        Text(
                            if (bodySearching) "正在全文检索课件与笔记正文…" else if (matches.isNotEmpty()) "正文匹配 (${matches.size})" else "",
                            fontSize = 12.sp, fontWeight = FontWeight.Medium, color = CalmMuted,
                        )
                    }
                    if (searchHint.isNotEmpty()) item {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(searchHint, Modifier.weight(1f), fontSize = 13.sp, color = CalmMuted)
                            TextButton(onClick = { searchAttempt++ }) { Text("刷新结果") }
                        }
                    }
                    items(matches, key = { item ->
                        val s = item.optJSONObject("source")
                        "body-${s?.optString("book_id")}-${s?.optString("recording_id")}-${s?.optInt("segment")}-${s?.optString("asset_id")}-${s?.optString("note_id")}-${s?.optInt("page")}"
                    }) { item ->
                        val src = item.optJSONObject("source") ?: JSONObject()
                        val p = src.optInt("page", 0)
                        Surface(
                            onClick = { read(JSONObject(src.toString())) },
                            color = Color.White,
                            border = BorderStroke(1.dp, Color(0xFFE6ECF5)),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                val rawTitle=item.optString("title")
                                val audioTime=if(src.has("start_ms")) recordingClock(src.optLong("start_ms")) else null
                                val title=if(audioTime!=null)rawTitle.replace(Regex(" · \\d+(?::\\d{2}){1,2}$"),"") else rawTitle
                                Text(searchPreview(title,q),fontSize=14.sp,fontWeight=FontWeight.SemiBold,
                                    maxLines=2,overflow=TextOverflow.Ellipsis)
                                val location=listOfNotNull(
                                    if(p>0) "第 $p 页" else null,
                                    audioTime?.let{"录音 $it"}
                                ).joinToString(" · ")
                                if(location.isNotEmpty())Text(location,fontSize=13.sp,color=CalmMuted)
                                Text(
                                    searchPreview(item.optString("snippet"), q),
                                    fontSize = 12.5.sp, color = CalmMuted, lineHeight = 19.sp, maxLines = 3, overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun JSONObject.asReaderNote() = JSONObject(optJSONObject("source")?.toString()?:"{}").put("note_id",getString("id"))

// Only the short card preview is plain text. The reader keeps the original formula source.
private val noteMath = Regex("""(?s)\$\$.*?(?:\$\$|$)|\\\[.*?(?:\\\]|$)|\\\(.*?(?:\\\)|$)|\$[^\n$]+\$|\\(?:boxed|frac|partial|begin|sqrt)\b[^\n]*""")
internal fun noteSummary(raw:String):String = raw.replace(noteMath,"〔公式〕")
    .replace(Regex("""!\[[^\]]*]\([^)]*\)"""),"〔图片〕")
    .replace(Regex("""(?m)^\s*#{1,6}\s*"""),"")
    .replace("**","").replace(Regex("""\s+""")," ").trim()

internal fun searchPreview(raw:String,query:String) = buildAnnotatedString {
    val clean=raw.replace("**","").replace("`","").replace(Regex("\\s+")," ").trim()
    val word=query.trim()
    val hit=if(word.isBlank()) -1 else clean.indexOf(word,ignoreCase=true)
    val left=(hit-14).coerceAtLeast(0)
    val right=(left+150).coerceAtMost(clean.length)
    val text=(if(left!=0)"…" else "")+clean.substring(left,right)+(if(right<clean.length)"…" else "")
    append(text)
    if(hit>=0) {
        val emphasis=SpanStyle(background=Color(0xFFFFE8A3),color=Color(0xFF302A16),fontWeight=FontWeight.Medium)
        var i=text.indexOf(word,ignoreCase=true)
        while(i>=0) {
            addStyle(emphasis,i,i+word.length)
            i=text.indexOf(word,startIndex=i+word.length,ignoreCase=true)
        }
    }
}

@Composable
private fun NoteCardItem(n: JSONObject, showCourseBadge: Boolean, onClick: () -> Unit) {
    val src = n.optJSONObject("source")
    val courseLabel = src?.optionalText("course")
    val excerpt = remember(n) { noteSummary(n.optString("excerpt")) }
    val updated = relativeNoteTime(n.optDouble("updated_at", 0.0))
    Surface(
        onClick = onClick,
        color = Color.White,
        border = BorderStroke(1.dp, Color(0xFFE9ECF2)),
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(horizontal = 15.dp, vertical = 13.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            if (showCourseBadge) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    val (fg, bg) = if (courseLabel != null) courseTint(courseLabel) else (Color(0xFFB45309) to Color(0xFFFEF3C7))
                    Surface(color = bg, shape = RoundedCornerShape(6.dp)) {
                        Text(courseLabel ?: "未归属课程", fontSize = 11.sp, color = fg, fontWeight = FontWeight.Medium, modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp))
                    }
                    if (updated.isNotBlank()) Text(updated, fontSize = 11.sp, color = CalmMuted)
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Top) {
                Text(
                    n.optString("title"),
                    Modifier.weight(1f),
                    fontSize = 15.5.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp,
                    maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
                if (!showCourseBadge && updated.isNotBlank()) {
                    Spacer(Modifier.width(8.dp))
                    Text(updated, fontSize = 11.sp, color = CalmMuted, modifier = Modifier.padding(top = 2.dp))
                }
            }
            if (excerpt.isNotBlank()) {
                Text(
                    excerpt,
                    fontSize = 13.sp, color = Color(0xFF64748B), lineHeight = 19.sp,
                    maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@Composable
private fun CoursewareRowItem(a: Asset, showCourse: Boolean, onClick: () -> Unit) {
    val ext = a.name.substringAfterLast('.', "").uppercase().take(4).ifBlank { "文件" }
    val (badgeFg, badgeBg) = when (ext) {
        "PDF" -> Color(0xFFDC2626) to Color(0xFFFEF2F2)
        "PPT", "PPTX" -> Color(0xFFD97706) to Color(0xFFFFFBEB)
        "MD", "TXT" -> Color(0xFF0D9488) to Color(0xFFF0FDFA)
        else -> Color(0xFF64748B) to Color(0xFFF1F5F9)
    }
    Surface(
        onClick = onClick,
        color = Color.White,
        border = BorderStroke(1.dp, Color(0xFFE9ECF2)),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(
            Modifier.padding(horizontal = 13.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Surface(color = badgeBg, shape = RoundedCornerShape(10.dp), modifier = Modifier.size(40.dp)) {
                Box(contentAlignment = Alignment.Center) {
                    Text(ext, fontSize = 10.sp, fontWeight = FontWeight.Bold, color = badgeFg)
                }
            }
            Column(Modifier.weight(1f)) {
                Text(a.name, fontSize = 14.5.sp, fontWeight = FontWeight.Medium, lineHeight = 20.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                val meta = listOfNotNull(
                    if (showCourse) a.course else null,
                    formatSize(a.size),
                ).joinToString(" · ")
                Text(meta, fontSize = 12.sp, color = CalmMuted, modifier = Modifier.padding(top = 3.dp))
            }
            Text("›", fontSize = 18.sp, color = CalmMuted)
        }
    }
}
