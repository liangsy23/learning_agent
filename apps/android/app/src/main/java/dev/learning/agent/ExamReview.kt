package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.BaselineShift
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject

// The result for an unanswered question can also be zero. Handwriting is an answer,
// even if the server still needs a human to review it.
internal fun examItemStatus(grade:JSONObject, missing:Boolean, timedOut:Boolean):String = when {
    missing -> if(timedOut)"超时未答" else "未作答"
    grade.optBoolean("pending") -> "待复核"
    grade.getInt("points")==grade.getInt("max_points") -> "正确"
    grade.getInt("points")>0 -> "部分得分"
    else -> "答错"
}

// Some imported papers use E_z and TE_10 in otherwise plain text. Do not
// modify the source paper, answer values, code, URLs or already typeset math.
private val examSymbol=Regex("""(?<![a-zA-Z0-9_./\\])((?:TE|TM|[a-zA-Zα-ωΑ-Ω]))([_^])(?:\{([A-Za-z0-9+\-]{1,8})\}|([a-zA-Z]|[0-9]{1,4}))(?![a-zA-Z0-9_])""")
private val protectedMath=Regex("""(?:\$\$[\s\S]*?\$\$|\$[^$\n]*\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|~~~[\s\S]*?~~~|```[\s\S]*?```|`[^`\n]*`|https?://\S+)""")

@Composable
internal fun ExamText(text:String,modifier:Modifier=Modifier) {
    if(!examSymbol.containsMatchIn(text)) {
        LearningText(text,modifier)
    } else if(text.contains('$') || text.contains('\\') || text.contains('\n') ||
            text.contains("**") || text.contains("https://") || text.contains("http://") || text.contains('`')) {
        // Retain the normal Markdown and KaTeX renderer when the paragraph uses both syntaxes.
        val formatted=remember(text) {
            val skip=protectedMath.findAll(text).map{it.range}.toList()
            examSymbol.replace(text) { match ->
                if(skip.any{match.range.first in it})match.value
                else "$"+match.value+"$"
            }
        }
        LearningText(formatted,modifier)
    } else {
        // A native span for simple options avoids a separate WebView per answer.
        val display=remember(text) { buildAnnotatedString {
            var offset=0
            examSymbol.findAll(text).forEach { match ->
                append(text.substring(offset,match.range.first))
                append(match.groupValues[1])
                val shift=if(match.groupValues[2]=="_")-.32f else .48f
                withStyle(SpanStyle(baselineShift=BaselineShift(shift),fontSize=0.76.em)) {
                    append(match.groupValues[3].ifEmpty { match.groupValues[4] })
                }
                offset=match.range.last+1
            }
            append(text.substring(offset))
        } }
        Text(display,modifier=modifier,fontSize=17.sp,lineHeight=28.sp)
    }
}

@Composable
internal fun ExamIndex(count:Int, index:Int, result:JSONObject?, missing:(Int)->Boolean, jump:(Int)->Unit) {
    if(count < 2) return
    val list = rememberLazyListState()
    LaunchedEffect(index) {
        if (list.layoutInfo.visibleItemsInfo.none { it.index==index && it.offset >= 0 &&
                    it.offset+it.size <= list.layoutInfo.viewportEndOffset }) list.scrollToItem((index-1).coerceAtLeast(0))
    }
    LazyRow(Modifier.fillMaxWidth(),state=list,contentPadding=PaddingValues(horizontal=16.dp),
        horizontalArrangement=Arrangement.spacedBy(6.dp)) {
        items(count) { i ->
            val mark = result?.getJSONArray("items")?.getJSONObject(i)
            val state = when {
                mark==null -> if(missing(i)) "未答" else "已答"
                else -> examItemStatus(mark,missing(i),false)
            }
            val color = when (state) {
                "正确" -> Color(0xFF15715A)
                "答错","部分得分","待复核" -> Color(0xFF9E521B)
                "已答" -> CalmBlue
                else -> CalmMuted
            }
            Surface(onClick={ jump(i) },shape=RoundedCornerShape(12.dp),
                color=color.copy(alpha=if(state=="未答"||state=="未作答") .05f else .1f),
                border=if(index==i) BorderStroke(1.5.dp,CalmBlue) else null,
                modifier=Modifier.size(44.dp).semantics { selected=(i==index);contentDescription="第 "+(i+1)+" 题，"+state }) {
                Box(contentAlignment=Alignment.Center) { Text((i+1).toString(),fontSize=15.sp,color=color) }
            }
        }
    }
}

@Composable
internal fun ExamAnswers(options:JSONArray, multiple:Boolean, value:String, editable:Boolean,
                         busy:Boolean, number:Int, update:(String)->Unit) {
    if (options.length()==0) {
        if(editable) OutlinedTextField(value,{update(it.take(12000))},modifier=Modifier.fillMaxWidth(),
            minLines=2, enabled=!busy, label={Text("第 $number 题答案")},shape=RoundedCornerShape(14.dp))
        return
    }
    val letters=value.split("、").filter{it.isNotBlank()}
    for (j in 0 until options.length()) {
        val letter=('A'+j).toString()
        val checked=letter in letters
        val choose={
            update(if(multiple) (if(checked) letters-letter else letters+letter).sorted().joinToString("、") else letter)
        }
        val target = if(editable&&!busy)Modifier.clickable(onClick=choose,role=if(multiple)Role.Checkbox else Role.RadioButton) else Modifier
        Surface(color=if(checked) Color(0xFFEDF3FF) else Color(0xFFF6F8FB),shape=RoundedCornerShape(14.dp)) {
            Row(Modifier.fillMaxWidth().then(target).heightIn(min=52.dp).padding(14.dp,10.dp)
                .semantics(mergeDescendants=true){selected=checked},verticalAlignment=Alignment.CenterVertically,
                horizontalArrangement=Arrangement.spacedBy(10.dp)){
                Text(letter,fontWeight=FontWeight.SemiBold,color=if(checked)CalmBlue else CalmMuted)
                ExamText(options.getString(j),Modifier.weight(1f))
                if(checked)CalmGlyph("check",Modifier.size(18.dp))
            }
        }
    }
}

@Composable
internal fun ExamGuidance(help:JSONObject?, busy:Boolean, use:(String)->Unit) {
    for(kind in listOf("hint","solution")){
        help?.optionalText(kind)?.let { text ->
            Text(if(kind=="hint") "提示" else "解答",fontSize=13.sp,color=CalmMuted)
            ExamText(text)
        }
    }
    if(help?.has("solution")!=true) {
        val hinted=help?.has("hint")==true
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(10.dp)){
            OutlinedButton(enabled=!busy,onClick={use(if(hinted)"solution" else "hint")}) {
                Text(if(hinted)"查看解答" else "给我一点提示")
            }
            Text(if(hinted)"这次练习已标记用过帮助" else "使用后会标记为受助练习",
                modifier=Modifier.weight(1f),fontSize=13.sp,color=CalmMuted)
        }
    }
}

@Composable
private fun AnswerBlock(name:String,body:String,correct:Boolean,modifier:Modifier) {
    Surface(modifier,shape=RoundedCornerShape(14.dp),color=if(correct)Color(0xFFECF8F4) else Color(0xFFF1F5FA)) {
        Column(Modifier.padding(14.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Text(name,fontSize=13.sp,color=CalmMuted)
            ExamText(body)
        }
    }
}

@Composable
internal fun ExamFeedback(answer:String, grade:JSONObject, origin:JSONObject?, busy:Boolean, making:Boolean,
                          open:(JSONObject)->Unit, ask:()->Unit, practice:()->Unit) {
    val correct=grade.optionalText("correct_answer")
    val title="你的作答"+when {
        answer=="未作答" -> ""
        grade.optBoolean("assisted") -> " · 用过帮助"
        else -> " · 独立作答"
    }
    if(correct!=null && correct.length<26 && answer.length<26) {
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp)) {
            AnswerBlock(title,answer,false,Modifier.weight(1f))
            AnswerBlock("参考答案",correct,true,Modifier.weight(1f))
        }
    }else{
        AnswerBlock(title,answer,false,Modifier.fillMaxWidth())
        if(correct!=null)AnswerBlock("参考答案",correct,true,Modifier.fillMaxWidth())
    }
    if(grade.optBoolean("pending"))Text("这一题还需要复核，分数暂定。",fontSize=14.sp,color=CalmMuted)
    val feedback=grade.getString("feedback")
    if(answer!="未作答" || feedback.trimEnd('。','.',' ')!="未作答") ExamText(feedback)
    origin?.let {
        val page=it.optInt("page")
        val label=if(page>0&&it.has("asset_id"))"回看课件第 $page 页" else "回看本题原页"
        Surface(onClick={open(it)},enabled=!busy,shape=RoundedCornerShape(12.dp),color=Color(0xFFF5F7FA)){
            Row(Modifier.fillMaxWidth().padding(14.dp),verticalAlignment=Alignment.CenterVertically,
                horizontalArrangement=Arrangement.spacedBy(10.dp)){
                CalmGlyph("book", Modifier.size(18.dp))
                Text(label,Modifier.weight(1f),fontSize=15.sp)
                Text("›",fontSize=19.sp,color=CalmMuted)
            }
        }
    }
    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp)){
        OutlinedButton(onClick=ask,enabled=!busy,modifier=Modifier.weight(1f),contentPadding=PaddingValues(8.dp)){
            Text("只问这一题")
        }
        FilledTonalButton(onClick=practice,enabled=!busy,modifier=Modifier.weight(1f),contentPadding=PaddingValues(8.dp)){
            Text(if(making)"正在出题…" else "再练一道")
        }
    }
    ExamDisclosure("解析与评分点") {
        grade.optionalText("explanation")?.let { ExamText(it) }
        grade.optJSONArray("criteria")?.objects()?.forEach {
            ExamText((if(it.optBoolean("earned"))"✓ " else "○ ")+it.optString("description")+" · "+it.optInt("points")+" 分")
        }
    }
}

@Composable
internal fun ExamDisclosure(title:String, content:@Composable ColumnScope.()->Unit){
    var expanded by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp)){
        Row(Modifier.fillMaxWidth().clickable{expanded=!expanded}.heightIn(min=46.dp),verticalAlignment=Alignment.CenterVertically) {
            Text(title,Modifier.weight(1f),fontSize=15.sp,fontWeight=FontWeight.Medium)
            Text(if(expanded)"收起" else "展开",fontSize=13.sp,color=CalmMuted)
        }
        if(expanded)content()
    }
}
