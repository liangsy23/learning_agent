package dev.learning.agent

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject

internal fun examPlan(topic:String):Pair<String,String>{
    val minutes=Regex("""(\d+)\s*(分钟|min)""",RegexOption.IGNORE_CASE).find(topic)?.groupValues?.get(1)?:"30"
    val digits=mapOf("一" to 1,"二" to 2,"两" to 2,"三" to 3,"四" to 4,"五" to 5,"六" to 6,
        "七" to 7,"八" to 8,"九" to 9,"十" to 10,"十一" to 11,"十二" to 12)
    fun number(text:String)=digits[text]?:text.toIntOrNull()
    val amount="""(\d+|十[一二]?|[一二两三四五六七八九])\s*(?:道|题)"""
    val type="(多选|单选|选择|判断|填空|计算|论述|简答|证明)"
    val subject=topic.replace(Regex("""第\s*$amount""")," ")
    val types=Regex(type).findAll(subject).map{it.value}.distinct().toList()
    val parts=Regex("""$amount\s*$type|${type}题?\s*$amount""").findAll(subject).mapNotNull{m->
        val which=m.groupValues[2].ifEmpty{m.groupValues[3]}
        number(m.groupValues[1].ifEmpty{m.groupValues[4]})?.let{which to it}
    }.toList()
    val mixed=parts.size>1 && types.all{kind->parts.any{it.first==kind}}
    val count=if(mixed)parts.sumOf{it.second} else Regex(amount).find(subject)?.let{number(it.groupValues[1])}
    val labels=if(mixed)parts.joinToString("、"){it.first+" "+it.second+" 题"} else types.joinToString("、")
    return minutes to ((count?.let{"$it 题"}?:"按时长组卷")+" · "+labels.ifBlank{"按内容选型"})
}

private fun decodeInk(data:JSONArray)=List(data.length()){i->
    val row=data.getJSONArray(i)
    List(row.length()){j->row.getJSONArray(j).let{Offset(it.getDouble(0).toFloat(),it.getDouble(1).toFloat())}}
}

@Composable
internal fun ExamWriting(client:Client,exam:String,data:JSONObject,editable:Boolean,pending:(Boolean)->Unit,changed:(JSONObject)->Unit){
    val id=data.getString("id")
    var expanded by remember(id){mutableStateOf(!editable&&data.getJSONArray("strokes").length()>0)}
    var list by remember(id){mutableStateOf(decodeInk(data.getJSONArray("strokes")))}
    var saved by remember(id){mutableStateOf(list)}
    var revision by remember(id){mutableIntStateOf(data.getInt("ink_revision"))}
    var drawing by remember(id){mutableStateOf(false)}
    var failure by remember(id){mutableStateOf("")}
    var retry by remember(id){mutableIntStateOf(0)}
    var conflict by remember(id){mutableStateOf(false)}
    var replace by remember(id){mutableStateOf(false)}
    var reload by remember(id){mutableIntStateOf(0)}
    val latest by rememberUpdatedState(changed)
    fun accept(remote:JSONObject){
        revision=remote.getInt("ink_revision")
        list=decodeInk(remote.getJSONArray("strokes"));saved=list
        failure="";conflict=false
    }
    LaunchedEffect(id,editable,data.optInt("ink_revision")){
        if(!editable || (!drawing && list==saved && data.optInt("ink_revision")>revision))accept(data)
    }
    LaunchedEffect(id,reload){
        if(reload==0 || !editable)return@LaunchedEffect
        try{
            val paper=client.workspace("exams/$exam") as JSONObject
            val remote=paper.getJSONArray("question_data").objects().first{it.getString("id")==id}
            accept(remote);latest(remote);retry++
        }catch(e:CancellationException){throw e}
        catch(_:Exception){failure="读取服务器手写稿失败，本机笔迹已保留。"}
    }
    // Keep a single in-flight write, even if a new stroke arrives during a save.
    LaunchedEffect(id,editable,retry){
        while(editable){
            delay(240)
            if(drawing||list==saved)continue
            val snapshot=list
            try{
                val body=JSONObject().put("revision",revision).put("strokes",JSONArray(snapshot.map{line->
                    JSONArray(line.map{point->JSONArray().put(point.x.toDouble()).put(point.y.toDouble())})
                }))
                val result=client.workspace("exams/$exam/questions/$id/ink","PUT",body) as JSONObject
                revision=result.getInt("ink_revision");saved=snapshot;latest(result);failure=""
            }catch(e:CancellationException){throw e}
            catch(e:Exception){
                conflict=e is ApiRequestRejected&&e.status==409
                failure=if(conflict)"本题手写稿已变化，请先核对另一端的笔迹。" else "手写稿还未同步。"
                break
            }
        }
    }
    val syncRequired = drawing || list != saved
    LaunchedEffect(id,syncRequired) { pending(syncRequired) }
    if(!editable&&list.isEmpty())return
    TextButton(onClick={expanded=!expanded}){Text("手写步骤 · "+list.size+" 笔"+if(list!=saved)"（待同步）" else "")}
    if(expanded){
        Canvas(Modifier.fillMaxWidth().aspectRatio(2.1f).semantics{contentDescription="本题手写纸"}.background(Color(0xfff3f7fc))
            .pointerInput(id,editable){
                if(!editable)return@pointerInput
                fun normalize(p:Offset)=Offset((p.x/size.width).coerceIn(0f,1f),(p.y/size.height).coerceIn(0f,1f))
                detectDragGestures(onDragStart={drawing=true;list=list+listOf(listOf(normalize(it)))},
                    onDragEnd={drawing=false},onDragCancel={drawing=false}){change,_->
                    change.consume()
                    if(list.isNotEmpty())list=list.dropLast(1)+listOf(list.last()+normalize(change.position))
                }
            }){
            fun pixel(p:Offset)=Offset(p.x*size.width,p.y*size.height)
            for(line in list)line.zipWithNext{a,b->drawLine(Color(0xff193352),pixel(a),pixel(b),size.width*.0038f)}
        }
        if(editable)TextButton(onClick={list=list.dropLast(1)},enabled=list.isNotEmpty()){Text("撤销一笔")}
        Text("手写稿与本题一起保存。文字作答自动评分，手写部分待复核。",color=CalmMuted)
    }
    if(editable&&failure.isNotEmpty()){
        Text(failure,color=MaterialTheme.colorScheme.error)
        if(conflict)TextButton(onClick={replace=true}){Text("读取服务器手写稿")}
        else TextButton(onClick={retry++}){Text("重试同步")}
    }
    if(editable&&replace)EdgePanel(onDismissRequest={replace=false},
        title={Text("用服务器笔迹替换本机手写稿？")},
        text={Text("只替换本题。本机尚未同步的改动将丢失。")},
        confirmButton={TextButton(onClick={replace=false;reload++}){Text("替换本题")}},
        dismissButton={TextButton(onClick={replace=false}){Text("取消")}})
}
