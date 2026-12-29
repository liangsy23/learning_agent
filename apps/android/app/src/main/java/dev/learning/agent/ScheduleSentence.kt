package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.text.DateFormat
import java.time.OffsetDateTime
import java.util.Date
import java.util.UUID

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ScheduleSentence(client:Client, initial:String, preview:JSONObject, close:()->Unit, saved:(String?)->Unit) {
    val scope=rememberCoroutineScope()
    var sentence by remember { mutableStateOf(initial) }
    var intent by remember { mutableStateOf<JSONObject?>(preview) }
    var id by remember { mutableStateOf(UUID.randomUUID().toString()) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val current=intent
    val review=current!=null && current.optString("kind")!="clarify"
    val sheet=rememberModalBottomSheetState(skipPartiallyExpanded=true)
    ModalBottomSheet(onDismissRequest={if(!busy)close()},sheetState=sheet,containerColor=androidx.compose.ui.graphics.Color.White) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding().padding(22.dp),
            verticalArrangement=Arrangement.spacedBy(12.dp)){
            Text("交代一件事",style=MaterialTheme.typography.titleLarge)
            if(!review)OutlinedTextField(sentence,{sentence=it.take(1000)},enabled=!busy,modifier=Modifier.fillMaxWidth(),
                label={Text(current?.optString("question")?.takeIf{it.isNotBlank()}?:"你想让我帮你做什么？")},
                placeholder={Text("例如，明晚七点提醒我交实验报告")},minLines=2)
            else if(current!=null) {
                Text(current.getString("title"),style=MaterialTheme.typography.titleMedium)
                val start=Date.from(OffsetDateTime.parse(current.getString("run_at")).toInstant())
                val date=DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT).format(start)
                val repeat=current.optInt("repeat_days").takeIf{it>0}?.let{" · 每 "+it+" 天"}.orEmpty()
                val task=current.getString("kind")=="delegate"
                Text((if(task)"阿蓝到时执行" else "提醒我")+" · "+date+repeat)
                if(task)Text(current.optString("task"))
                TextButton(enabled=!busy,onClick={intent=null;id=UUID.randomUUID().toString()}){Text("修改原话")}
            }
            if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
            Button(enabled=!busy&&sentence.isNotBlank(),onClick={
                busy=true;error=""
                scope.launch{
                    try{
                        if(!review||current==null)intent=client.apiCall("advice/schedule-intent/preview","POST",
                            JSONObject().put("text",sentence.trim())) as JSONObject
                        else {
                            val result=client.apiCall("advice/schedule-intent/confirm","POST",JSONObject(current.toString()).put("id",id)) as JSONObject
                            var run=result.optJSONObject("run")
                            for(index in 0 until 80){
                                val executing=run?:break
                                if(executing.optString("state") !in setOf("queued","running","recovering"))break
                                delay(250)
                                run=client.apiCall("agent/runs/"+executing.getString("id")) as JSONObject
                            }
                            if(run!=null&&run.optString("state")!="completed")
                                error=run.optString("error").ifBlank{"安排仍在确认中，请稍后查看。"}
                            else {saved(result.optJSONObject("goal")?.optionalText("id"));close()}
                        }
                    }catch(e:CancellationException){throw e}
                    catch(e:Exception){error=if(e is ApiRequestRejected)e.message.orEmpty() else "这项安排暂未保存，请重试。"}
                    finally{busy=false}
                }
            }){Text(if(busy)"处理中…" else if(review)"确认安排" else "查看安排")}
            Spacer(Modifier.height(10.dp))
        }
    }
}
