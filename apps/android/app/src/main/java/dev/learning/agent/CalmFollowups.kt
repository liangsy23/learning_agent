package dev.learning.agent

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.util.Calendar
import java.util.Date

@OptIn(ExperimentalMaterial3Api::class)
@Composable internal fun CalmFollowups(client:Client,open:(String)->Unit) {
 val scope=rememberCoroutineScope();val context=LocalContext.current
 var goals by remember{mutableStateOf(emptyList<JSONObject>())};var error by remember{mutableStateOf("")};var selected by remember{mutableStateOf<JSONObject?>(null)};var form by remember{mutableStateOf(false)};var title by remember{mutableStateOf("")};var due by remember{mutableLongStateOf(0)};var busy by remember{mutableStateOf(false)}
 suspend fun refresh(){goals=(client.apiCall("advice/goals") as JSONArray).objects();ReminderAlarms(context).replace(goals)}
 fun run(action:suspend()->Unit){if(busy)return;busy=true;scope.launch{try{action();refresh();selected=null;form=false;error=""}catch(e:CancellationException){throw e}catch(e:Exception){error=e.message?:"保存失败，请重试"}finally{busy=false}}}
 LaunchedEffect(Unit){try{refresh()}catch(e:CancellationException){throw e}catch(e:Exception){error="跟进暂时无法读取，请重试。"}}
 LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(horizontal=24.dp,vertical=10.dp)) {
  item{AgentScheduledTasks(client,open)}
  item{Text("提醒与事项",fontSize=18.sp,fontWeight=FontWeight.Medium,modifier=Modifier.padding(top=28.dp,bottom=16.dp));if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error,fontSize=13.sp)}
  items(goals){g->Column(Modifier.fillMaxWidth().clickable{selected=g}.padding(vertical=20.dp)){Text(g.optString("title"),fontSize=17.sp,fontWeight=FontWeight.Medium);Text(when{g.optBoolean("completed")->"已完成";g.optBoolean("paused")->"已暂停，不再提醒";g.optLong("remind_at")>0->DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.SHORT).format(Date(g.optLong("remind_at")*1000))+" 提醒";else->"已记录 · 未设置提醒时间"},fontSize=14.sp,color=CalmMuted,modifier=Modifier.padding(top=9.dp))};HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)}
  if(goals.isEmpty())item{Text("有需要记住的事，可以直接交代给我。",fontSize=15.sp,color=CalmMuted,modifier=Modifier.padding(vertical=30.dp))}
  item{TextButton(onClick={title="";due=0;form=true;selected=null}){Text("交代一件事 →")};Text("提醒会遵守你的免打扰设置。",fontSize=13.sp,color=CalmMuted,modifier=Modifier.padding(top=28.dp))}
 }
 if(selected!=null||form)ModalBottomSheet(onDismissRequest={selected=null;form=false},containerColor=MaterialTheme.colorScheme.surface){Column(Modifier.fillMaxWidth().padding(24.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
  if(form){Text("交代一件事",fontSize=21.sp,fontWeight=FontWeight.SemiBold);OutlinedTextField(title,{if(it.length<=160)title=it},label={Text("要做什么")},modifier=Modifier.fillMaxWidth());TextButton(onClick={val cal=Calendar.getInstance().apply{if(due>0)timeInMillis=due*1000};DatePickerDialog(context,{_,y,m,d->cal.set(y,m,d);TimePickerDialog(context,{_,h,min->cal.set(Calendar.HOUR_OF_DAY,h);cal.set(Calendar.MINUTE,min);cal.set(Calendar.SECOND,0);due=cal.timeInMillis/1000},cal.get(Calendar.HOUR_OF_DAY),cal.get(Calendar.MINUTE),true).show()},cal.get(Calendar.YEAR),cal.get(Calendar.MONTH),cal.get(Calendar.DAY_OF_MONTH)).show()}){Text(if(due>0)DateFormat.getDateTimeInstance().format(Date(due*1000))else"选择提醒时间")};if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error);Button(enabled=!busy&&title.isNotBlank()&&due>System.currentTimeMillis()/1000,onClick={run{client.apiCall(if(selected==null)"advice/goals"else"advice/goals/${selected!!.getString("id")}",if(selected==null)"POST"else"PATCH",JSONObject().put("title",title).put("remind_at",due))}}){Text("保存提醒")}}
  else selected?.let{g->Text(g.optString("title"),fontSize=21.sp,fontWeight=FontWeight.SemiBold);TextButton(enabled=!busy,onClick={run{client.apiCall("advice/goals/${g.getString("id")}","PATCH",JSONObject().put("paused",!g.optBoolean("paused")))}}){Text(if(g.optBoolean("paused"))"继续提醒"else"暂停提醒")};TextButton(onClick={title=g.optString("title");due=g.optLong("remind_at");form=true}){Text("修改事项")};TextButton(enabled=!busy,onClick={run{client.apiCall("advice/goals/${g.getString("id")}","PATCH",JSONObject().put("completed",true))}}){Text("完成事项")};TextButton(enabled=!busy,onClick={run{client.apiCall("advice/goals/${g.getString("id")}","DELETE")}}){Text("结束跟进")}}
  TextButton(onClick={selected=null;form=false}){Text("关闭")};Spacer(Modifier.height(16.dp))
 }}
}
