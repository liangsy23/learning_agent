package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

internal data class ExperimentReceipt(val input: ExperimentInput, val id:String)
internal data class ExperimentInput(val revision:Int,val kind:String,
    val values:Map<String,Any?> = emptyMap(),val assistance:String="unknown",val reason:String="") {
    fun receipt(last: ExperimentReceipt?) =
        last?.takeIf{it.input==this} ?: ExperimentReceipt(this,UUID.randomUUID().toString())

    fun json(id:String): JSONObject {
        val fields=JSONObject()
        values.forEach{(key,value)->fields.put(key,value ?: JSONObject.NULL)}
        return JSONObject().put("request_id",id).put("kind",kind).put("revision",revision)
            .put("values",fields).put("assistance",assistance).put("reason",reason)
    }
}

private const val opportunities = "agent/opportunities"

@Composable
private fun Predict(view:JSONObject,busy:Boolean,send:(ExperimentInput)->Unit) {
    val transfer=view.getString("state")=="transfer"
    val revision=view.getInt("revision")
    val params=view.getJSONObject(if(transfer)"trial" else "parameters")
    var direction by remember { mutableStateOf("") }
    var match by remember { mutableStateOf("") }
    var missing by remember { mutableStateOf("") }
    var distance by remember { mutableStateOf("") }
    var unknown by remember { mutableStateOf(false) }
    var help by remember { mutableStateOf("unknown") }
    var reason by remember { mutableStateOf("") }
    val series=view.getString("template")=="impedance"
    val meters=distance.toDoubleOrNull()?.takeIf{ it.isFinite() && it in 0.0..1e6 }
    val ready=if(series) direction.isNotEmpty() && match.isNotEmpty()
        else (unknown || meters!=null) && (!params.has("scenario") || missing.isNotEmpty())
    Text(if(transfer)"换条件 · 自己判断" else "先预测 · 保留第一次判断",fontWeight=FontWeight.SemiBold)
    if(series){
        Text("负载 "+complexLabel(params.getDouble("r"),params.getDouble("x"))+" Ω")
        Text("为了抵消虚部，串联电抗选什么方向？")
        ReviewPicker("串联电抗",direction,listOf("positive" to "正电抗","negative" to "负电抗"),!busy){direction=it}
        Text("假设虚部恰好抵消，此时能否匹配？")
        ReviewPicker("匹配判断",match,listOf("yes" to "能匹配","no" to "仍不匹配"),!busy){match=it}
    }else{
        val speed=labNumber(params.getDouble("speed")/1e8)
        val time=labNumber(params.getDouble("delay_us"))
        Text("波速 $speed × 10⁸ m/s · 往返时差 $time μs")
        OutlinedTextField(distance,{distance=it.take(20);unknown=false},enabled=!busy,
            keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Decimal),singleLine=true,
            label={Text("断点距离（米）")},modifier=Modifier.fillMaxWidth())
        FilterChip(selected=unknown,enabled=!busy,onClick={unknown=!unknown;distance=""},label={Text("条件不足")})
        params.optionalText("scenario")?.let { condition ->
            Text("再看另一条线。$condition 为什么不能直接测距？")
            ReviewPicker("还缺什么",missing,listOf("speed" to "缺少波速","time" to "没有往返时间",
                "echo" to "无法分辨回波"),!busy){missing=it}
        }
    }
    if(view.has("hint")) Text("已记录提示 · "+view.getString("hint"))
    else TextButton(enabled=!busy,onClick={send(ExperimentInput(revision,"hint"))}){Text("看一点提示")}
    OutlinedTextField(reason,{reason=it.take(600)},label={Text("判断依据（可选）")},enabled=!busy,
        modifier=Modifier.fillMaxWidth())
    if(!view.has("hint"))ReviewPicker("这次作答",help,helpOptions,!busy){help=it}
    Button(onClick={
        val answers = mutableMapOf<String,Any?>()
        if(series){answers["direction"]=direction;answers["match"]=match=="yes"}
        else{
            answers["meters"]=if(unknown)null else meters
            if(params.has("scenario"))answers["missing"]=missing
        }
        send(ExperimentInput(revision,if(transfer)"grade" else "predict",answers,help,reason))
    },enabled=!busy && ready) {Text(if(transfer)"提交新判断" else "记录预测并验证")}
}

@Composable
private fun LabFeedback(items:List<JSONObject>){
    items.forEach { row ->
        val grade=if(row.getBoolean("correct")) "正确" else "需要再看"
        Text(row.getString("label")+" · "+grade,fontWeight=FontWeight.SemiBold)
        Text(row.getString("question"))
        Text("你的选择为「"+row.getString("answer")+"」。"+row.getString("feedback"))
    }
}

@Composable
private fun ExperimentResults(client: Client, view:JSONObject, path:String,busy:Boolean,send:(ExperimentInput)->Unit){
    val done=view.getString("state")=="done"
    val series=view.getString("template")=="impedance"
    val revision=view.getInt("revision")
    val observation=view.getJSONObject("observation")
    if(done){
        Text("新条件判分",fontWeight=FontWeight.SemiBold)
        LabFeedback(view.getJSONArray("evaluation").objects())
        Text(if(series)"只记录这两项判断，未评估完整匹配网络设计。" else "只记录实际核对的步骤。")
    }else Text("模拟验证 · 已调参 "+view.optInt("changes")+" 次",fontWeight=FontWeight.SemiBold)
    val first=view.getJSONObject("prediction")
    var show by remember(done){mutableStateOf(!done)}
    val help = helpOptions.find{it.first==first.getString("assistance")}?.second ?: "未标明"
    TextButton(onClick={show=!show}){Text(if(show)"收起首次预测" else "首次预测 · $help")}
    if(show)LabFeedback(first.getJSONArray("results").objects())
    if(done)Text("上次模拟 · 保留原来的参数",fontWeight=FontWeight.SemiBold)
    Text(view.getString("basis_formula"))
    val change:((Map<String,Any?>)->Unit)? = if(done) null
        else { fields -> send(ExperimentInput(revision,"simulate",fields)) }
    key(revision) {
        if(series) SeriesBench(observation,busy,change)
        else PulseBench(observation,busy,change)
    }
    if(!series)Measurements(client,path,view.getJSONObject("source").getString("course_id"))
    Text(view.getString("counterexample"))
    if(!done) Button(enabled=!busy,onClick={send(ExperimentInput(revision,"transfer"))}) {
        Text("换一组条件独立判断")
    }
}

@Composable
internal fun ExperimentCard(client:Client, summary:JSONObject,open:(JSONObject)->Unit,chat:((String)->Unit)?=null){
    val id=summary.getString("opportunity_id")
    val path="$opportunities/$id"
    val scope=rememberCoroutineScope()
    var view by remember(id){mutableStateOf<JSONObject?>(null)}
    var expanded by rememberSaveable(id){mutableStateOf(false)}
    var explain by rememberSaveable(id){mutableStateOf(false)}
    var busy by remember(id){mutableStateOf(false)}
    var error by remember(id){mutableStateOf("")}
    var last by remember(id){mutableStateOf<ExperimentReceipt?>(null)}
    var hidden by remember(id){mutableStateOf(false)}
    fun execute(input:ExperimentInput?=null,back:Boolean=false,resume:Boolean=false){
        if(busy)return
        busy=true
        error=""
        scope.launch {
            try{
                var result=if(input!=null){
                    val receipt=input.receipt(last)
                    last=receipt
                    client.apiCall(path,"POST",input.json(receipt.id)) as JSONObject
                }else client.apiCall(path) as JSONObject
                var count=0
                while(result.optString("state")=="pending" && count<35){
                    delay(if(count++<6)1000L else 3000L)
                    result=client.apiCall(path) as JSONObject
                }
                if(result.optString("state")=="dismissed" || (chat!=null&&!result.optBoolean("kept"))){
                    hidden=true
                    view=null
                    return@launch
                }
                if(result.optString("state")=="pending")return@launch
                view=result
                if(input!=null)last=null
                if(input?.kind=="grade")client.historyRevision++
                if(input?.kind in listOf("start","revisit") || resume)expanded=true
                if(input?.kind=="later")expanded=false
                if(back)open(result.getJSONObject("source"))
            }catch(e:CancellationException){throw e}
            catch(e:ApiRequestRejected){
                if(e.status in listOf(401,403,404)){
                    hidden=true;view=null
                } else error=e.message ?: "原题有变，请刷新。"
            }catch(_:Exception){error="没收到回执，可以重试原操作或重新读取。"}
            finally{busy=false}
        }
    }
    LaunchedEffect(id,summary.optInt("revision"),client.historyRevision){execute()}
    LaunchedEffect(id,view?.optLong("expires")){
        view?.optLong("expires")?.let{ delay((it-System.currentTimeMillis()).coerceAtLeast(0L));hidden=true }
    }
    if(hidden || view==null && error.isBlank())return
    OutlinedCard(Modifier.fillMaxWidth().testTag("experiment-card")){
        Column(Modifier.fillMaxWidth().padding(14.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            view?.let{ data ->
                val stage=data.getString("state")
                val offered=stage=="later" || stage=="offered"
                fun act(kind:String)=execute(ExperimentInput(data.getInt("revision"),kind))
                Text("动手验证 · 约 "+data.getInt("minutes")+" 分钟",color=CalmMuted)
                Text(data.getString("title"),fontWeight=FontWeight.SemiBold)
                if(expanded)TextButton(onClick={expanded=false}){Text("收起实践")}
                if(expanded || offered){
                    Text(data.getString("focus"))
                    Text(data.getString("fixed"),style=MaterialTheme.typography.bodySmall)
                }
                if(expanded && !offered)key(stage){
                    if(stage=="predict" || stage=="transfer")Predict(data,busy){execute(it)}
                    else ExperimentResults(client,data,path,busy){execute(it)}
                }
                if(offered){
                    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                        Button(enabled=!busy,onClick={act("start")}){Text("试一次")}
                        if(stage=="offered")TextButton(enabled=!busy,onClick={act("later")}){Text("稍后")}
                    }
                } else if(!expanded){
                    Button(enabled=!busy,onClick={if(stage=="done")act("revisit") else execute(resume=true)}){
                        Text(if(stage=="done")"回看验证结果" else "继续验证")
                    }
                }
                val kept=data.getBoolean("kept")
                TextButton(enabled=!busy,onClick={act(if(kept)"forget" else "keep")}){
                    Text(if(kept)"移出跟进" else "保留到跟进")
                }
                if(offered)TextButton(enabled=!busy,onClick={act("dismiss")}){Text("本课不再推荐此实验")}
                TextButton(onClick={explain=!explain}){Text("为什么建议我试这个？")}
                if(explain){
                    Text(data.getString("why"))
                    Text("「"+data.getString("basis")+"」")
                    Text("实验模板 v"+data.getInt("version")+" · 有效期至 "+
                        java.text.DateFormat.getDateTimeInstance().format(java.util.Date(data.getLong("expires"))))
                }
                val source=data.getJSONObject("source")
                if(listOf("asset_id","note_id","recording_id").any{source.has(it)})
                    TextButton(enabled=!busy,onClick={execute(back=true)}){Text("回到原题")}
                if(chat!=null) TextButton(onClick={chat(data.getString("conversation_id"))}){Text("打开原对话")}
            }
            if(error.isNotBlank()){
                Text(error,color=MaterialTheme.colorScheme.error)
                TextButton(enabled=!busy,onClick={execute()}){Text("重新读取")}
            }
        }
    }
}

@Composable
internal fun SavedExperiments(client:Client,open:(JSONObject)->Unit,chat:(String)->Unit){
    var saved by remember(client){mutableStateOf(emptyList<JSONObject>())}
    var refresh by remember {mutableIntStateOf(0)}
    var failed by remember {mutableStateOf(false)}
    LaunchedEffect(client,refresh){
        try {
            saved=(client.apiCall(opportunities) as JSONObject).getJSONArray("items").objects()
            failed=false
        } catch(e:CancellationException){throw e}
        catch(_:Exception){failed=true}
    }
    if(failed)TextButton(onClick={refresh++}){Text("重新读取保留的实验")}
    saved.forEach { item ->
        key(item.getString("opportunity_id")) { ExperimentCard(client,item,open,chat) }
    }
}
