package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import org.json.JSONObject

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SemesterReceipt(client:Client, message:ChatMessage, plan:JSONObject, open:(JSONObject)->Unit){
    var more by rememberSaveable(message.id){mutableStateOf(false)}
    val state=plan.optString("state")
    if(state=="clarify"){
        if(client.messages.lastOrNull()?.id!=message.id)return
        val arr=plan.optJSONArray("labels")?:return
        FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            repeat(if(more)arr.length() else minOf(4,arr.length())){i->
                val text=arr.getString(i)
                OutlinedButton(onClick={client.extendDraft(text)},enabled=!client.chatBusy&&!client.chatWaiting){ Text(text) }
            }
            if(arr.length()>4)TextButton(onClick={more=!more}){Text(if(more)"收起" else "其他课程")}
        }
        return
    }
    if(state=="empty"||state=="undone")return
    val note=plan.optionalText("note_id")
    FilledTonalButton(onClick={
        if(note!=null)open(JSONObject().put("note_id",note).put("course_id",plan.optString("course_id")))
        else open(JSONObject().put("message_id",message.id).put("conversation_id",client.conversationId))
    }){
        Text(if(note!=null)plan.optString("title","打开课程笔记") else "查看完整提纲")
    }
    val missing=plan.optJSONArray("gaps")
    val n=missing?.length()?:0
    TextButton(onClick={more=!more}){
        Text(if(more)"收起整理范围" else "查看整理范围"+(if(n>0)" · $n 项需核对" else ""))
    }
    if(more){
        fun lines(key:String)=plan.optJSONArray(key)?.let{arr->List(arr.length()){arr.getString(it)}}.orEmpty()
        lines("coverage").forEach { Text(it, fontSize=14.sp,color=CalmMuted) }
        if(n>0)Text("未覆盖或需核对",modifier=Modifier.padding(top=8.dp), fontWeight=FontWeight.Medium)
        lines("gaps").forEach { Text(it,fontSize=14.sp,color=CalmMuted) }
    }
}

/** Read an original exchange in place, leaving the active chat and the note underneath it intact. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun MessageEvidence(client:Client,source:JSONObject,origin:String,open:(JSONObject)->Unit,close:()->Unit){
    val cid=source.optString("conversation_id")
    val mid=source.optString("message_id")
    var entries by remember(mid){mutableStateOf<List<JSONObject>?>(null)}
    LaunchedEffect(mid,cid){
        entries=try{
            val result=client.apiCall("agent/conversations/$cid/messages/$mid/context") as JSONObject
            val list=result.getJSONArray("messages").objects()
            val i=list.indexOfFirst{it.optString("id")==mid}
            if(i<0)emptyList() else list.drop(i).take(4)
        }catch(e:CancellationException){throw e}
        catch(_:Exception){emptyList()}
    }
    ModalBottomSheet(onDismissRequest=close,sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),
        containerColor=MaterialTheme.colorScheme.surface){
        Column(Modifier.fillMaxWidth().fillMaxHeight(.86f).navigationBarsPadding()){
            val entry=entries?.firstOrNull()
            val plan=entry?.optJSONObject("data")?.optJSONObject("semester")
            CalmHeader(if(plan!=null)"复习提纲" else "当时的提问",close)
            when{
                entries==null->Text("正在查找原对话…", Modifier.padding(20.dp))
                entry==null->Text("这段对话已移除，或当前无法读取。", Modifier.padding(20.dp))
                plan?.optString("state")=="ready"->NoteDocumentView(
                    title=plan.optString("title"),course=plan.optString("course"),content=entry.optString("text"),
                    fontSize=17,initialScrollY=0,jumpToHeading=null,client=client,onScroll={},onOutline={},
                    onEvidence={key->plan.optJSONArray("links")?.objects()?.firstOrNull{it.optString("id")==key}
                        ?.optJSONObject("source")?.let(open)},modifier=Modifier.weight(1f))
                else->Column(Modifier.weight(1f,false).verticalScroll(rememberScrollState()).padding(horizontal=20.dp)){
                    entries.orEmpty().forEach { row->
                        Text(if(row.optString("role")=="user")"我" else "阿蓝",color=CalmMuted,
                            fontSize=13.sp, modifier=Modifier.padding(top=16.dp,bottom=6.dp))
                        LearningText(row.optString("text").ifBlank{"这条记录没有文字。"})
                    }
                }
            }
            TextButton(onClick=close,modifier=Modifier.padding(horizontal=12.dp)){Text("返回$origin")}
        }
    }
}
