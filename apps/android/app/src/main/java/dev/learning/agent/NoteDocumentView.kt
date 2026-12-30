package dev.learning.agent

import android.annotation.SuppressLint
import android.content.Intent
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream

internal data class NoteHeading(val index: Int, val level: Int, val title: String)

private class NoteWebView(context: android.content.Context) : WebView(context) {
    var ready = false
    var released = false
    var lastPayload: String? = null
}

private class NoteBridge(
    private val view: NoteWebView,
    private val onOutline: (List<NoteHeading>) -> Unit,
    private val onScroll: (Int) -> Unit,
    private val evidence: (String) -> Unit,
) {
    @JavascriptInterface
    fun openSource(key:String, position:Int) {
        if(key.length>48 || !Regex("[a-f0-9]{10}-[0-9]{1,5}").matches(key)) return
        view.post { if(!view.released){onScroll(position.coerceAtLeast(0));evidence(key)} }
    }
    @JavascriptInterface
    fun outline(raw: String) {
        val parsed = runCatching {
            val arr = JSONArray(raw)
            List(arr.length()) { i ->
                val o = arr.getJSONObject(i)
                NoteHeading(o.getInt("index"), o.getInt("level"), o.getString("title"))
            }
        }.getOrDefault(emptyList())
        view.post { if (!view.released) onOutline(parsed) }
    }

    @JavascriptInterface
    fun scrolled(y: Int) {
        view.post { if (!view.released) onScroll(y) }
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun NoteDocumentView(
    title: String,
    course: String,
    content: String,
    fontSize: Int,
    initialScrollY: Int,
    jumpToHeading: Pair<Int, Int>?,
    client: Client,
    onOutline: (List<NoteHeading>) -> Unit,
    onScroll: (Int) -> Unit,
    modifier: Modifier = Modifier,
    onEvidence: (String) -> Unit = {},
) {
    val latestOutline by rememberUpdatedState(onOutline)
    val latestScroll by rememberUpdatedState(onScroll)
    val latestEvidence by rememberUpdatedState(onEvidence)
    val webRef = remember { mutableStateOf<NoteWebView?>(null) }

    val payload = remember(title, course, content, fontSize, initialScrollY) {
        JSONObject()
            .put("title", title)
            .put("course", course)
            .put("content", content)
            .put("fontSize", fontSize)
            .put("scrollY", initialScrollY)
            .toString()
    }

    LaunchedEffect(jumpToHeading) {
        val target = jumpToHeading ?: return@LaunchedEffect
        val web = webRef.value ?: return@LaunchedEffect
        if (web.ready && !web.released) {
            web.evaluateJavascript("window.alanScrollToHeading(${target.first})", null)
        }
    }

    AndroidView(
        modifier = modifier.fillMaxSize(),
        factory = { ctx ->
            NoteWebView(ctx).apply {
                webRef.value = this
                setBackgroundColor(android.graphics.Color.parseColor("#FFFEFA"))
                overScrollMode = android.view.View.OVER_SCROLL_NEVER
                settings.javaScriptEnabled = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.blockNetworkLoads = true
                settings.domStorageEnabled = false
                addJavascriptInterface(NoteBridge(this, { latestOutline(it) }, { latestScroll(it) }, { latestEvidence(it) }), "AlanNote")
                webViewClient = object : WebViewClient() {
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                        val uri = request.url
                        val path = uri.path.orEmpty()
                        if (uri.host != "appassets.androidplatform.net" || path.contains("..")) {
                            return WebResourceResponse("text/plain", "UTF-8", ByteArrayInputStream(byteArrayOf()))
                        }
                        if (path.startsWith("/math/")) {
                            val name = path.removePrefix("/math/")
                            val mime = when {
                                name.endsWith(".js") -> "text/javascript"
                                name.endsWith(".css") -> "text/css"
                                name.endsWith(".woff2") -> "font/woff2"
                                name.endsWith(".woff") -> "font/woff"
                                name.endsWith(".ttf") -> "font/ttf"
                                else -> "application/octet-stream"
                            }
                            val stream = try { ctx.assets.open("math/$name") } catch (_: Exception) { ByteArrayInputStream(byteArrayOf()) }
                            return WebResourceResponse(mime, "UTF-8", stream)
                        }
                        if (path.startsWith("/note-image/")) {
                            val key = path.removePrefix("/note-image/").trim('/')
                            val img = runCatching { client.noteImagePayloadBlocking(key) }.getOrNull()
                            if (img != null) {
                                return WebResourceResponse(img.first, null, ByteArrayInputStream(img.second))
                            }
                        }
                        return WebResourceResponse("text/plain", "UTF-8", ByteArrayInputStream(byteArrayOf()))
                    }

                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                        if (request.hasGesture() && request.url.scheme in listOf("http", "https") && request.url.host != "appassets.androidplatform.net") {
                            runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                        }
                        return true
                    }

                    override fun onPageFinished(view: WebView, url: String) {
                        val self = view as NoteWebView
                        if (!self.released) {
                            self.ready = true
                            self.lastPayload?.let { data ->
                                self.evaluateJavascript("window.alanRenderNote(${JSONObject.quote(data)})", null)
                            }
                        }
                    }
                }
                loadDataWithBaseURL("https://appassets.androidplatform.net/math/", NOTE_DOCUMENT_HTML, "text/html", "UTF-8", null)
            }
        },
        update = { view ->
            if (view.lastPayload != payload) {
                view.lastPayload = payload
                if (view.ready && !view.released) {
                    view.evaluateJavascript("window.alanRenderNote(${JSONObject.quote(payload)})", null)
                }
            }
        },
        onRelease = { view ->
            view.released = true
            view.ready = false
            view.removeJavascriptInterface("AlanNote")
            view.stopLoading()
            view.destroy()
            if (webRef.value === view) webRef.value = null
        },
    )
}

private const val NOTE_DOCUMENT_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=2">
<link rel="stylesheet" href="katex.min.css">
<script src="katex.min.js"></script>
<style>
  :root { --fs: 16.5px; }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: #fffefa; color: #1f242c; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif; font-size: var(--fs); line-height: 1.85; -webkit-font-smoothing: antialiased; }
  #page { padding: 18px 20px 88px; max-width: 780px; margin: 0 auto; overflow-wrap: anywhere; }
  .meta { font-size: 12.5px; color: #7c8594; margin-bottom: 6px; }
  h1.doc-title { font-size: 1.48em; line-height: 1.38; font-weight: 700; margin: 0 0 18px; padding-bottom: 14px; border-bottom: 1px solid #eeebe3; color: #111827; }
  h1.sec { font-size: 1.32em; line-height: 1.45; font-weight: 700; margin: 24px 0 10px; color: #111827; }
  h2.sec { font-size: 1.18em; line-height: 1.48; font-weight: 650; margin: 22px 0 9px; color: #18202c; }
  h3.sec { font-size: 1.06em; line-height: 1.5; font-weight: 600; margin: 18px 0 7px; color: #263040; }
  h4.sec { font-size: 1em; line-height: 1.5; font-weight: 600; margin: 15px 0 6px; color: #364152; }
  p { margin: 0 0 12px; }
  hr { border: 0; border-top: 1px solid #e7e4dc; margin: 20px 0; }
  blockquote { margin: 12px 0; padding: 8px 14px; border-left: 3px solid #93b4f5; background: #f6f8fc; border-radius: 0 10px 10px 0; color: #475569; }
  blockquote p:last-child { margin-bottom: 0; }
  ul, ol { margin: 0 0 12px; padding-left: 22px; }
  li { margin: 5px 0; }
  code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.88em; background: #f2f4f7; padding: 1px 5px; border-radius: 5px; color: #243042; }
  pre { margin: 12px 0; padding: 12px 14px; background: #f3f5f8; border-radius: 10px; overflow-x: auto; line-height: 1.6; }
  pre code { background: none; padding: 0; font-size: 0.84em; }
  .math-display { margin: 14px 0; padding: 10px 12px; background: #f8f7f2; border: 1px solid #eeebe1; border-radius: 10px; overflow-x: auto; text-align: center; font-size: 0.92em; }
  .math-display .katex-display { margin: 0; }
  .table-wrap { margin: 14px 0; overflow-x: auto; border: 1px solid #e6e8ec; border-radius: 10px; }
  table { border-collapse: collapse; width: 100%; font-size: 0.9em; background: #fff; }
  th, td { border-bottom: 1px solid #eceef2; border-right: 1px solid #f1f3f6; padding: 8px 10px; text-align: left; }
  th { background: #f7f8fa; font-weight: 600; }
  tr:last-child td { border-bottom: 0; }
  td:last-child, th:last-child { border-right: 0; }
  figure.note-img { margin: 14px 0; text-align: center; }
  figure.note-img img { max-width: 100%; height: auto; border-radius: 10px; border: 1px solid #eceef2; }
  a { color: #2864d7; text-decoration: none; }
</style>
</head>
<body>
<div id="page"></div>
<script>
function escapeHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function decodeEntities(s) {
  return String(s).replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&nbsp;/g, ' ').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
}

function renderInline(parent, text) {
  const re = /!\[([^\]]*)\]\((\/api\/files\/([0-9a-f-]{36})(?:\/image)?)(?:#[^)]*)?\)|\[([^\]]+)\]\((https?:\/\/[^)\s]+|#alan-[a-f0-9]{10}-\d{1,5})\)|\*\*([^*\n]+)\*\*|`([^`\n]+)`|\$(?!\$)([^$\n]+)\$|\\\(([^\n]+?)\\\)/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) parent.append(document.createTextNode(decodeEntities(text.slice(last, m.index))));
    if (m[3]) {
      const fig = document.createElement('figure');
      fig.className = 'note-img';
      const img = document.createElement('img');
      img.src = 'https://appassets.androidplatform.net/note-image/' + m[3];
      img.alt = m[1] || '笔记图片';
      img.loading = 'lazy';
      if(img.alt==='提问时的作答'){
        const toggle=document.createElement('button');
        toggle.type='button';
        toggle.style.cssText='display:block;margin:0 auto;padding:8px 14px;border:0;background:transparent;color:#375981;font:inherit;font-size:14px;cursor:pointer';
        const show=large=>{
          img.style.maxHeight=large?'none':'300px';
          img.style.cursor=large?'zoom-out':'zoom-in';
          toggle.textContent=large?'收起原稿':'展开查看原稿';
          toggle.setAttribute('aria-expanded',String(large));
        };
        show(false);
        img.onclick=toggle.onclick=()=>show(toggle.getAttribute('aria-expanded')!=='true');
        fig.append(img,toggle);
      }else fig.append(img);
      parent.append(fig);
    } else if (m[4]) {
      const a = document.createElement('a');
      a.href = m[5];
      if(m[5].startsWith('#alan-')){
        a.addEventListener('click',e=>{
          e.preventDefault();
          window.AlanNote.openSource(m[5].slice(6),Math.round(window.scrollY||0));
        });
        a.style.cssText='font-size:.92em;line-height:1.9;color:#356395;text-decoration:underline;text-underline-offset:3px';
      }
      a.textContent = m[4];
      parent.append(a);
    } else if (m[6]) {
      const strong = document.createElement('strong');
      renderInline(strong, m[6]);
      parent.append(strong);
    } else if (m[7]) {
      const code = document.createElement('code');
      code.textContent = m[7];
      parent.append(code);
    } else {
      const span = document.createElement('span');
      const tex = m[8] || m[9] || '';
      try { katex.render(tex, span, { displayMode: false, throwOnError: false, trust: false }); }
      catch { span.textContent = tex; }
      parent.append(span);
    }
    last = m.index + m[0].length;
  }
  if (last < text.length) parent.append(document.createTextNode(decodeEntities(text.slice(last))));
}

function appendMathBlock(root, tex) {
  const box = document.createElement('div');
  box.className = 'math-display';
  try { katex.render(tex, box, { displayMode: true, throwOnError: false, trust: false }); }
  catch { box.textContent = tex; }
  root.append(box);
}

function isTableDivider(line) {
  const t = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  const parts = t.split('|').map(s => s.trim());
  return parts.length >= 2 && parts.every(p => /^:?-{3,}:?$/.test(p));
}

function splitTableRow(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(s => s.trim());
}

function renderMarkdown(root, md, docTitle) {
  const lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
  const headings = [];
  let i = 0;
  let skippedFirstH1 = false;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();
    if (!trimmed) { i++; continue; }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      root.append(document.createElement('hr'));
      i++; continue;
    }

    // Fenced code block
    if (trimmed.startsWith('```')) {
      const buf = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) { buf.push(lines[i]); i++; }
      if (i < lines.length) i++;
      const pre = document.createElement('pre');
      const code = document.createElement('code');
      code.textContent = buf.join('\n');
      pre.append(code);
      root.append(pre);
      continue;
    }

    // Display math block ($$ or \[)
    if (trimmed === '$$' || trimmed === '\\[') {
      const endTok = trimmed === '$$' ? '$$' : '\\]';
      const buf = [];
      i++;
      while (i < lines.length && lines[i].trim() !== endTok) { buf.push(lines[i]); i++; }
      if (i < lines.length) i++;
      appendMathBlock(root, buf.join('\n').trim());
      continue;
    }
    if (trimmed.length > 4 && ((trimmed.startsWith('$$') && trimmed.endsWith('$$')) || (trimmed.startsWith('\\[') && trimmed.endsWith('\\]')))) {
      appendMathBlock(root, trimmed.slice(2, -2).trim());
      i++; continue;
    }

    // Heading
    const hm = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (hm) {
      const level = hm[1].length;
      const text = hm[2].trim();
      // Avoid duplicating identical H1 right beneath the document title
      if (!skippedFirstH1 && level === 1 && docTitle && text === docTitle.trim() && headings.length === 0) {
        skippedFirstH1 = true;
        i++; continue;
      }
      const el = document.createElement('h' + level);
      el.className = 'sec';
      el.id = 'sec-' + headings.length;
      renderInline(el, text);
      root.append(el);
      headings.push({ index: headings.length, level, title: text.replace(/\*\*|`|[$]/g, '') });
      i++; continue;
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const bq = document.createElement('blockquote');
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        const p = document.createElement('p');
        renderInline(p, lines[i].trim().replace(/^>\s?/, ''));
        bq.append(p);
        i++;
      }
      root.append(bq);
      continue;
    }

    // GFM Table
    if (i + 1 < lines.length && raw.includes('|') && isTableDivider(lines[i + 1])) {
      const headers = splitTableRow(raw);
      i += 2;
      const wrap = document.createElement('div');
      wrap.className = 'table-wrap';
      const table = document.createElement('table');
      const thead = document.createElement('thead');
      const trh = document.createElement('tr');
      headers.forEach(cell => { const th = document.createElement('th'); renderInline(th, cell); trh.append(th); });
      thead.append(trh);
      table.append(thead);
      const tbody = document.createElement('tbody');
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        const tr = document.createElement('tr');
        splitTableRow(lines[i]).forEach(cell => { const td = document.createElement('td'); renderInline(td, cell); tr.append(td); });
        tbody.append(tr);
        i++;
      }
      table.append(tbody);
      wrap.append(table);
      root.append(wrap);
      continue;
    }

    // Unordered / Ordered List
    if (/^[-*+]\s+/.test(trimmed) || /^\d+[.)]\s+/.test(trimmed)) {
      const ordered = /^\d+[.)]\s+/.test(trimmed);
      const list = document.createElement(ordered ? 'ol' : 'ul');
      while (i < lines.length) {
        const lt = lines[i].trim();
        const m = ordered ? lt.match(/^\d+[.)]\s+(.+)$/) : lt.match(/^[-*+]\s+(.+)$/);
        if (!m) break;
        const li = document.createElement('li');
        renderInline(li, m[1]);
        list.append(li);
        i++;
      }
      root.append(list);
      continue;
    }

    // Ordinary paragraph (strip raw HTML span tags from imported notes)
    const para = [];
    while (i < lines.length) {
      const t = lines[i].trim();
      if (!t || /^#{1,4}\s+/.test(t) || /^(-{3,}|\*{3,}|_{3,})$/.test(t) || t.startsWith('```') || t === '$$' || t === '\\[' || t.startsWith('>') || /^[-*+]\s+/.test(t) || /^\d+[.)]\s+/.test(t)) break;
      if (i + 1 < lines.length && lines[i].includes('|') && isTableDivider(lines[i + 1])) break;
      para.push(lines[i].replace(/<\/?span[^>]*>/gi, ''));
      i++;
    }
    if (para.length) {
      const p = document.createElement('p');
      renderInline(p, para.join('\n'));
      root.append(p);
    } else {
      i++;
    }
  }
  return headings;
}

let scrollTimer = null;
window.addEventListener('scroll', () => {
  if (scrollTimer) clearTimeout(scrollTimer);
  scrollTimer = setTimeout(() => {
    if (window.AlanNote) window.AlanNote.scrolled(Math.round(window.scrollY || 0));
  }, 350);
}, { passive: true });

window.alanScrollToHeading = function(idx) {
  const el = document.getElementById('sec-' + idx);
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
};

window.alanRenderNote = function(rawJson) {
  const data = JSON.parse(rawJson);
  document.documentElement.style.setProperty('--fs', (data.fontSize || 16.5) + 'px');
  const root = document.getElementById('page');
  root.replaceChildren();
  if (data.course) {
    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.textContent = data.course;
    root.append(meta);
  }
  if (data.title) {
    const h1 = document.createElement('h1');
    h1.className = 'doc-title';
    h1.textContent = data.title;
    root.append(h1);
  }
  const headings = renderMarkdown(root, data.content || '', data.title || '');
  if (window.AlanNote) window.AlanNote.outline(JSON.stringify(headings));
  if (data.scrollY > 0) requestAnimationFrame(() => window.scrollTo(0, data.scrollY));
};
</script>
</body>
</html>
"""
