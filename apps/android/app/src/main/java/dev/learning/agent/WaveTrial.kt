package dev.learning.agent

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import org.json.JSONArray
import java.util.UUID
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.roundToInt

internal data class WaveTrial(val z0:Double,val zl:Double,val voltage:Double,val phase:Double=.74,val origin:String=""){
    val gamma get()=(zl-z0)/(zl+z0)
    val reflected get()=gamma*voltage
    fun valid()=z0 in 1.0..1000.0 && zl in 0.0..1000.0 && voltage in -50.0..50.0 && phase in 0.0..1.0
    fun json()=JSONObject().put("kind","wave").put("z0",z0).put("zl",zl).put("voltage",voltage)
        .put("phase",phase).put("origin",origin.take(360))
    fun adjust(text:String):WaveTrial?{
        val m=terms(text)
        if(m.isEmpty())return null
        return copy(z0=m["z0"]?:z0,zl=m["zl"]?:zl,voltage=m["voltage"]?:voltage).takeIf{it.valid()}
    }
    companion object{
        fun read(o:JSONObject)=WaveTrial(o.optDouble("z0"),o.optDouble("zl"),o.optDouble("voltage"),o.optDouble("phase"),o.optString("origin")).takeIf{it.valid()}
        private val pattern=Regex("""(Z0|特性阻抗|ZL|负载(?:阻抗)?|V\+|入射(?:波)?(?:电压|幅度)?)\s*(?:调到|调整为|改成|改为|调为|设为|为|是|=|：)?\s*([+-]?\d+(?:\.\d+)?)\s*(Ω|Omega|欧姆|V|伏)?""",RegexOption.IGNORE_CASE)
        fun terms(text:String):Map<String,Double>{
            val raw=text.replace('₀','0').replace('＋','+').replace('⁺','+').replace('−','-').replace(Regex("""[_{}^\\$]"""),"")
            return buildMap {
                for(m in pattern.findAll(raw)){
                    // A bare prefix of "3 mV" or "100 kΩ" is not 3 V or 100 Ω.
                    if(m.groupValues[3].isEmpty()&&raw.getOrNull(m.range.last+1)?.let{it in 'a'..'z'||it in 'A'..'Z'||it=='千'||it=='毫'||it=='微'}==true)continue
                    val name=m.groupValues[1].uppercase()
                    val key=when{ name=="Z0"||name.contains("特性")->"z0"
                        name=="ZL"||name.contains("负载")->"zl"
                        else->"voltage" }
                    val unit=m.groupValues[3].uppercase()
                    if(unit.isNotBlank()&&(unit in listOf("V","伏"))!=(key=="voltage"))continue
                    put(key,m.groupValues[2].toDouble())
                }
            }
        }
    }
}

private fun rounded(n:Double)=(n*10000).roundToInt()/10000.0

@Composable
internal fun WavePreview(value:WaveTrial,modifier:Modifier=Modifier){
    Canvas(modifier.fillMaxWidth().height(105.dp)){
        val center=size.height/2
        drawLine(Color(0xffb5c6dd),Offset(0f,center),Offset(size.width,center),2f)
        for(back in listOf(false,true)){
            val path=Path()
            for(i in 0..180){
                val x=i/180.0
                val d=((if(back)2-x else x)-2*value.phase)/.068
                val amp=(if(back)value.reflected else value.voltage)*exp(-.5*d*d)/abs(value.voltage).coerceAtLeast(.1)
                val y=center*(1f-.83f*amp.toFloat())
                if(i==0)path.moveTo(0f,y) else path.lineTo(x.toFloat()*size.width,y)
            }
            drawPath(path,if(back)Color(0xffb45118)else Color(0xff225fb6),style=Stroke(width=2.dp.toPx()))
        }
    }
}

@Composable
internal fun WaveDialog(data:JSONObject, client:Client, close:()->Unit){
    val scope=rememberCoroutineScope()
    val chat=data.optBoolean("chat")
    val original=remember(data){data.optJSONObject("state")?.let{WaveTrial.read(it)}}
    val terms=remember(data){WaveTrial.terms(data.optString("text"))}
    val excerpt=remember(data){
        val url=data.optString("selectionImage")
        if(!url.startsWith("data:image/jpeg;base64,")||url.length>2_000_000)null
        else runCatching {
            val bytes=android.util.Base64.decode(url.substringAfter(','),android.util.Base64.DEFAULT)
            val bounds=android.graphics.BitmapFactory.Options().apply{inJustDecodeBounds=true}
            android.graphics.BitmapFactory.decodeByteArray(bytes,0,bytes.size,bounds)
            if(bounds.outWidth in 1..1550 && bounds.outHeight in 1..1550)
                android.graphics.BitmapFactory.decodeByteArray(bytes,0,bytes.size)?.asImageBitmap()
            else null
        }.getOrNull()
    }
    val origin=remember(data){
        val source=data.optJSONObject("source")
        val label=when{
            source==null->""
            source.optionalText("asset_id")!=null->(source.optionalText("name")?:"课件")+"第 "+source.optInt("page",1)+" 页"
            source.optionalText("recording_id")!=null->"课堂原声第 "+(source.optInt("segment",0)+1)+" 段"
            else->source.optionalText("note_title").orEmpty()
        }
        listOf(data.optString("title"),label).filter{it.isNotBlank()}.joinToString(" · ").take(360)
    }
    var z0 by remember(data){mutableStateOf((original?.z0?:terms["z0"])?.toString().orEmpty())}
    var zl by remember(data){mutableStateOf((original?.zl?:terms["zl"])?.toString().orEmpty())}
    var volts by remember(data){mutableStateOf((original?.voltage?:terms["voltage"])?.toString().orEmpty())}
    var phase by remember(data){mutableDoubleStateOf(original?.phase?:.74)}
    val current=WaveTrial(z0.toDoubleOrNull()?:Double.NaN,zl.toDoubleOrNull()?:Double.NaN,
        volts.toDoubleOrNull()?:Double.NaN,phase,original?.origin?:origin).takeIf{it.valid()}
    var baseline by remember(data){mutableStateOf(current)}
    LaunchedEffect(data,current!=null){if(baseline==null&&current!=null)baseline=current}
    var playing by remember(data){mutableStateOf(false)}
    var note by remember(data){mutableStateOf("")}
    var saves by remember(data){mutableStateOf(emptyList<WaveTrial>())}
    val conversation=client.conversationId
    val owner=client.workbookOwner
    val context=LocalContext.current
    val localKey=remember(owner,data){
        if(owner.isBlank()||data.optString("id").isBlank())null
        else UUID.nameUUIDFromBytes(JSONArray(listOf(owner,data.optString("id"),data.optString("pageId"))).toString().toByteArray()).toString()
    }
    val local=remember(context){context.getSharedPreferences("alan.wave.trials",android.content.Context.MODE_PRIVATE)}
    fun use(v:WaveTrial){playing=false;z0=v.z0.toString();zl=v.zl.toString();volts=v.voltage.toString();phase=v.phase}
    LaunchedEffect(playing){while(playing){delay(40);phase=(phase+0.0091)%1}}
    // The dialog can reopen in the same frame for another question in this
    // conversation. Match the key of the saved list, even when localKey is null.
    LaunchedEffect(data,conversation,localKey){
        saves=emptyList()
        try{
            if(conversation.isBlank()){
                if(localKey!=null)saves=JSONArray(local.getString(localKey,"[]")?:"[]").objects().mapNotNull{WaveTrial.read(it)}
                return@LaunchedEffect
            }
            val result=client.apiCall("workspace/methods",extraQuery=mapOf("method" to "visual","conversation_id" to conversation)) as JSONObject
            saves=result.getJSONArray("items").objects().mapNotNull{WaveTrial.read(it.getJSONObject("state"))}
        }catch(e:CancellationException){throw e}catch(_:Exception){note="暂时无法读取试算历史"}
    }
    Dialog(onDismissRequest=close,properties=DialogProperties(usePlatformDefaultWidth=false,decorFitsSystemWindows=false)){
        Surface(Modifier.fillMaxSize()){
            Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()){
              CalmHeader("电压反射试算",close,data.optString("back","返回原稿").removePrefix("返回"))
              Column(Modifier.weight(1f).verticalScroll(rememberScrollState())
                .padding(horizontal=18.dp,vertical=8.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
                Text((current?.origin?:origin).ifBlank{"无损线 · 纯电阻负载"})
                excerpt?.let{
                    Text("本次作答选区",color=CalmMuted)
                    Image(it,"本次作答选区",modifier=Modifier.fillMaxWidth().heightIn(max=144.dp))
                }
                OutlinedTextField(z0,{playing=false;z0=it},label={Text("特性阻抗 1–1000 Ω")},singleLine=true)
                OutlinedTextField(zl,{playing=false;zl=it},label={Text("负载 0–1000 Ω")},singleLine=true)
                OutlinedTextField(volts,{playing=false;volts=it},label={Text("入射电压 −50–50 V")},singleLine=true)
                if(current==null)Text("请补齐参数并核对范围。")else{
                    Text("负载阻抗  ${rounded(current.zl)} Ω",style=MaterialTheme.typography.labelLarge)
                    Slider(value=current.zl.toFloat(),onValueChange={playing=false;zl=rounded(it.toDouble()).toString()},valueRange=0f..1000f,
                        modifier=Modifier.semantics{contentDescription="试算负载，单位欧姆"})
                    WavePreview(current)
                    Text("蓝色入射 →    ← 橙色反射")
                    Text("Γ = "+rounded(current.gamma)+"   反射电压 "+rounded(current.reflected)+" V")
                    Text("传播进度  ${(phase*100).toInt()}%",style=MaterialTheme.typography.labelLarge)
                    Slider(value=phase.toFloat(),onValueChange={playing=false;phase=it.toDouble()},
                        modifier=Modifier.semantics{contentDescription="传播进度"})
                    @OptIn(ExperimentalLayoutApi::class)
                    FlowRow(Modifier.fillMaxWidth()){
                        TextButton(onClick={if(baseline==null)baseline=current;playing=!playing}){Text(if(playing)"暂停" else "播放")}
                        TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),onClick={baseline?.let(::use)}){Text("复位")}
                        if(conversation.isNotBlank()||localKey!=null)TextButton(colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted),onClick={
                            playing=false
                            scope.launch{
                                try{
                                    if(conversation.isBlank()&&localKey!=null){
                                        val next=(listOf(current)+saves).distinct().take(30)
                                        val entries=JSONArray(next.map{it.json()}).toString()
                                        val saved=kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO){
                                            local.edit().putString(localKey,entries).commit()
                                        }
                                        if(saved){saves=next;note="已存本机"}else note="本机保存失败，已保留当前参数"
                                        return@launch
                                    }
                                    client.apiCall("workspace/methods/waves","POST",JSONObject().put("id",UUID.randomUUID().toString())
                                        .put("conversation_id",conversation).put("state",current.json())
                                        .put("course_id",data.optionalText("course_id")
                                            ?:data.optJSONObject("source")?.optionalText("course_id")
                                            ?:if(chat)client.chatContext?.optionalText("course_id") else null)
                                        .put("topic",data.optString("title").ifBlank{current.origin}.take(240)))
                                    saves=listOf(current)+saves;note="已另存试算"
                                }catch(e:CancellationException){throw e}catch(_:Exception){note="保存失败，已保留当前参数"}
                            }
                        }){Text("另存试算")}
                    }
                    if(chat)Button(onClick={client.wave=current;close()}){Text("带回对话继续问")}
                }
                if(note.isNotEmpty())Text(note)
                saves.forEach{v->TextButton(onClick={use(v);baseline=v}){Text("打开 "+v.origin.take(48)+" · "+v.zl+" Ω · "+rounded(v.reflected)+" V")}}
              }
            }
        }
    }
}
