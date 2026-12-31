package dev.learning.agent

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private fun readable(page: JSONObject) = !page.optBoolean("unavailable") &&
    !page.optString("name").endsWith(".docx", ignoreCase = true) && page.optString("asset_id").isNotBlank()

private fun pageLabel(page: JSONObject): String {
    val ext = page.optString("name").substringAfterLast('.').lowercase()
    return if (ext in setOf("md", "txt", "docx")) "原文" else "第 " + page.optInt("page") + " 页"
}

@Composable
internal fun ReadingNow(pages: List<JSONObject>, open: (JSONObject) -> Unit) {
    for (page in pages.filter(::readable)) {
        Surface(onClick = { open(page) }, shape = RoundedCornerShape(12.dp), color = Color(0xFFF1F6FD),
            modifier = Modifier.fillMaxWidth().testTag("reading-" + page.optString("role"))) {
            Row(Modifier.heightIn(min = 48.dp).padding(horizontal = 12.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(if (page.optString("role") == "scope") "范围" else "讲义", color = CalmMuted, fontSize = 13.sp)
                Text(page.optString("name"), Modifier.weight(1f), maxLines = 1,
                    overflow = TextOverflow.Ellipsis, fontSize = 14.sp, color = Color(0xFF243F61))
                Text(pageLabel(page) + " ↗", fontSize = 14.sp, color = CalmBlue)
            }
        }
    }
}

private val learnFromPage = listOf(
    Triple("layers", "讲讲这页", "按这页的内容，由浅入深讲给我听"),
    Triple("quiz", "考我一道", "只按这一页出道题，先让我试试"),
    Triple("worked", "举个例子", "用一道分步例题讲清这一页"),
    Triple("graph", "画知识图谱", "把这页的知识点和它们之间的关系画成知识图谱")
)

@Composable
internal fun StudyPages(client: Client, message: ChatMessage, pages: List<JSONObject>, hideClues: Boolean,
                        open: (JSONObject) -> Unit, ask: StudyQuestion) {
    val choices = pages.filter { !it.optBoolean("unavailable") && it.optString("asset_id").isNotBlank() }
    if (choices.isEmpty()) {
        Text("这段原文目前无法查看，请稍后重新查找。", color = CalmMuted)
        return
    }
    var expanded by remember(message.id, hideClues) { mutableStateOf(!hideClues) }
    var selected by rememberSaveable(message.id) { mutableStateOf(-1) }
    val page = choices.find { it.optInt("index") == selected } ?: choices.first()
    val scope = page.optString("role") == "scope"
    var showStudy by rememberSaveable(message.id) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().testTag("found-pages"), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (hideClues) TextButton(onClick = { expanded = !expanded }) {
            Text(if (expanded) "收起原文" else "回看查到的原文 · 含解题线索", color = CalmBlue)
        }
        if (!expanded) return@Column
        if(choices.any{it.optBoolean("preview")} && message.text.isNotBlank()){
            SelectionContainer { LearningText(message.text) }
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(page.optString("course") + if (scope) " · 范围原文" else "",
                Modifier.weight(1f), color = CalmMuted, fontWeight = FontWeight.Medium, fontSize = 14.sp)
            if (choices.size > 1) {
                var picking by remember(message.id) { mutableStateOf(false) }
                Box {
                    TextButton(onClick = { picking = true }) { Text("切换原文 ▾", color = CalmBlue) }
                    DropdownMenu(expanded = picking, onDismissRequest = { picking = false }) {
                        choices.forEach { item ->
                            DropdownMenuItem(text = {
                                Text(item.optString("name") + " · " + pageLabel(item),
                                    maxLines = 2, overflow = TextOverflow.Ellipsis, color = if (item === page) CalmBlue else Color.Unspecified)
                            }, onClick = { selected = item.getInt("index"); picking = false })
                        }
                    }
                }
            }
        }
        Surface(Modifier.fillMaxWidth(), color = Color(0xFFF5F8FC), shape = RoundedCornerShape(16.dp)) {
            Column(Modifier.padding(horizontal = 14.dp, vertical = 11.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(page.getString("name"), Modifier.weight(1f), color = Color(0xFF1C3351),
                        fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold)
                    if (readable(page)) TextButton(onClick = { open(page) }, Modifier.testTag("open-found-page")) {
                        Text("打开" + pageLabel(page) + " ↗", color = CalmBlue)
                    }
                }
                key(message.id, page.getInt("index")) {
                    val run = message.runId
                    if ((page.optBoolean("preview") || page.optBoolean("ocr")) && run != null && page.optString("name").endsWith(".pdf", true)) {
                        ScanPreview(client, run, page, open)
                    } else PageExcerpt(page)
                }
            }
        }
        TextButton(onClick={showStudy=!showStudy},contentPadding=PaddingValues(horizontal=6.dp)) {
            Text(if(showStudy)"收起学习方式" else "围绕这一页学习  ﹀", color=CalmMuted,fontSize=14.sp)
        }
        if (!showStudy) return@Column
        val actions = if (scope) listOf(Triple("review", "按这个范围复习", "请按这份范围和对应的讲义带我复习")) else learnFromPage
        actions.chunked(2).forEach { line ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                for ((op, label, prompt) in line) {
                    val primary = op == actions.first().first
                    Button(onClick = {
                        ask(prompt, JSONObject().put("page_run", message.runId).put("page_index", page.getInt("index"))
                            .put("page_action", op))
                    }, enabled = client.canAskStudy && !message.runId.isNullOrBlank(),
                        modifier = Modifier.weight(1f).heightIn(min = 48.dp).testTag("page-action-" + op),
                        colors = ButtonDefaults.buttonColors(containerColor = if (primary) CalmBlue else Color(0xFFEDF4FD),
                            contentColor = if (primary) Color.White else Color(0xFF2056A7)),
                        shape = RoundedCornerShape(14.dp), contentPadding = PaddingValues(horizontal = 6.dp, vertical = 8.dp)) {
                        Text(label, fontSize = 15.sp)
                    }
                }
            }
        }
    }
}

@Composable
private fun ScanPreview(client: Client, run: String, page: JSONObject, open: (JSONObject) -> Unit) {
    val index = page.getInt("index")
    var failed by remember(run, index) { mutableStateOf(false) }
    var expanded by rememberSaveable(run, index) { mutableStateOf(false) }
    var bitmap by remember(client, run, index) { mutableStateOf<androidx.compose.ui.graphics.ImageBitmap?>(null) }
    LaunchedEffect(client, run, index) {
        try {
            bitmap = client.scanPreview(run, index).asImageBitmap()
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
            expanded = true
        }
    }
    if (!failed) {
        Surface(onClick = { open(page) }, modifier = Modifier.fillMaxWidth().testTag("scan-preview"),
            color = Color.White, shape = RoundedCornerShape(10.dp)) {
            val picture = bitmap
            if (picture != null) {
                val mark=PdfRegion.from(page)
                Image(picture, contentDescription = "放大查看" + pageLabel(page) + "原图",
                    modifier = Modifier.fillMaxWidth().heightIn(max = 300.dp)
                        .aspectRatio(picture.width.toFloat() / picture.height)
                        .drawWithContent {
                            drawContent()
                            if (mark!=null) {
                                val s=minOf(size.width/picture.width,size.height/picture.height)
                                val w=picture.width*s
                                val h=picture.height*s
                                val start=Offset((size.width-w)/2+mark.x*w,(size.height-h)/2+mark.y*h)
                                val extent=Size(mark.w*w,mark.h*h)
                                drawRect(CalmBlue.copy(alpha=.16f),start,extent)
                                drawRect(CalmBlue,start,extent,style=Stroke(1.dp.toPx()))
                            }
                        })
            } else Box(Modifier.height(125.dp), contentAlignment = Alignment.Center) {
                Text("读取原页中…", color = CalmMuted)
            }
        }
    }
    if(!page.optBoolean("ocr")){
        PageExcerpt(page)
        return
    }
    TextButton(onClick = { expanded = !expanded }, contentPadding = PaddingValues(0.dp)) {
        Text((if (failed) "原图暂时打不开 · " else "") +
            (if (expanded) "收起识别文字" else "查看扫描识别文字 · 公式和数字请核对原页"),
            fontSize = 13.sp, color = CalmMuted)
    }
    if (expanded) PageExcerpt(page)
}

@Composable
private fun PageExcerpt(page: JSONObject) {
    val quote = page.optString("quote")
    var full by rememberSaveable(page.getInt("index")) { mutableStateOf(false) }
    val long = quote.codePointCount(0, quote.length) > 170
    val excerpt = if (!long || full) quote else quote.substring(0, quote.offsetByCodePoints(0, 160)) + "…"
    val marks = page.optJSONArray("marks")
    val highlighted = buildAnnotatedString {
        append(excerpt)
        for (i in 0 until (marks?.length() ?: 0)) {
            val word = marks?.optString(i).orEmpty()
            if (word.isEmpty()) continue
            var at = excerpt.indexOf(word, ignoreCase = true)
            while (at >= 0) {
                addStyle(SpanStyle(background = Color(0xFFFFEAB7), fontWeight = FontWeight.Medium),
                    at, at + word.length)
                at = excerpt.indexOf(word, at + word.length, ignoreCase = true)
            }
        }
    }
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).padding(vertical = 4.dp)) {
        Box(Modifier.fillMaxHeight().width(3.dp).background(Color(0xFFB7D1F3)))
        SelectionContainer(Modifier.padding(start = 12.dp)) {
            Text(highlighted,
                fontSize = 16.sp, lineHeight = 26.sp, color = Color(0xFF304765))
        }
    }
    if (long) TextButton(onClick = { full = !full }) {
        Text(if (full) "收起" else "展开摘录", color = CalmBlue)
    }
}


/** Use the same route back to the question for both originals. Never make a viewed
 * comparison the selection for a new question. */
@Composable
internal fun ComparisonSources(client:Client, message:ChatMessage, pair:JSONObject, open:(JSONObject)->Unit){
    val note=JSONObject().put("note_id",pair.getString("note_id")).put("name",pair.optString("title"))
        .put("note_revision",pair.optInt("revision")).put("preview",true)
    val material=JSONObject()
    listOf("asset_id","course_id","course","page","name","selection","rotation").forEach {
        if(!pair.isNull(it))material.put(it,pair.get(it))
    }
    material.put("preview",true)
    Row(Modifier.fillMaxWidth().padding(top=10.dp).testTag("comparison-sources"),horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Original(client,message.runId,note,pair.optString("old_course").ifBlank{"个人笔记"},
            pair.optString("old_label"),pair.optionalText("image_id"),open)
        if (material.has("asset_id")) Original(client,message.runId,material,pair.optString("course").ifBlank{"当前课件"},
            pair.optString("new_label"),null,open)
    }
}

@Composable
private fun RowScope.Original(client:Client,run:String?,target:JSONObject,label:String,
                             caption:String,image:String?,open:(JSONObject)->Unit){
    val page=target.has("asset_id")
    var preview by remember(client, run, page, image) { mutableStateOf<androidx.compose.ui.graphics.ImageBitmap?>(null) }
    LaunchedEffect(client, run, page, image) {
        preview = try {
            when {
                image!=null -> client.noteImage(image).asImageBitmap()
                page && run!=null && target.optString("name").endsWith(".pdf",true) -> client.scanPreview(run,0).asImageBitmap()
                else -> null
            }
        }catch (e:kotlinx.coroutines.CancellationException){throw e}
        catch (_:Exception){ null }
    }
    Surface(onClick={open(target)},modifier=Modifier.weight(1f),color=Color.White,shape=RoundedCornerShape(12.dp),
        border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xffdee5f0))){
        Column(Modifier.padding(9.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
            Row(verticalAlignment=Alignment.CenterVertically){
                Text(label,Modifier.weight(1f),fontSize=14.sp,maxLines=2,fontWeight=FontWeight.SemiBold,
                    overflow=TextOverflow.Ellipsis)
                Text("›",color=CalmMuted)
            }
            preview?.let {
                Image(it,"打开"+label+"原图",modifier=Modifier.fillMaxWidth().aspectRatio(1.5f))
            }?:Box(Modifier.fillMaxWidth().aspectRatio(1.5f),contentAlignment=Alignment.Center){
                Text(target.optString("name"),color=CalmMuted,fontSize=13.sp,maxLines=3,overflow=TextOverflow.Ellipsis)
            }
            Text(caption,color=CalmMuted,fontSize=13.sp,lineHeight=19.sp)
        }
    }
}
