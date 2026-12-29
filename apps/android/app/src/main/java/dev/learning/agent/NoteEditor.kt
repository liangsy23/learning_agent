package dev.learning.agent

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

internal data class NoteProposal(val original:String, val start:Int, val end:Int, val replacement:String) {
    val result get()=original.replaceRange(start,end,replacement)
    fun canApply(text:String) = original==text && result.length<=64000
    fun canUndo(text:String) = result==text
}

@Composable internal fun NoteEditor(client: Client, text: String, change:(String)->Unit, explain:(String)->Unit) {
    var selection by remember { mutableStateOf(TextRange.Zero) }
    var proposal by remember { mutableStateOf<NoteProposal?>(null) }
    var applied by remember { mutableStateOf<NoteProposal?>(null) }
    var loading by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var menu by remember { mutableStateOf(false) }
    val scope=rememberCoroutineScope()
    val start=selection.min.coerceAtMost(text.length)
    val end=selection.max.coerceAtMost(text.length)
    val selected=text.substring(start,end)
    Row(Modifier.horizontalScroll(rememberScrollState())) {
        TextButton(enabled=text.isNotBlank(),onClick={explain(selected.ifBlank{text})}){Text("让阿蓝听我讲")}
        Box {
            TextButton(enabled=!loading,onClick={
                if(selected.isBlank() || selected.length>4000)status="请在正文选择 1 至 4000 字。"
                else menu=true
            }){Text(if(loading)"正在读取建议…" else "修改选段")}
            DropdownMenu(expanded=menu,onDismissRequest={menu=false}) {
                listOf("润色","精简","扩写","通俗解释","纠错").forEach { mode ->
                    DropdownMenuItem(text={Text(mode)},onClick={
                        menu=false
                        status=""
                        loading=true
                        scope.launch {
                            try {
                                val response=client.workspace("selection-edit","POST",
                                    JSONObject().put("text",selected).put("mode",mode)) as JSONObject
                                proposal=NoteProposal(text,start,end,response.getString("replacement"))
                            } catch(e:CancellationException){throw e}
                            catch(_:Exception){status="修改建议未能生成，正文已保留。"}
                            finally{loading=false}
                        }
                    })
                }
            }
        }
        applied?.let{old->
            TextButton(enabled=old.canUndo(text),onClick={change(old.original);applied=null;selection=TextRange(old.start,old.end)}){
                Text("撤销修改")
            }
        }
    }
    if(status.isNotEmpty())Text(status)
    OutlinedTextField(TextFieldValue(text,selection), {
        if(it.text.length<=64000){ selection=it.selection;change(it.text) }
    },label={Text("正文（支持 Markdown 与 LaTeX 公式）")},modifier=Modifier.fillMaxWidth().padding(top=8.dp),minLines=10)
    proposal?.let{p->
        val valid=p.canApply(text)
        EdgePanel(onDismissRequest={proposal=null},title={Text("修改建议")},text={
            Column(Modifier.heightIn(max=400.dp).verticalScroll(rememberScrollState())){
                if(!valid)Text("正文已改变或结果过长，无法直接应用。",color=MaterialTheme.colorScheme.error)
                Text("原文",color=CalmBlue)
                Text(p.original.substring(p.start,p.end))
                Text("建议",color=CalmBlue)
                Text(p.replacement)
            }
        },confirmButton={TextButton(enabled=valid,onClick={
            change(p.result);applied=p;proposal=null;selection=TextRange(p.start,p.start+p.replacement.length)
        }){Text("接受建议")}},dismissButton={TextButton(onClick={proposal=null}){Text("保留原文")}})
    }
}
