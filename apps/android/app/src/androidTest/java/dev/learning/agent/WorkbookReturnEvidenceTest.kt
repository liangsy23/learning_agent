package dev.learning.agent

import android.media.AudioManager
import android.os.Bundle
import android.os.SystemClock
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.json.JSONArray
import org.json.JSONObject
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicInteger

/** Portrait phone, local QA profile. Use the real workbook, navigation and reader. */
class WorkbookReturnEvidenceTest {
    companion object {
        private const val ORIGIN = "http://127.0.0.1:17613"
        @BeforeClass @JvmStatic fun requireIsolatedProfile() {
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            val args = InstrumentationRegistry.getArguments()
            require(context.packageName == "dev.learning.agent.alanqa13")
            require(args.getString("origin")?.trimEnd('/') == ORIGIN)
            val name = requireNotNull(args.getString("account"))
            require(name.startsWith("qa-") && name.length > 3)
            Classes(context).rememberedSession()?.let { require(it.origin == ORIGIN && it.account == name) }
        }
    }

    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui = CurrentUi(screen)
    private val bookId = "qa-" + UUID.randomUUID()
    private val audioId = UUID.randomUUID().toString()
    private lateinit var pdf:String
    private val examId = UUID.randomUUID().toString()
    private val topic = "底栏验收卷"
    private val revision = AtomicInteger()
    private fun report(message:String) {
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply { putString("stream","\n$message\n") })
    }

    // Silent PCM lets MediaPlayer really progress and seek without microphone access.
    private fun writeAudio(file:File) {
        val size=30*32000
        val header=ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
            .put("RIFF".toByteArray()).putInt(size+36).put("WAVEfmt ".toByteArray())
            .putInt(16).putShort(1).putShort(1).putInt(16000).putInt(32000).putShort(2).putShort(16)
            .put("data".toByteArray()).putInt(size)
        file.outputStream().use { it.write(header.array());it.write(ByteArray(size)) }
    }

    private fun recordings():JSONArray {
        val segments=JSONArray()
        val evidence=JSONArray()
        for(i in 0..1) {
            segments.put(JSONObject().put("text","验收句$i").put("start_ms",if(i==0) 1200 else 5200)
                .put("end_ms",if(i==0) 5200 else 30000))
            evidence.put(JSONObject().put("material_id",pdf).put("page",5+i).put("segment",i)
                .put("link_id",UUID.nameUUIDFromBytes("$audioId-$i".toByteArray()).toString()))
        }
        return JSONArray().put(JSONObject().put("id",audioId).put("size",960044).put("received",960044)
            .put("segments",segments).put("evidence",evidence))
    }

    private fun fixture(chain:Interceptor.Chain):Response {
        val req = chain.request()
        val path = req.url.encodedPath
        val value = when {
            path=="/api/workbook/books/$bookId" -> JSONObject().put("revision",revision.incrementAndGet())
            path=="/api/classroom/recordings" && req.method=="GET" -> recordings()
            path=="/api/workspace/reading-state" && req.method=="PUT" -> {
                val buffer=okio.Buffer()
                requireNotNull(req.body).writeTo(buffer)
                if (JSONObject(buffer.readUtf8()).getJSONObject("source").optString("asset_id")!=pdf)
                    return chain.proceed(req)
                JSONObject()
            }
            path=="/api/workspace/exams" || path=="/api/workspace/exams/$examId" -> {
                val now = System.currentTimeMillis()/1000
                val exam = JSONObject().put("id",examId).put("topic",topic).put("minutes",30)
                    .put("started_at",now).put("ends_at",now+1800).put("server_now",now)
                    .put("revision",0).put("state","active").put("answers",JSONArray().put(""))
                    .put("questions",JSONArray().put(JSONObject().put("prompt","写出反射系数").put("points",2)))
                if (path.endsWith(examId)) exam else JSONArray().put(exam)
            }
            else -> return chain.proceed(req)
        }
        return Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(200).message("fixture")
            .body(value.toString().toResponseBody("application/json".toMediaType())).build()
    }

    private fun find(view:View):WebView? {
        if(view is WebView && view.tag=="alan-workbook") return view
        if(view is ViewGroup) for(i in 0 until view.childCount) find(view.getChildAt(i))?.let { return it }
        return null
    }
    private fun web() = find(screen.activity.window.decorView)
    private fun js(code:String):String? {
        val done = CountDownLatch(1)
        var result:String? = null
        screen.runOnUiThread {
            val view=web()
            if(view==null) done.countDown() else view.evaluateJavascript(code) { result=it;done.countDown() }
        }
        screen.waitUntil(10_000) { done.count==0L }
        return result
    }
    private fun ready(expr:String) {
        screen.waitUntil(20_000) { js("Boolean($expr)")=="true" }
    }
    private fun tap(selector:String) {
        ready("document.querySelector('$selector')?.offsetWidth")
        js("setTimeout(()=>document.querySelector('$selector').click(),0)")
    }
    private fun navigation(visible:Boolean) {
        val labels = listOf("对话","学习","作业本","跟进")
        val expected = if (visible) 1 else 0
        screen.waitUntil(8_000) {
            labels.all { screen.onAllNodes(hasText(it) and hasClickAction()).fetchSemanticsNodes().size==expected }
        }
        if (visible) labels.forEach { screen.onNode(hasText(it) and hasClickAction()).assertIsDisplayed() }
    }

    private fun systemBack() {
        InstrumentationRegistry.getInstrumentation().sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        screen.waitForIdle()
    }

    private fun audioAndBack() {
        val audio=requireNotNull(screen.activity.getSystemService(AudioManager::class.java))
        check(!audio.isMusicActive) { "QA device already has media playing" }
        js("""(()=>{
            const el=document.querySelector('#right'),r=el.getBoundingClientRect(),capture=el.setPointerCapture;
            try{
              el.setPointerCapture=()=>{};
              for(const [type,d,p] of [['pointerdown',0,.2],['pointermove',25,.7],['pointerup',30,0]])
                el.dispatchEvent(new PointerEvent(type,{pointerType:'pen',pointerId:20,
                    clientX:r.x+r.width/2+d,clientY:r.y+r.height/2+d,pressure:p,button:0}))
            }finally{el.setPointerCapture=capture}
        })()""")
        ready("page().strokes.length===1 && page().strokes[0].points[0][2]===.2")
        val snapshot="JSON.stringify([book.id,page().id,page().strokes])"
        val original=requireNotNull(js(snapshot))
        tap("#bookSources button")
        ready("Array.from(document.querySelector('#docSource')?.options||[]).some(o=>o.text.startsWith('原声'))")
        js("""(()=>{
            const menu=document.querySelector('#docSource');
            menu.value=Array.from(menu.options).find(o=>o.text.startsWith('原声')).value;
            menu.dispatchEvent(new Event('change'));document.querySelector('#segmentPoint').value='0'
        })()""")
        tap("#bindSource")
        ready("book.sources?.[0]?.recording_id==='$audioId' && book.sources[0].start_ms===1200 && document.querySelector('#save span').textContent==='已同步'")
        tap("#linked button")
        ui.waitText("课堂原声 · 00:01")
        fun target(page:Int)=hasText(" · 第 $page 页",substring=true) and hasClickAction()
        screen.waitUntil(8_000) {
            audio.isMusicActive && screen.onAllNodes(target(5)).fetchSemanticsNodes().isNotEmpty()
        }
        screen.waitUntil(8_000) { screen.onAllNodes(target(6)).fetchSemanticsNodes().isNotEmpty() }
        screen.onNodeWithText("暂停").assertIsDisplayed()
        val before=screen.onNode(hasText(" / 00:30",substring=true)).fetchSemanticsNode()
            .config[SemanticsProperties.Text].first().text.substringBefore(" / ").substringAfter(':').toInt()
        screen.onNode(target(6)).performSemanticsAction(SemanticsActions.OnClick)
        ui.waitText("6 / 19")
        navigation(false)
        screen.waitUntil(5_000) { !audio.isMusicActive }
        systemBack()
        ui.waitText("课堂原声 · 00:01")
        screen.onNodeWithText("播放").assertIsDisplayed()
        val resumed=(before..before+1).map { "00:"+it.toString().padStart(2,'0') }.single {
            screen.onAllNodesWithText(it).fetchSemanticsNodes().isNotEmpty()
        }
        check(before>=5)
        repeat(6) {
            SystemClock.sleep(220)
            check(!audio.isMusicActive)
            screen.onNodeWithText(resumed).assertIsDisplayed()
            screen.onNodeWithText("暂停").assertDoesNotExist()
        }
        systemBack()
        screen.waitUntil(8_000) { screen.onAllNodesWithText("课堂原声 · 00:01").fetchSemanticsNodes().isEmpty() }
        ready("!AlanHub.visible() && book.id==='$bookId' && document.querySelector('#modal').hidden && document.querySelector('#right').offsetWidth")
        check(js(snapshot)==original)
        check(!audio.isMusicActive)
        navigation(false)
        report("N31 page 5 -> 6, opened at "+before+"s, returned paused at $resumed, audio inactive, second Back preserved page and stroke")
    }

    private fun write() {
        val height = screen.runOnIdle { requireNotNull(web()).height }
        js("""(async()=>{
            const fresh=blank('验收稿');fresh.id='$bookId';
            window.qaReturn={current:await cache.read('prefs','current'),workspace:await cache.read('prefs','workspace'),paper:fresh.pages[0].id};
            await AlanHub.openWork(fresh.id,null,null,fresh)
        })()""")
        ready("!AlanHub.visible()&&!AlanHub.switching&&book.id==='$bookId'")
        navigation(false)
        screen.waitUntil(8_000) {
            screen.runOnUiThread { web()?.let { it.height >= height+50*it.resources.displayMetrics.density } == true }
        }
        report("N08 shelf height=$height, writer height="+screen.runOnIdle { web()?.height }+", four tabs hidden")
        tap("#assignmentTitle")
        ready("document.querySelector('#taskText')")
        js("""(()=>{
            document.querySelector('#taskNo').value='第8题';
            document.querySelector('#taskText').value='原负载50 Ω，求反射。'.repeat(180);
            document.querySelector('#taskChange').value='改为75 Ω'
        })()""")
        tap("#submit")
        ready("book.assignment?.question.length>1000 && document.querySelector('#modal').hidden")
        tap("#assignmentTitle")
        ready("document.querySelector('#taskText')?.value.length>1000 && document.querySelector('#taskText').scrollHeight>document.querySelector('#taskText').clientHeight")
        tap("#cancel")
        ready("document.querySelector('#modal').hidden")
        val fixed = """(()=>{
            const el=document.querySelector('#assignmentTitle'),r=el.getBoundingClientRect();
            const range=document.createRange();range.selectNodeContents(el);
            return el.textContent==='第8题 · 改为75 Ω'&&r.left>=0&&r.top>=0&&r.bottom<=innerHeight&&
              range.getBoundingClientRect().right<=r.right+1&&el.scrollWidth<=el.clientWidth+1&&
              document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('button')===el
        })()"""
        check(js(fixed)=="true") { "Collapsed title clipped or covered" }
        js("""(()=>{
            const el=document.querySelector('#right'),r=el.getBoundingClientRect();
            window.qaReturn.top=document.querySelector('#assignmentTitle').getBoundingClientRect().top;
            for(const [ctrlKey,deltaY] of [[true,-550],[false,112]])
                el.dispatchEvent(new WheelEvent('wheel',{ctrlKey,deltaY,clientX:r.left+r.width/2,clientY:r.top+r.height/2,cancelable:true}))
        })()""")
        ready("right.zoom>1 && Math.abs(right.y)>1")
        check(js(fixed+" && Math.abs(document.querySelector('#assignmentTitle').getBoundingClientRect().top-qaReturn.top)<1")=="true")
        report("M22 long question reopened and collapsed, number and change visible after zoom and scroll")
    }

    private fun cleanup() {
        js("""(async()=>{
            const t=window.qaReturn;
            if(t){
                await cache.write('books','$bookId',true);await cache.write('notes',t.paper,true);
                await cache.write('prefs','sync:$bookId',true);
                for(const k of ['current','workspace'])await cache.write('prefs',t[k]||k,!t[k]);
                localStorage.removeItem(['alan.view',scopeId,'$bookId',t.paper].join(':'));
                books=books.filter(b=>b.id!=='$bookId')
            }
            window.qaRemoved=true
        })()""")
        ready("window.qaRemoved")
    }

    @Test fun writeLongQuestionReturnFromAudioAndOpenExam() {
        ui.login(InstrumentationRegistry.getArguments())
        ui.chat()
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        screen.waitUntil(20_000) { client.chatLoaded && !client.restoring }
        pdf=runBlocking { (client.apiCall("files") as JSONArray).objects()
            .single { it.optString("name")=="QA15-reflection.pdf" }.getString("id") }
        val root=Classes(screen.activity.applicationContext).directory(client.workbookOwner)
        val audioFile=File(root,"draft_$audioId.wav")
        val old = listOf("http","workspaceHttp","uploadHttp").associate { name ->
            val field=Client::class.java.getDeclaredField(name+"\$delegate").apply { isAccessible=true }
            field to (field.get(client) as Lazy<*>).also { it.value }
        }
        check(audioFile.createNewFile())
        try {
            writeAudio(audioFile)
            check(RecordingStore(root).original(audioId)==audioFile)
            old.forEach { (field,holder) ->
                val http=(holder.value as OkHttpClient).newBuilder().addInterceptor { fixture(it) }.build()
                field.set(client,lazyOf(http))
            }
            ui.click("作业本")
            ready("window.Assignment?.initialized && !AlanHub.switching")
            if(js("AlanHub.visible()")=="false") tap("#books")
            ready("AlanHub.visible()&&!AlanHub.switching&&document.querySelector('[data-sh=new]')?.offsetWidth")
            navigation(true)
            try {
                write()
                audioAndBack()
                tap("#books")
                ready("AlanHub.visible()&&!AlanHub.switching&&document.querySelector('.sh-link')?.offsetWidth")
                navigation(true)
            } finally {
                cleanup()
            }
            js("setTimeout(()=>Array.from(document.querySelectorAll('.sh-link')).find(b=>b.textContent==='模拟考试').click(),0)")
            ui.waitText("自测记录")
            ui.click(topic)
            ui.waitText("剩余 ")
            ui.waitText("第 1 题答案")
            navigation(false)
            ui.back()
            ui.waitText("自测记录")
            ui.back()
            navigation(true)
            report("N08 exam detail hid all tabs, workbook shelf restored all four")
        } finally {
            old.forEach { (field,holder) -> field.set(client,holder) }
            check(audioFile.delete())
        }
    }
}
