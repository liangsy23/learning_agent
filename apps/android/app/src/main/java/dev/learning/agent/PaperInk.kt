package dev.learning.agent

import android.content.Context
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.input.pointer.pointerInput
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs

internal data class PageMark(val color:String,val points:List<Offset>,val width:Float=.0036f){
    fun json()=JSONObject().put("tool","pen").put("color",color).put("width",width.toDouble())
        .put("points",JSONArray().apply {for(p in points)put(JSONArray().put(p.x.toDouble()).put(p.y.toDouble()))})
    fun contains(spot:Offset):Boolean {
        if(points.size==1)return (spot-points.first()).getDistance()<.02f
        return (1 until points.size).any { i->
            val start=points[i-1]
            val d=points[i]-start
            val step=spot-start
            val frac=((step.x*d.x+step.y*d.y)/(d.getDistanceSquared().coerceAtLeast(.000001f))).coerceIn(0f,1f)
            (step-d*frac).getDistance()<.015f
        }
    }
    companion object{
        fun read(o:JSONObject):PageMark {
            val pts=o.getJSONArray("points")
            return PageMark(o.getString("color"),List(pts.length()){index->
                val p=pts.getJSONArray(index)
                Offset(p.getDouble(0).toFloat(),p.getDouble(1).toFloat())
            },o.getDouble("width").toFloat())
        }
    }
}

// Local marks are keyed by the signed-in owner and exact PDF revision. The
// server receives only the question's page after the student presses Send.
internal class PaperInk(context:Context,owner:String,asset:String,revision:String){
    private val scope = java.security.MessageDigest.getInstance("SHA-256")
        .digest((owner + "\u0000" + asset).toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it) }
    private val prefs=context.getSharedPreferences("reading-marks-$scope",Context.MODE_PRIVATE)
    private val prefix=revision+"-"
    private val cache=mutableMapOf<Int,List<PageMark>>()
    private val history=mutableMapOf<Int,ArrayDeque<List<PageMark>>>()
    var version by mutableIntStateOf(0)
        private set
    var warning by mutableStateOf("")
        private set
    fun lines(page:Int):List<PageMark> {
        version
        return cache.getOrPut(page) {
            runCatching{JSONArray(prefs.getString(prefix+page,"[]")!!).objects().map(PageMark::read)}
                .getOrElse{warning="本页原有笔迹未能加载，暂时不能改写。";emptyList()}
        }
    }
    private fun persist(page:Int,marks:List<PageMark>) {
        cache[page]=marks
        prefs.edit().putString(prefix+page,JSONArray(marks.map{it.json()}).toString()).apply()
        version++
    }
    fun record(page:Int,points:List<Offset>,tool:String) {
        val old=lines(page)
        if(warning.startsWith("本页原有") || points.isEmpty())return
        val erase=tool=="erase"
        val path=points.filterIndexed{i,_->i%((points.size/2048)+1)==0||i==points.lastIndex}
        val next=if(erase)old.filterNot{mark->path.any(mark::contains)} else old+PageMark(tool,path)
        if(old==next)return
        if(next.size>600 || next.sumOf{it.points.size}>32000){
            warning="本页笔迹较多，请先擦除部分笔迹。"
            return
        }
        val undo=history.getOrPut(page){ArrayDeque()}
        undo.addLast(old)
        if(undo.size>32)undo.removeFirst()
        warning=""
        persist(page,next)
    }
    fun canUndo(page:Int):Boolean { version;return history[page]?.isNotEmpty()==true }
    fun undo(page:Int) { history[page]?.removeLastOrNull()?.let{warning="";persist(page,it)} }
    fun selection(region:PdfRegion):JSONObject {
        val strokes=lines(region.page)
        return region.selection().put("display_space",true).put("page_context",true).apply{
            if(strokes.isNotEmpty())put("ink",JSONArray(strokes.map(PageMark::json)))
        }
    }
}

internal fun Modifier.paperDrag(mode:String,page:Int,ink:PaperInk?,preview:(List<Offset>)->Unit) =
    if(mode.isBlank() || ink==null)this else pointerInput(mode,page,ink){
        awaitEachGesture {
            fun relative(at:Offset)=Offset((at.x/size.width).coerceIn(0f,1f),(at.y/size.height).coerceIn(0f,1f))
            val down=awaitFirstDown()
            down.consume()
            val points=mutableListOf(relative(down.position))
            var canceled=false
            try{
                while(true) {
                    val changes=awaitPointerEvent().changes
                    val active=changes.firstOrNull{it.id==down.id}
                    if(active==null || active.isConsumed || changes.count{it.pressed}>1){canceled=true;break}
                    active.consume()
                    val p=relative(active.position)
                    if((p-points.last()).getDistance()>.0008f)points.add(p)
                    if(!active.pressed)break
                    preview(points.toList())
                }
                if(!canceled)ink.record(page,points,mode)
            }finally{preview(emptyList())}
        }
    }

internal fun DrawScope.paintInk(lines:List<PageMark>,tool:String,preview:List<Offset>){
    fun scaled(point:Offset)=Offset(point.x*size.width,point.y*size.height)
    fun stroke(line:PageMark){
        val w=(line.width*size.width).coerceAtLeast(1.5f)
        val color=Color(android.graphics.Color.parseColor(line.color))
        if(line.points.size==1)drawCircle(color,w/2,scaled(line.points[0]))
        for(i in 1 until line.points.size)drawLine(color,scaled(line.points[i-1]),scaled(line.points[i]),w,cap=StrokeCap.Round)
    }
    for(line in lines)stroke(line)
    if(preview.isNotEmpty()&&tool.isNotBlank()){
        if(tool=="erase")drawCircle(Color(0x664575BD),size.width*.016f,scaled(preview.last()))
        else stroke(PageMark(tool,preview))
    }
}
