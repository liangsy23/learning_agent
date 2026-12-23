package dev.learning.agent

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.util.Locale
import kotlin.math.abs
import kotlin.math.round
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

internal fun labNumber(v: Double) = String.format(Locale.ROOT,"%.3f",v).trimEnd('0').trimEnd('.')
internal fun complexLabel(r: Double,x: Double) = labNumber(r) + (if (x<0) " − j" else " + j") + labNumber(abs(x))
internal fun pulseTime(x: Double, first: Double, last: Double) =
    round((first + x.coerceIn(0.0,1.0) * (last-first)) * 100) / 100
internal fun nextCursor(marked: List<Double>,t: Double) =
    if (marked.size==1 && t>marked[0]) marked+t else listOf(t)

private val priorColor=Color(0xFFB05E18)
private val gridColor=Color(0xFFB0BDC9)

@Composable
private fun Adjust(label: String, current: Double, unit: String, range: ClosedFloatingPointRange<Float>,
                   enabled: Boolean, change: (Double)->Unit) {
    Text(label+"  "+labNumber(current)+" "+unit)
    Slider(current.toFloat(), { change(it.toDouble()) }, valueRange=range,enabled=enabled,
        modifier=Modifier.fillMaxWidth().semantics { contentDescription=label })
}

@Composable
internal fun SeriesBench(value: JSONObject, busy: Boolean, change: ((Map<String,Any?>)->Unit)?) {
    val before=value.getJSONObject("before")
    val after=value.getJSONObject("after")
    var r by remember { mutableDoubleStateOf(value.getDouble("r")) }
    var x by remember { mutableDoubleStateOf(value.getDouble("x")) }
    var xs by remember { mutableDoubleStateOf(value.getDouble("xs")) }
    Text("反射系数复平面 · 横轴为实部，纵轴为虚部")
    Box(Modifier.fillMaxWidth(),contentAlignment=Alignment.Center) {
        Canvas(Modifier.size(196.dp).semantics { contentDescription="反射系数复平面" }) {
            val radius=size.minDimension*.45f
            fun point(p: JSONObject) = Offset(center.x+radius*p.getDouble("real").toFloat(),
                center.y-radius*p.getDouble("imag").toFloat())
            drawCircle(gridColor,radius,center,style=Stroke(1.dp.toPx()))
            drawLine(gridColor,Offset(0f,center.y),Offset(size.width,center.y),1.dp.toPx())
            drawLine(gridColor,Offset(center.x,0f),Offset(center.x,size.height),1.dp.toPx())
            drawLine(Color.Gray,point(before),point(after),1.dp.toPx())
            drawCircle(priorColor,7.dp.toPx(),point(before),style=Stroke(2.dp.toPx()))
            drawCircle(CalmBlue,4.dp.toPx(),point(after))
        }
    }
    listOf(before,after).forEachIndexed { index,item ->
        val label = (if (index==0) "○ 补偿前" else "● 补偿后")+
            " · "+(if(item.getBoolean("matched")) "匹配" else "不匹配")
        Text(label,color=if(index==0) priorColor else CalmBlue,fontWeight=FontWeight.SemiBold)
        val z=complexLabel(item.getDouble("r"),item.getDouble("residual"))
        val gamma=complexLabel(item.getDouble("real"),item.getDouble("imag"))
        val swr=if(item.isNull("swr")) "∞ · 全反射" else labNumber(item.getDouble("swr"))
        Text("$z Ω\nΓ = $gamma · 驻波比 $swr")
    }
    if (change==null) return
    Adjust("负载电阻 R",r,"Ω",0f..150f,!busy){r=round(it)}
    Adjust("负载电抗 X",x,"Ω",-100f..100f,!busy){x=round(it)}
    Adjust("串联电抗 Xₛ",xs,"Ω",-100f..100f,!busy){xs=round(it)}
    TextButton(onClick={xs=-x},enabled=!busy){Text("令 Xₛ = −X")}
    if(r!=value.getDouble("r") || x!=value.getDouble("x") || xs!=value.getDouble("xs"))
        Text("图中仍为上次核对值",color=CalmMuted)
    Button(enabled=!busy,onClick={change(mapOf("r" to r,"x" to x,"xs" to xs))}) {Text("核对参数")}
}

@Composable
internal fun PulseBench(value: JSONObject, busy: Boolean, change: ((Map<String,Any?>)->Unit)?) {
    val start=value.getDouble("min_us")
    val end=value.getDouble("max_us")
    val speed=labNumber(value.getDouble("speed")/1e8)
    val raw=value.getJSONArray("samples")
    val initial=value.getDouble("position")
    var position by remember {mutableDoubleStateOf(initial)}
    var cursor by remember {mutableDoubleStateOf(0.0)}
    var marks by remember {mutableStateOf(if (value.has("emit"))
        listOf(value.getDouble("emit"),value.getDouble("echo")) else emptyList())}
    val mutable=change!=null && !busy && position==initial
    Text("模拟波形 · 波速 $speed × 10⁸ m/s\n图中断点位于 "+labNumber(initial)+" m。横轴为时间（μs），纵轴为相对幅度。")
    Canvas(Modifier.fillMaxWidth().height(135.dp).semantics {contentDescription="发射与回波波形"}
        .pointerInput(mutable,start,end){
            if (mutable) detectTapGestures { point ->
                cursor=pulseTime(point.x.toDouble()/size.width,start,end)
                marks=nextCursor(marks,cursor)
            }
        }) {
        fun x(t: Double)=((t-start)/(end-start)).toFloat()*size.width
        val base=size.height-6.dp.toPx()
        val wave=Path()
        repeat(7){i->
            val gx=x(i*.5)
            drawLine(gridColor,Offset(gx,0f),Offset(gx,base),1f)
        }
        repeat(raw.length()){ i ->
            val px=i.toFloat()*size.width/(raw.length()-1)
            val py=base*(1f-.9f*raw.getDouble(i).toFloat())
            if(i==0)wave.moveTo(px,py) else wave.lineTo(px,py)
        }
        drawPath(wave,CalmBlue,style=Stroke(2.dp.toPx()))
        marks.forEachIndexed { i,t ->
            drawLine(if(i==0) Color(0xFF168065) else priorColor,Offset(x(t),0f),Offset(x(t),base),2.dp.toPx())
        }
    }
    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        listOf("−0.2","0.6","1.4","2.2","3 μs").forEach { Text(it,style=MaterialTheme.typography.labelSmall) }
    }
    if (change!=null) {
        Adjust("断点位置",position,"m",1f..210f,!busy){position=round(it*2)/2;marks=emptyList()}
        if (position!=initial) {
            Button(onClick={change(mapOf("position" to position))},enabled=!busy){Text("移动断点")}
            return
        }
        Text("点选发射峰和回波峰，也可移动光标后分别标记。")
        Adjust("时间光标",cursor,"μs",start.toFloat()..end.toFloat(),!busy){cursor=round(it*100)/100}
        OutlinedButton(enabled=!busy,onClick={marks=nextCursor(marks,cursor)}) {
            Text(if(marks.size==1)"标回波" else "标发射")
        }
        val a=marks.getOrNull(0)?.let(::labNumber) ?: "—"
        val b=marks.getOrNull(1)?.let(::labNumber) ?: "—"
        Text("发射 $a · 回波 $b μs")
        Button(enabled=marks.size==2 && !busy,onClick={
            change(mapOf("position" to position,"emit" to marks[0],"echo" to marks[1]))
        }) {Text("重算距离")}
    }
    if(value.has("estimate")){
        val reading=labNumber(value.getDouble("estimate"))
        Text("上次估计 $reading m · "+if(value.getBoolean("on_peaks")) "标记在峰顶附近" else "标记偏离峰顶，请核对。")
    }
}

@Composable
internal fun Measurements(client:Client,path:String,course:String) {
    val scope=rememberCoroutineScope()
    var expanded by remember(path){mutableStateOf(false)}
    var files by remember(path){mutableStateOf(emptyList<JSONObject>())}
    var report by remember(path){mutableStateOf<JSONObject?>(null)}
    var busy by remember(path){mutableStateOf(false)}
    var failed by remember(path){mutableStateOf(false)}
    fun load(id:String?=null){
        if(busy)return
        busy=true
        failed=false
        report=null
        scope.launch {
            try {
                if(id==null){
                    files=(client.apiCall("files") as JSONArray).objects().filter {
                        it.optString("course_id")==course && it.getString("name").endsWith(".csv",true)
                    }
                } else report=(client.apiCall("$path/csv/$id") as JSONObject).getJSONObject("audit")
            }catch(e:CancellationException){throw e}
            catch(_:Exception){failed=true}
            finally{busy=false}
        }
    }
    TextButton(onClick={expanded=!expanded;if(expanded)load()}) {
        Text(if(expanded)"收起实测数据" else "另看实测数据 · 课程 CSV")
    }
    if (!expanded)return
    Text("实测文件按原始行序核对，不参加模拟判分。")
    if(busy)Text("正在核对…")
    if(failed)Text("文件已移走或暂时无法读取。",color=MaterialTheme.colorScheme.error)
    if(!busy && !failed && files.isEmpty())Text("请先在这门课上传 CSV。")
    files.forEach { f ->
        TextButton(onClick={load(f.getString("id"))},enabled=!busy){Text(f.getString("name"))}
    }
    report?.let { data ->
        listOf("observed","check").forEach { name ->
            data.optJSONArray(name)?.let { lines -> repeat(lines.length()){Text(lines.getString(it))} }
        }
        RawTable(data.getJSONObject("table"))
    }
}
