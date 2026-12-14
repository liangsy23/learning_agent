package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

@Composable
internal fun AssessmentNotice(client: Client, changed:(Boolean)->Unit={}) {
    val scope=rememberCoroutineScope()
    val context=LocalContext.current
    var rule by remember { mutableStateOf<JSONObject?>(null) }
    var managing by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }

    LaunchedEffect(client.activeAgentRun?.optString("state")) {
        while(true) {
            try { rule=client.apiCall("agent/assessment") as? JSONObject }
            catch(e:CancellationException){throw e}
            catch(_:Exception){}
            delay(15000)
        }
    }
    LaunchedEffect(rule!=null){changed(rule!=null)}
    val active=rule?:return
    val url="agent/assessment/"+active.getString("id")
    fun save(action:suspend ()->Unit) {
        if(busy)return
        busy=true;error=""
        scope.launch {
            try { action(); managing=false;confirm=false }
            catch(e:CancellationException){throw e}
            catch(_:Exception){error="没有更新成功，请重试。"}
            finally {busy=false}
        }
    }
    val end=active.optLong("ends_at")
    Surface(color=MaterialTheme.colorScheme.tertiaryContainer) {
        Row(Modifier.fillMaxWidth().padding(horizontal=16.dp),verticalAlignment=Alignment.CenterVertically){
            val detail=if(end>0)" · "+DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT).format(Date(end*1000))+" 结束" else ""
            Text("考核独立作答"+detail,Modifier.weight(1f),fontSize=13.sp)
            TextButton(onClick={managing=true}){Text("管理")}
        }
    }
    if(managing)AlertDialog(
        onDismissRequest={if(!busy){managing=false;confirm=false}},
        title={Text(if(confirm)"确认这场考核已交卷？" else "考核独立作答")},
        text={Column {
            Text(if(confirm)"确认后，阿蓝会恢复讲解。" else "已交卷可以恢复讲解，也可以设定本场考核的结束时间。")
            if(!confirm)TextButton(enabled=!busy,onClick={
                showReminderPicker(context,end){time->
                    if(time<=System.currentTimeMillis()/1000)error="请选择未来的结束时间"
                    else save { rule=client.apiCall(url,"PATCH",JSONObject().put("ends_at",time)) as JSONObject }
                }
            }){Text("设置结束时间")}
            if(error.isNotEmpty())Text(error,color=MaterialTheme.colorScheme.error)
        }},
        confirmButton={TextButton(enabled=!busy,onClick={
            if(confirm)save {client.apiCall(url,"DELETE");rule=null} else confirm=true
        }){Text(if(confirm)"确认已交卷" else "我已交卷")}},
        dismissButton={TextButton(enabled=!busy,onClick={managing=false;confirm=false}){Text("关闭")}},
    )
}
