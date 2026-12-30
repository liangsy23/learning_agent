package dev.learning.agent

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

@Composable
internal fun NoteReceipts(note:JSONObject, busy:Boolean, savePosition:()->Unit, book:((JSONObject)->Unit)?,
                          open:(JSONObject)->Unit,undo:(String)->Unit){
    val entries=note.optJSONArray("additions")?.objects()?.takeIf{it.isNotEmpty()} ?: return
    var selected by remember(note.getString("id"),note.optInt("revision")){mutableIntStateOf(0)}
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
        if(links.isNotEmpty() && from.optString("kind")!="semester")Box{
            TextButton(onClick={showLinks=true}){Text("查看依据 · "+links.size)}
            DropdownMenu(expanded=showLinks,onDismissRequest={showLinks=false}){
                links.forEach{l->DropdownMenuItem(text={Text(l.getString("label"))},
                    onClick={showLinks=false;savePosition();open(l.getJSONObject("source"))})}
            }
        }
        if(item.optBoolean("intact"))TextButton(enabled=!busy,onClick={undo(item.getString("id"))}){Text("撤销这次添加",color=CalmMuted)}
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
