package dev.learning.agent

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private val titleInk=Color(0xff142a4a)
private val noticeBlue=Color(0xff2554b2)

@Composable
private fun Options(label:String="更多操作",items:List<Pair<String,()->Unit>>){
    if(items.isEmpty())return
    var menu by remember {mutableStateOf(false)}
    Box {
        CalmIcon("more",label){menu=true}
        DropdownMenu(expanded=menu,onDismissRequest={menu=false},containerColor=Color.White){
            items.forEach{(name,action)->
                DropdownMenuItem(text={Text(name)},onClick={menu=false;action()})
            }
        }
    }
}

@Composable
private fun ReplaySources(item:JSONObject,read:(JSONObject)->Unit){
    Text(if(item.optString("action")=="exam")"考试安排 · 点时间听前后原话" else "作业要求 · 点时间听前后原话",
        color=CalmMuted,fontSize=13.sp,modifier=Modifier.padding(top=12.dp))
    item.optJSONArray("anchors")?.objects()?.forEach { src ->
        Surface(onClick={read(src)},shape=RoundedCornerShape(11.dp),color=Color(0xeeffffff),
            modifier=Modifier.fillMaxWidth().padding(top=7.dp)){
            Row(modifier=Modifier.padding(horizontal=12.dp,vertical=11.dp),horizontalArrangement=Arrangement.spacedBy(10.dp)) {
                Text("▶ "+recordingClock(src.optLong("start_ms")),fontSize=13.sp,color=noticeBlue,lineHeight=20.sp)
                Text(src.optString("quote"),fontSize=14.sp,lineHeight=21.sp,color=titleInk)
            }
        }
    }
}

@Composable
internal fun NoticeHistory(card:JSONObject,read:(JSONObject)->Unit,act:(JSONObject,String)->Unit) {
    val state=card.getString("status")
    val status=when(state){"unconfirmed"->"未确认";"passed"->"已过期";"later"->"稍后";"ignored"->"已收起";else->"已完成"}
    var expanded by rememberSaveable {mutableStateOf(false)}
    Column(Modifier.padding(vertical=9.dp).fillMaxWidth()){
        Row(verticalAlignment=Alignment.CenterVertically){
            Column(Modifier.weight(1f)) {
                Text(card.optString("course")+" · "+card.getString("title"),fontWeight=FontWeight.Medium,fontSize=15.sp)
                Text(card.getString("reason")+" · "+status,color=CalmMuted,fontSize=13.sp)
            }
            TextButton(onClick={expanded=!expanded}){Text(if(expanded)"收起" else "原话")}
            if(state!="passed"){
                TextButton(onClick={act(card,if(state=="unconfirmed")"done" else "active")}){
                    Text(if(state=="unconfirmed")"已交作业" else "撤销")
                }
            }
        }
        if(expanded)ReplaySources(card,read)
    }
}

internal data class NoticeReminder(
    val status:String,
    val detail:String="",
    val action:String="",
    val open:(()->Unit)?=null,
    val exists:Boolean=false,
)

@Composable
private fun ReminderLine(reminder:NoticeReminder, exam:Boolean=false) {
    val action=reminder.open
    val enabled=action!=null
    Row(Modifier.fillMaxWidth().padding(top=6.dp)
        .clip(RoundedCornerShape(11.dp)).background(Color.White)
        .clickable(enabled=enabled, onClickLabel=reminder.action.ifBlank {null}) { action?.invoke() }
        .heightIn(min=48.dp).padding(horizontal=12.dp,vertical=9.dp), verticalAlignment=Alignment.CenterVertically,
        horizontalArrangement=Arrangement.spacedBy(9.dp)) {
        CompositionLocalProvider(LocalContentColor provides noticeBlue){CalmGlyph("bell",Modifier.size(17.dp))}
        Column(Modifier.weight(1f)) {
            Text((if(exam)"考试 · " else "")+reminder.status,color=titleInk,fontSize=14.sp,
                lineHeight=20.sp,fontWeight=FontWeight.Medium)
            if(reminder.detail.isNotBlank())Text(reminder.detail,color=Color(0xff895221),fontSize=13.sp,lineHeight=19.sp)
        }
        if(enabled)Text(reminder.action,color=noticeBlue,fontSize=14.sp)
    }
}

@Composable
internal fun FollowDate(items:List<JSONObject>,read:(JSONObject)->Unit,reminder:(String)->NoticeReminder,act:(JSONObject,String)->Unit) {
    val item=items.first()
    val day=item.getString("day").split("-")
    val month=day[1].toInt()
    val num=day[2].toInt()
    val date="$month 月 $num 日"
    val remaining=item.optInt("days")
    val work=items.firstOrNull{it.optString("action")=="homework"}
    val test=items.firstOrNull{it.optString("action")=="exam"}
    val title=item.optString("course")+if(test!=null)"考试" else ""
    val task=date+if(work?.optBoolean("early")==true)"前交作业" else "交作业"
    val examReminder=if(test!=null && work!=null)reminder(title) else null
    val mainReminder=reminder(if(work!=null)item.optString("course")+" · "+task else title)
    val time=test?.optString("reason")?.substringAfter("日")?.trim()?.takeIf{it.contains("–")}
    var expanded by rememberSaveable(item.getString("day"),title){mutableStateOf("")}
    Column(Modifier.fillMaxWidth().padding(bottom=12.dp).background(Color(0xffeff4ff),RoundedCornerShape(19.dp)).padding(16.dp)){
        Row(verticalAlignment=Alignment.CenterVertically) {
            Column(Modifier.width(50.dp).clip(RoundedCornerShape(10.dp)).background(Color.White),
                horizontalAlignment=Alignment.CenterHorizontally){
                Box(Modifier.fillMaxWidth().background(Color(0xff275ac1)).padding(vertical=2.dp),
                    contentAlignment=Alignment.Center){Text("$month 月",color=Color.White,fontSize=12.sp)}
                Text(num.toString(),color=titleInk,fontSize=21.sp,fontWeight=FontWeight.SemiBold,
                    modifier=Modifier.padding(vertical=3.dp))
            }
            Column(Modifier.weight(1f).padding(start=12.dp)) {
                val dateHint=when{remaining>1->"还有 $remaining 天";remaining==1->"明天";remaining==0->"今天";else->"待确认"}
                Row(Modifier.fillMaxWidth().then(if(test==null)Modifier else Modifier
                    .semantics{contentDescription="回听考试安排"}
                    .clickable{expanded=if(expanded=="exam")"" else "exam"}).heightIn(min=30.dp),
                    verticalAlignment=Alignment.CenterVertically){
                    Text(dateHint,color=noticeBlue,fontSize=13.sp)
                    if(test!=null) {
                        Text("　"+(time?:"考试原话")+" ",fontSize=13.sp,color=noticeBlue)
                        CompositionLocalProvider(LocalContentColor provides noticeBlue){CalmGlyph("audio",Modifier.size(16.dp))}
                    }
                }
                Text(title,fontSize=17.sp,lineHeight=24.sp,fontWeight=FontWeight.SemiBold,color=titleInk)
            }
            Options("安排选项",buildList{
                if(test!=null)add("收起考试" to {act(test,"ignored")})
                if(work!=null)add("收起作业" to {act(work,"ignored")})
                if(examReminder!=null && !examReminder.exists)
                    examReminder.open?.let { click -> add("设置考试提醒" to click) }
            })
        }
        if(examReminder?.exists==true) ReminderLine(examReminder,exam=true)
        if(work!=null) {
            HorizontalDivider(Modifier.padding(top=16.dp,bottom=6.dp),color=Color(0xffd5e1f8))
            Row(Modifier.fillMaxWidth().semantics{contentDescription="已交作业"}.clickable{act(work,"done")}.heightIn(min=42.dp),
                verticalAlignment=Alignment.CenterVertically){
                androidx.compose.foundation.Canvas(Modifier.size(18.dp)){
                    drawCircle(Color(0xff7793b7),radius=size.minDimension*.45f,
                        style=androidx.compose.ui.graphics.drawscope.Stroke(1.3.dp.toPx()))
                }
                Text(if(remaining<=0)"作业交了吗？" else task,Modifier.padding(start=8.dp),fontWeight=FontWeight.Medium,
                    color=titleInk,fontSize=16.sp)
            }
            val reason=buildString {
                if(remaining<=0)append(task+"。已交的话，点圆圈确认。")
                if(work.optBoolean("early")&&work.optJSONArray("anchors")?.length()==2)append("老师先提到 $date，随后补充要提前交。")
                append(if(work.optString("reason").contains("几点"))"没有说明具体几点。" else work.optString("reason"))
            }
            Text(reason,color=Color(0xff536782),fontSize=14.sp,lineHeight=22.sp,modifier=Modifier.padding(start=26.dp))
        }
        if(work!=null)TextButton(onClick={expanded=if(expanded=="homework")"" else "homework"},
            modifier=Modifier.padding(start=15.dp),colors=ButtonDefaults.textButtonColors(contentColor=noticeBlue)){
            CalmGlyph("audio",Modifier.size(16.dp))
            Text(when {
                expanded=="homework" -> " 收起原话 "
                work.optJSONArray("anchors")?.length()==2 -> " 两段原话 "
                else -> " 课堂原话 "
            },fontSize=14.sp)
            CalmGlyph(if(expanded=="homework")"up" else "chevron-down",Modifier.size(14.dp))
        }
        ReminderLine(mainReminder)
        items.firstOrNull{it.optString("action")==expanded}?.let{ReplaySources(it,read)}
    }
}

@Composable
internal fun FollowEntry(card:JSONObject,read:(JSONObject)->Unit,ask:(JSONObject)->Unit,saved:Boolean,act:(JSONObject,String)->Unit) {
    val question=card.getString("kind")=="question"
    val source=card.optJSONObject("mark")?:card.optJSONObject("source")
    val status=card.getString("status")
    val old=status!="active"
    val title=card.getString("title")
    val target=if(question)source else JSONObject().put("note_id",card.getString("note_id")).put("course_id",card.optString("course_id"))
    val action={read(target!!)}
    val state=when(status){
        "later"->"稍后";"done"->"已处理";"ignored"->"已收起";"quiet"->"暂时收起";"filed"->"已归档";else->null
    }
    val info=if(question)listOfNotNull(source?.optionalText("course"),"课堂标记 "+recordingClock(target!!.optLong("start_ms")),state,
        if(saved)"已存入笔记" else null).joinToString(" · ") else listOfNotNull("已存入课程笔记",state).joinToString(" · ")
    Row(Modifier.fillMaxWidth().padding(vertical=10.dp),verticalAlignment=Alignment.CenterVertically) {
        Box(Modifier.size(36.dp).background(if(question)Color(0xffedf3ff) else Color(0xffe3f6f1),RoundedCornerShape(11.dp)),
            contentAlignment=Alignment.Center){
            CompositionLocalProvider(LocalContentColor provides if(question)CalmBlue else Color(0xff167960)){
                CalmGlyph(if(question)"audio" else "edit",Modifier.size(19.dp))
            }
        }
        Column(Modifier.weight(1f).clickable(onClick=action).padding(horizontal=11.dp,vertical=5.dp)){
            Text(title,color=titleInk,fontWeight=FontWeight.Medium,fontSize=15.sp,lineHeight=22.sp)
            Text(info,color=CalmMuted,fontSize=13.sp,lineHeight=20.sp)
        }
        TextButton(onClick=action,contentPadding=PaddingValues(horizontal=3.dp),colors=ButtonDefaults.textButtonColors(contentColor=CalmMuted)){
            Text(if(question)"回听" else "看笔记",fontSize=13.sp)
        }
        Options("更多跟进操作",buildList{
            if(question){
                add("继续提问" to {ask(source!!)})
                card.optJSONObject("related")?.let{related->add("听后面的讲解" to {read(related)})}
                if(!saved)add("存为笔记" to {act(card,"note")})
                if(!old||status=="quiet")add("已听懂" to {act(card,"done")})
            }
            if(old)add("重新跟进" to {act(card,"active")})
            else{
                add("明天再看" to {act(card,"later")})
                add("收起" to {act(card,"ignored")})
            }
        })
    }
}
