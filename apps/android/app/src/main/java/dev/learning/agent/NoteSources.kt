package dev.learning.agent

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private data class NoteLink(val type:String, val group:String, val heading:String,
                            val label:String, val preview:String, val target:JSONObject)

// Group by the actual document identity. Two books may have the same file name.
private fun noteLinks(links:List<JSONObject>, content:String):Map<String,List<NoteLink>> {
    val excerpts=mutableMapOf<String,String>()
    val citation=Regex("""\[[^\]\n]*]\(#alan-([a-zA-Z0-9_-]+)\)""")
    for (line in content.lineSequence()) {
        val match=citation.find(line) ?: continue
        val text=line.take(match.range.first).trim().removePrefix("- ").trim()
        if(text.startsWith("“"))excerpts[match.groupValues[1]]=text
    }
    return links.mapNotNull { link ->
        val src=link.optJSONObject("source") ?: return@mapNotNull null
        val asset=src.optionalText("asset_id")
        val label=link.optString("label")
        val type=when {
            src.optionalText("message_id")!=null -> "我的提问"
            src.optionalText("recording_id")!=null -> "课堂原声"
            src.optionalText("note_id")!=null -> "个人笔记"
            src.optionalText("book_id")!=null -> "作业本"
            asset!=null -> "课程资料"
            else -> "其他依据"
        }
        val document=type=="课程资料"
        val heading=if(document)src.optionalText("name")?:label.substringBefore(" · 第 ") else type
        val location=if(document && src.optInt("page")>0)"第 "+src.optInt("page")+" 页" else label
        NoteLink(type, if(document)"asset-"+asset else type, heading, location,
            excerpts[link.optString("id")].orEmpty(),src)
    }.groupBy { it.group }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun NoteEvidence(links:List<JSONObject>, content:String, close:()->Unit, open:(JSONObject)->Unit) {
    val groups=remember(links,content){ noteLinks(links,content) }
    var active by rememberSaveable { mutableStateOf(groups.keys.singleOrNull()) }
    ModalBottomSheet(onDismissRequest=close, containerColor=Color.White,
        sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true)) {
        Column(Modifier.fillMaxWidth().fillMaxHeight(.76f).navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(horizontal=20.dp), verticalAlignment=Alignment.CenterVertically) {
                Text("笔记依据 · "+links.size, Modifier.weight(1f), fontSize=19.sp,fontWeight=FontWeight.SemiBold)
                TextButton(onClick=close){ Text("收起依据") }
            }
            HorizontalDivider()
            LazyColumn(contentPadding=PaddingValues(horizontal=20.dp,vertical=8.dp)) {
                groups.forEach { (id,rows) ->
                    val first=rows.first()
                    val expanded=active==id
                    item(key="group-$id") {
                        Row(Modifier.fillMaxWidth().clickable{active=if(expanded)null else id}
                            .semantics{stateDescription=if(expanded)"已展开" else "已收起"}
                            .heightIn(min=56.dp).padding(vertical=10.dp),
                            verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
                            Column(Modifier.weight(1f)) {
                                if(first.type!=first.heading) Text(first.type,color=CalmMuted,fontSize=12.sp)
                                Text(first.heading,fontSize=16.sp,fontWeight=FontWeight.Medium)
                            }
                            Text(rows.size.toString()+" 条",fontSize=13.sp,color=CalmMuted)
                            CalmGlyph(if(expanded)"up" else "chevron-down",Modifier.size(18.dp))
                        }
                    }
                    if(expanded)itemsIndexed(rows,key={index,_->"row-$id-$index"}) { index,row ->
                        val duplicate=rows.count{it.label==row.label}>1
                        Surface(onClick={open(row.target)},shape=RoundedCornerShape(12.dp),color=Color(0xFFF5F7FA),
                            modifier=Modifier.fillMaxWidth().padding(bottom=6.dp)) {
                            Row(Modifier.padding(horizontal=14.dp,vertical=10.dp).heightIn(min=30.dp),
                                verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
                                Column(Modifier.weight(1f)) {
                                    Text((if(duplicate)"第 "+(index+1)+" 条 · " else "")+row.label,fontSize=14.sp,color=CalmBlue)
                                    if(row.preview.isNotEmpty())Text(row.preview,fontSize=14.sp,lineHeight=21.sp,
                                        maxLines=3,overflow=TextOverflow.Ellipsis)
                                }
                                CalmGlyph("forward", Modifier.size(16.dp))
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun NoteReceipts(note:JSONObject, busy:Boolean, savePosition:()->Unit, book:((JSONObject)->Unit)?,
                          open:(JSONObject)->Unit,undo:(String)->Unit){
    val entries=note.optJSONArray("additions")?.objects()?.takeIf{it.isNotEmpty()} ?: return
    var selected by rememberSaveable(note.getString("id"),note.optInt("revision")){mutableIntStateOf(0)}
    val item=entries.getOrElse(selected){entries.first()}
    var showList by remember(item){mutableStateOf(false)}
    var showLinks by rememberSaveable(note.getString("id"),item.getString("id")){mutableStateOf(false)}
    val from=item.getJSONObject("source")
    val links=from.optJSONArray("links")?.objects().orEmpty()
    if(showLinks && links.isNotEmpty()) NoteEvidence(links, note.optString("content"), {showLinks=false}) { target ->
        showLinks=false
        savePosition()
        open(target)
    }
    Row(Modifier.fillMaxWidth().padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically){
        if(links.isNotEmpty()) TextButton(onClick={showLinks=true}){Text("查看依据 · "+links.size)}
        if(book!=null && from.has("book_id"))TextButton(modifier=Modifier.weight(1f),onClick={
            savePosition()
            book(JSONObject().put("id",from.getString("book_id")).put("pageId",from.getString("page_id")))
        }){Text("原作业 · "+from.optString("name")+" · 第 "+from.optInt("number")+" 页",
            maxLines=1, overflow=TextOverflow.Ellipsis)}
        else if(links.isNotEmpty())Spacer(Modifier.weight(1f))
        if(entries.size>1 || links.isNotEmpty())Box{
            TextButton(onClick={showList=true}){ Text("添加记录") }
            DropdownMenu(expanded=showList,onDismissRequest={showList=false}){
                entries.forEachIndexed{i,entry->
                    val ref=entry.getJSONObject("source")
                    DropdownMenuItem(text={ Text((if(i==0)"最近 · " else "")+ref.optString("name",entry.optString("title"))+
                        if(ref.has("number"))" 第 "+ref.optInt("number")+" 页" else "") },
                        trailingIcon={if(item==entry)CalmGlyph("check",Modifier.size(16.dp))},
                        onClick={selected=i;showList=false})
                }
                HorizontalDivider()
                val intact=item.optBoolean("intact")
                DropdownMenuItem(enabled=!busy && intact,text={Text(if(intact)"撤销这次添加" else "内容已变动，请在原文核对")},
                    onClick={showList=false;undo(item.getString("id"))})
            }
        }
        else if(item.optBoolean("intact"))TextButton(enabled=!busy,onClick={undo(item.getString("id"))}){Text("撤销这次添加",color=CalmMuted)}
        else Text("内容已变动，请在原文核对",color=CalmMuted,fontSize=13.sp)
    }
}

private fun evidenceAt(note:JSONObject, key:String):JSONObject? {
    val entries=note.optJSONArray("additions")?:return null
    for(i in 0 until entries.length()){
        val links=entries.optJSONObject(i)?.optJSONObject("source")?.optJSONArray("links")?:continue
        for(j in 0 until links.length()){
            val link=links.optJSONObject(j)?:continue
            if(link.optString("id")==key)return link.optJSONObject("source")
        }
    }
    return null
}

@Composable
internal fun ColumnScope.SavedNotePage(
    client:Client,note:JSONObject,initial:JSONObject,font:Int,y:Int,jump:Pair<Int,Int>?,
    onOutline:(List<NoteHeading>)->Unit, onScroll:(Int)->Unit, open:(JSONObject?)->Unit
) {
    NoteDocumentView(title=note.getString("title"),
        course=note.optJSONObject("source")?.optionalText("course")?:initial.optString("course"),
        content=note.getString("content"),fontSize=font,initialScrollY=y,jumpToHeading=jump,
        client=client,onOutline=onOutline,onScroll=onScroll,onEvidence={key->open(evidenceAt(note,key))},
        modifier=Modifier.weight(1f).fillMaxWidth())
}
