package dev.learning.agent

import android.graphics.Bitmap
import android.graphics.Color as AndroidColor
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import org.json.JSONArray
import org.json.JSONObject
import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.interaction.collectIsDraggedAsState
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

private class PdfSession private constructor(
    private val renderer: PdfRenderer,
    val pageCount: Int,
    val initialRatio: Float,
) {
    companion object {
        // Opening all pages up front makes a single damaged page break the
        // entire book. Look up only the requested page before first paint.
        fun open(file: java.io.File, page: Int): PdfSession {
            val fd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            val renderer = try { PdfRenderer(fd) } catch (e: Exception) { fd.close(); throw e }
            try {
                val count = renderer.pageCount
                val ratio = if (count == 0) 1f else runCatching {
                    renderer.openPage((page - 1).coerceIn(0, count - 1)).use { p ->
                        p.width.toFloat() / maxOf(1, p.height)
                    }
                }.getOrDefault(1f)
                return PdfSession(renderer, count, ratio)
            } catch (e: Exception) {
                renderer.close()
                throw e
            }
        }
    }

    private val mutex = Mutex()
    private var closed = false
    private val cache = object : LruCache<Int, Bitmap>(24 * 1024 * 1024) {
        override fun sizeOf(key: Int, value: Bitmap) = value.allocationByteCount
    }

    fun cached(index: Int): Bitmap? = cache.get(index)

    suspend fun renderPage(index: Int, targetWidth: Int): Bitmap? = withContext(Dispatchers.IO) {
        mutex.withLock {
            if (closed || index !in 0 until pageCount) return@withLock null
            cache.get(index)?.let { return@withLock it }
            try {
                renderer.openPage(index).use { page ->
                    val scale = minOf(targetWidth.coerceIn(720, 1440) / maxOf(1, page.width).toFloat(), 2400f / maxOf(1, page.height))
                    val bmp = Bitmap.createBitmap(maxOf(1, (page.width * scale).toInt()),
                        maxOf(1, (page.height * scale).toInt()), Bitmap.Config.ARGB_8888)
                    bmp.eraseColor(AndroidColor.WHITE)
                    page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    cache.put(index, bmp)
                    bmp
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                android.util.Log.w("AlanPdf", "Page render failed (${e.javaClass.simpleName})")
                null
            }
        }
    }

    suspend fun close() = withContext(Dispatchers.IO + kotlinx.coroutines.NonCancellable) {
        mutex.withLock {
            if (!closed) {
                closed = true
                cache.evictAll()
                renderer.close()
            }
        }
    }
}

internal data class PdfRegion(val page: Int, val x: Float, val y: Float, val w: Float, val h: Float) {
    fun selection() = JSONObject().put("kind","region").put("rects",
        JSONArray().put(JSONArray().put(x.toDouble()).put(y.toDouble()).put(w.toDouble()).put(h.toDouble())))

    companion object {
        fun from(snapshot: JSONObject?): PdfRegion? {
            val rect = snapshot?.optJSONObject("selection")?.optJSONArray("rects")?.optJSONArray(0) ?: return null
            val (x,y,w,h)=List(4){rect.getDouble(it).toFloat()}
            val page=snapshot.optJSONObject("target")?.optInt("page") ?: snapshot.optInt("page",1)
            return when(snapshot.optInt("rotation")){
                90->PdfRegion(page,1f-y-h,x,h,w)
                180->PdfRegion(page,1f-x-w,1f-y-h,w,h)
                270->PdfRegion(page,y,1f-x-w,h,w)
                else->PdfRegion(page,x,y,w,h)
            }
        }
    }
}

internal data class PdfViewport(val index:Int, val scroll:Int, val scale:Float, val offset:Offset) {
    fun json()=JSONObject().put("index",index).put("scroll",scroll).put("scale",scale.toDouble())
        .put("x",offset.x.toDouble()).put("y",offset.y.toDouble())

    companion object {
        fun restore(saved:JSONObject?,target:Int,pages:Int)=PdfViewport(
            (saved?.optInt("index",target) ?: target).coerceIn(0,pages-1),
            (saved?.optInt("scroll",0) ?: 0).coerceAtLeast(0),
            (saved?.optDouble("scale",1.0)?.toFloat() ?: 1f).coerceIn(1f,3.5f),
            Offset(saved?.optDouble("x",0.0)?.toFloat() ?: 0f,saved?.optDouble("y",0.0)?.toFloat() ?: 0f)
        )
    }
}

@Composable
internal fun ContinuousPdfView(
    client: Client,
    assetId: String,
    initialPage: Int,
    jumpRequest: Pair<Int, Int>?,
    onPageChanged: (page: Int, rendered: Boolean) -> Unit,
    onTotalPages: (Int) -> Unit,
    modifier: Modifier = Modifier,
    selecting: Boolean = false,
    region: PdfRegion? = null,
    paper: PaperInk? = null,
    pen: String = "",
    onSelect: (PdfRegion) -> Unit = {},
    onRevision: (String?) -> Unit = {},
    highlights: List<JSONObject> = emptyList(),
    resumeViewport: JSONObject? = null,
    onViewport: (JSONObject) -> Unit = {},
) {
    var session by remember(assetId) { mutableStateOf<PdfSession?>(null) }
    var loading by remember(assetId) { mutableStateOf(true) }
    var error by remember(assetId) { mutableStateOf("") }
    val reportSelection by rememberUpdatedState(onSelect)
    var retry by remember(assetId) { mutableIntStateOf(0) }
    var scale by remember(assetId) { mutableFloatStateOf(1f) }
    var offset by remember(assetId) { mutableStateOf(Offset.Zero) }

    LaunchedEffect(assetId, retry) {
        loading = true
        error = ""
        session = null
        var opened: PdfSession? = null
        try {
            for (attempt in 0..1) {
                try {
                    val file = client.ensurePdfFile(assetId, refresh = attempt > 0)
                    withContext(Dispatchers.IO) {
                        opened = PdfSession.open(file, jumpRequest?.first ?: initialPage)
                    }
                    val stamp = withContext(Dispatchers.IO) {
                        java.io.File(file.parentFile, file.name + ".revision").takeIf { it.isFile }?.readText()
                    }
                    onRevision(stamp)
                    break
                } catch (e: java.io.IOException) {
                    if (e is SessionRejected || (e is ApiRequestRejected && e.status < 500) || attempt > 0) throw e
                    kotlinx.coroutines.delay(250)
                }
            }
            session = opened
            onTotalPages(opened!!.pageCount)
            loading = false
            kotlinx.coroutines.awaitCancellation()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            android.util.Log.w("AlanPdf", "Book open failed (${e.javaClass.simpleName})")
            error = when (e) {
                is ApiRequestRejected, is SessionRejected -> e.message.orEmpty()
                is SecurityException -> "这份课件受保护，请使用可阅读的版本。"
                is java.io.IOException -> "课件下载或读取失败，请检查连接后重试。"
                else -> "课件暂时无法读取，请重试。"
            }
            loading = false
        } finally {
            opened?.close()
        }
    }

    val active = session
    if (loading) {
        Box(modifier.fillMaxSize().background(Color(0xFFEEF1F5)), contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                CircularProgressIndicator(strokeWidth = 2.5.dp, color = CalmBlue)
                Text("正在准备课件…", fontSize = 13.sp, color = CalmMuted)
            }
        }
        return
    }
    if (error.isNotBlank() || active == null || active.pageCount == 0) {
        Box(modifier.fillMaxSize().background(Color(0xFFEEF1F5)), contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(error.ifBlank { "这份课件暂时没有可显示的页面。" }, color = CalmMuted, fontSize = 14.sp)
                TextButton(onClick = { retry++ }) { Text("重新加载") }
            }
        }
        return
    }

    val listState = rememberLazyListState(initialFirstVisibleItemIndex = (initialPage - 1).coerceIn(0, active.pageCount - 1))
    // A tall viewport can show several landscape slides. Keep an explicit
    // destination until the student navigates again, even when it isn't central.
    var anchor by remember(active, jumpRequest) {
        mutableStateOf<Int?>((jumpRequest?.first ?: initialPage).coerceIn(1, active.pageCount))
    }
    val dragging by listState.interactionSource.collectIsDraggedAsState()
    LaunchedEffect(dragging) { if (dragging) anchor = null }
    val centeredPage by remember(active) {
        derivedStateOf {
            val info = listState.layoutInfo
            if (!listState.canScrollForward && listState.canScrollBackward) return@derivedStateOf active.pageCount
            if (!listState.canScrollBackward && listState.canScrollForward) return@derivedStateOf 1
            val mid = (info.viewportStartOffset + info.viewportEndOffset) / 2
            val centered = info.visibleItemsInfo.minByOrNull { item ->
                kotlin.math.abs((item.offset + item.size / 2) - mid)
            }
            ((centered?.index ?: listState.firstVisibleItemIndex) + 1).coerceIn(1, active.pageCount)
        }
    }
    val currentVisiblePage = anchor ?: centeredPage
    LaunchedEffect(active, jumpRequest) {
        val targetIdx = ((jumpRequest?.first ?: initialPage) - 1).coerceIn(0, active.pageCount - 1)
        val saved = resumeViewport?.takeIf { jumpRequest == null }
        val view = PdfViewport.restore(saved,targetIdx,active.pageCount)
        scale = view.scale
        offset = view.offset
        listState.scrollToItem(view.index,view.scroll)
    }
    LaunchedEffect(active, listState) {
        snapshotFlow { listOf(listState.firstVisibleItemIndex,listState.firstVisibleItemScrollOffset,scale,offset.x,offset.y) }
            .collect {
                onViewport(PdfViewport(listState.firstVisibleItemIndex,listState.firstVisibleItemScrollOffset,scale,offset).json())
            }
    }

    BoxWithConstraints(
        modifier
            .fillMaxSize()
            .background(Color(0xFFEEF1F5))
            .clipToBounds()
            .pointerInput(active, jumpRequest, selecting,pen) {
                if (selecting||pen.isNotBlank()) return@pointerInput
                detectTapGestures(onTap = { tap ->
                    if (scale <= 1.05f) {
                        val info = listState.layoutInfo
                        val y = tap.y + info.viewportStartOffset
                        info.visibleItemsInfo.firstOrNull { y >= it.offset && y < it.offset + it.size }
                            ?.let { anchor = it.index + 1 }
                    }
                }, onDoubleTap = {
                    if (scale > 1.05f) {
                        scale = 1f
                        offset = Offset.Zero
                    } else {
                        scale = 2.1f
                    }
                })
            }
            .pointerInput(assetId, selecting,pen) {
                if (selecting||pen.isNotBlank()) return@pointerInput
                detectTransformGestures { _, pan, zoom, _ ->
                    val nextScale = (scale * zoom).coerceIn(1f, 3.5f)
                    if (nextScale > 1.02f || zoom != 1f) {
                        scale = nextScale
                        val maxX = size.width * (scale - 1f) / 2f
                        val maxY = size.height * (scale - 1f) / 2f
                        val next = offset + pan
                        offset = Offset(next.x.coerceIn(-maxX, maxX), next.y.coerceIn(-maxY, maxY))
                    } else {
                        scale = 1f
                        offset = Offset.Zero
                    }
                }
            },
    ) {
        val renderWidth = maxOf(960, constraints.maxWidth)
        LazyColumn(
            state = listState,
            userScrollEnabled = scale <= 1.05f && !selecting && pen.isBlank(),
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer(scaleX = scale, scaleY = scale, translationX = offset.x, translationY = offset.y),
            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(active.pageCount, key = { it }) { index ->
                var bitmap by remember(active, index) { mutableStateOf(active.cached(index)) }
                var failed by remember(active, index) { mutableStateOf(false) }
                var attempt by remember(active, index) { mutableIntStateOf(0) }
                val ratio = (bitmap?.let { it.width.toFloat() / it.height } ?: active.initialRatio).coerceIn(0.2f, 5f)
                // Report the selection immediately, but only persist a page once
                // this specific sheet has a bitmap and is actually on screen.
                if (index + 1 == currentVisiblePage) {
                    val visible by remember(listState, index) {
                        derivedStateOf { listState.layoutInfo.visibleItemsInfo.any { it.index == index } }
                    }
                    val rendered = bitmap != null && visible
                    LaunchedEffect(active, index, rendered) { onPageChanged(index + 1, rendered) }
                }
                LaunchedEffect(active, index, attempt) {
                    if (bitmap == null) {
                        failed = false
                        bitmap = active.renderPage(index, renderWidth)
                        failed = bitmap == null
                    }
                    // Prefetch next page smoothly in background
                    if (index + 1 < active.pageCount && active.cached(index + 1) == null) {
                        launch { active.renderPage(index + 1, renderWidth) }
                    }
                }
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    border = if (index + 1 == currentVisiblePage) BorderStroke(1.dp, CalmBlue.copy(alpha = .55f)) else null,
                    color = Color.White,
                    shadowElevation = 1.dp,
                    modifier = Modifier.fillMaxWidth().aspectRatio(ratio),
                ) {
                    val bmp = bitmap
                    if (bmp != null) {
                        Image(
                            bitmap = bmp.asImageBitmap(),
                            contentDescription = "课件第 ${index + 1} 页",
                            contentScale = ContentScale.Fit,
                            modifier = Modifier.fillMaxSize(),
                        )
                        var preview by remember(index, selecting) { mutableStateOf<PdfRegion?>(null) }
                        val overlay = preview ?: region?.takeIf { it.page == index + 1 }
                        val input = if (!selecting) Modifier else Modifier.pointerInput(index, selecting) {
                            var start = Offset.Zero
                            detectDragGestures(
                                onDragStart = { start = it },
                                onDragCancel = { preview = null },
                                onDragEnd = {
                                    preview?.takeIf { it.w >= .01f && it.h >= .01f }?.let { reportSelection(it) }
                                    preview = null
                                },
                            ) { change, _ ->
                                change.consume()
                                val end = change.position
                                val x1 = (minOf(start.x,end.x) / size.width).coerceIn(0f,1f)
                                val y1 = (minOf(start.y,end.y) / size.height).coerceIn(0f,1f)
                                val x2 = (maxOf(start.x,end.x) / size.width).coerceIn(0f,1f)
                                val y2 = (maxOf(start.y,end.y) / size.height).coerceIn(0f,1f)
                                preview = PdfRegion(index+1,x1,y1,x2-x1,y2-y1)
                            }
                        }
                        val paint = remember(index,highlights) { highlights.filter { it.optInt("page") == index + 1 } }
                        var trail by remember(index,pen){mutableStateOf(emptyList<Offset>())}
                        val marks=paper?.lines(index+1).orEmpty()
                        Canvas(Modifier.fillMaxSize().then(input).paperDrag(pen,index+1,paper){trail=it}) {
                            paint.forEach { mark ->
                                val rects = mark.optJSONArray("rects") ?: return@forEach
                                repeat(rects.length()) { i ->
                                    val rect = rects.getJSONArray(i)
                                    val x = rect.getDouble(0).toFloat()
                                    val y = rect.getDouble(1).toFloat()
                                    drawRect(Color(0x66FFD338), Offset(size.width*x, size.height*y),
                                        Size(size.width*(rect.getDouble(2).toFloat()-x),size.height*(rect.getDouble(3).toFloat()-y)))
                                }
                            }
                            paintInk(marks,pen,trail)
                            if (overlay != null) {
                                val origin = Offset(size.width * overlay.x, size.height * overlay.y)
                                val extent = Size(size.width * overlay.w, size.height * overlay.h)
                                drawRect(CalmBlue.copy(alpha=.14f), origin, extent)
                                drawRect(CalmBlue, origin, extent, style=Stroke(2.dp.toPx()))
                            }
                        }
                    } else {
                        Box(Modifier.fillMaxSize().background(Color(0xFFFAFAFC)), contentAlignment = Alignment.Center) {
                            if (failed) TextButton(onClick = { attempt++ }) { Text("重新读取第 ${index + 1} 页") }
                            else Text("第 ${index + 1} 页", fontSize = 12.sp, color = Color(0xFFB0B7C3))
                        }
                    }
                }
            }
        }
        if (scale > 1.05f) {
            Surface(
                onClick = { scale = 1f; offset = Offset.Zero },
                shape = RoundedCornerShape(20.dp),
                color = Color(0xDD1E293B),
                modifier = Modifier.align(Alignment.TopEnd).padding(12.dp),
            ) {
                Text("还原缩放", color = Color.White, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp))
            }
        }
    }
}
