package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun AgentKnowledgeSheet(client: Client) {
    val scope=rememberCoroutineScope()
    var rows by remember{mutableStateOf(emptyList<JSONObject>())}
    var files by remember{mutableStateOf(emptyList<JSONObject>())}
    var creating by remember{mutableStateOf(false)}
    var title by remember{mutableStateOf("")}
    var selectedFiles by remember{mutableStateOf(emptyList<String>())}
    var submitted by remember{mutableStateOf<JSONObject?>(null)}
    var busy by remember{mutableStateOf(false)}
    var error by remember{mutableStateOf("")}
    suspend fun load(){rows=client.agentGet("knowledge").objects()}
    LaunchedEffect(Unit){while(true){try{load()}catch(e:CancellationException){throw e}catch(e:Exception){error="学习资料暂时无法读取，请稍后重试。"};delay(2000)}}
    fun prepare(){scope.launch{try{files=(client.apiCall("files") as JSONArray).objects();title="";selectedFiles=emptyList();submitted=null;creating=true;error=""}catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"资料未能读取"}}}
    fun save(){if(busy)return;busy=true;error="";scope.launch{try{
        val body=submitted?:JSONObject().put("id",UUID.randomUUID().toString()).put("title",title.trim()).put("asset_ids",JSONArray(selectedFiles)).also{submitted=it}
        client.apiCall("agent/knowledge","POST",body);load();creating=false;submitted=null
    }catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"准备结果待核对，请重试"}finally{busy=false}}}
    ModalBottomSheet(onDismissRequest={if(!busy)client.chatKnowledgeOpen=false},containerColor=MaterialTheme.colorScheme.surface){
        Column(Modifier.fillMaxWidth().imePadding().padding(horizontal=24.dp,vertical=12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
            Text("资料组",fontSize=21.sp)
            if(creating){
                OutlinedTextField(title,{if(it.length<=160)title=it},label={Text("资料名称")},placeholder={Text("例如：电路实验讲义")},enabled=!busy&&submitted==null,modifier=Modifier.fillMaxWidth())
                LazyColumn(Modifier.fillMaxWidth().heightIn(max=330.dp)){items(files,key={it.getString("id")}){file->
                    Row(Modifier.fillMaxWidth().padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically){
                        Checkbox(checked=selectedFiles.contains(file.getString("id")),enabled=!busy&&submitted==null,onCheckedChange={checked->selectedFiles=if(checked)selectedFiles+file.getString("id")else selectedFiles-file.getString("id")})
                        Text(file.getString("name"),Modifier.weight(1f),fontSize=15.sp,maxLines=3,overflow=TextOverflow.Ellipsis)
                    }
                }}
                if(files.isEmpty())Text("先通过加号上传资料，再在这里选择。",color=CalmMuted,fontSize=14.sp)
                Button(enabled=!busy&&title.isNotBlank()&&selectedFiles.isNotEmpty(),onClick=::save){Text(if(submitted!=null)"核对并重试"else"准备这组资料")}
            }else{
                Text("选定后，阿蓝会从这些资料中查找内容。",fontSize=14.sp,color=CalmMuted)
                LazyColumn(Modifier.fillMaxWidth().heightIn(max=420.dp)){items(rows,key={it.getString("id")}){row->
                    val id=row.getString("id");val chosen=client.knowledgeIds.contains(id);val state=row.optString("state")
                    Row(Modifier.fillMaxWidth().padding(vertical=10.dp),verticalAlignment=Alignment.CenterVertically){
                        Checkbox(checked=chosen,enabled=state=="ready"||chosen,modifier=Modifier.semantics{contentDescription="学习资料："+row.getString("title")},onCheckedChange={checked->
                            client.knowledgeIds=if(checked)client.knowledgeIds+id else client.knowledgeIds-id
                            client.knowledgeTitles=rows.filter{client.knowledgeIds.contains(it.getString("id"))}.map{it.getString("title")}
                        })
                        Column(Modifier.weight(1f)){
                            Text(row.getString("title"),fontSize=16.sp)
                            val assets=row.optJSONArray("assets")?.objects().orEmpty()
                            if(assets.isNotEmpty()){
                                val courses=assets.mapNotNull { asset->client.files.firstOrNull { it.id==asset.optString("id") }?.course }.distinct()
                                val summary=listOfNotNull(courses.takeIf{it.isNotEmpty()}?.joinToString("、"),
                                    "${assets.size} 份资料",assets.take(3).joinToString("、"){it.optString("name")}).joinToString(" · ")
                                Text(summary,modifier=Modifier.padding(top=4.dp),fontSize=13.sp,color=CalmMuted,maxLines=3,overflow=TextOverflow.Ellipsis)
                            }
                            Text(when(state){"ready"->"可以使用";"queued"->"正在排队";"indexing"->"正在准备";else->row.optString("error").ifBlank{"需要重新准备"}},fontSize=12.sp,color=CalmMuted,modifier=Modifier.padding(top=6.dp))
                        }
                    }
                }}
                TextButton(onClick=::prepare){Text("添加一组资料")}
            }
            if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error,fontSize=13.sp)
            TextButton(enabled=!busy,onClick={client.chatKnowledgeOpen=false}){Text("关闭")}
            Spacer(Modifier.height(16.dp))
        }
    }
}
