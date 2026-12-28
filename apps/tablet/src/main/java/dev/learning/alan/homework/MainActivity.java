package dev.learning.alan.homework;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Standalone tablet workbook. Only packaged code may use the Android bridge. */
public final class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String ENTRY = "https://" + HOST + "/assets/index.html";
    private static final int PICK = 41, SAVE = 42;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private WebView web;
    private Materials files;
    private VisionApi vision;
    private String pending, exportName;
    private File exportTemp;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        FrameLayout content = new FrameLayout(this);
        content.setBackgroundColor(Color.WHITE);
        web = new WebView(this);
        content.addView(web, FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        setContentView(content);
        setupInsets(content);
        files = new Materials(this);
        vision = new VisionApi(this);
        if (state != null) {
            pending = state.getString("pending");
            exportName = state.getString("exportName");
            String tmp = state.getString("temp");
            if (tmp != null && tmp.matches("alan-[A-Za-z0-9_-]+\\.pdf")) {
                exportTemp = new File(getCacheDir(), tmp);
            }
        }
        WebSettings options = web.getSettings();
        options.setJavaScriptEnabled(true);
        options.setDomStorageEnabled(true);
        options.setAllowContentAccess(false);
        options.setAllowFileAccess(false);
        options.setSupportMultipleWindows(false);
        options.setJavaScriptCanOpenWindowsAutomatically(false);
        options.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        options.setGeolocationEnabled(false);
        options.setTextZoom(100);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebViewClient(new LocalContent());
        web.addJavascriptInterface(new Bridge(), "AlanNative");
        web.loadUrl(ENTRY);
    }

    private void setupInsets(FrameLayout content) {
        Window w = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            w.setDecorFitsSystemWindows(false);
            WindowInsetsController controller = w.getInsetsController();
            int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            if (controller != null) controller.setSystemBarsAppearance(light, light);
            content.setOnApplyWindowInsetsListener((view, win) -> {
                Insets s = win.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.ime());
                view.setPadding(s.left, s.top, s.right, s.bottom);
                return WindowInsets.CONSUMED;
            });
            content.requestApplyInsets();
        } else {
            w.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                    | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        }
        if (Build.VERSION.SDK_INT < 35) {
            w.setStatusBarColor(Color.WHITE);
            w.setNavigationBarColor(Color.WHITE);
        }
    }

    @Override public void onBackPressed() {
        web.evaluateJavascript("Boolean(typeof window.alanBack==='function' && window.alanBack())",
                handled -> { if (!"true".equals(handled)) moveTaskToBack(true); });
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putString("pending", pending);
        out.putString("exportName", exportName);
        if (exportTemp != null) out.putString("temp", exportTemp.getName());
    }

    @Override protected void onDestroy() {
        io.shutdown();
        vision.close();
        web.removeJavascriptInterface("AlanNative");
        ((FrameLayout) web.getParent()).removeView(web);
        web.destroy();
        web = null;
        super.onDestroy();
    }

    private static String mime(String path) {
        String p = path.toLowerCase(Locale.ROOT);
        if (p.endsWith(".html")) return "text/html";
        if (p.endsWith(".js") || p.endsWith(".mjs")) return "application/javascript";
        if (p.endsWith(".css")) return "text/css";
        if (p.endsWith(".json")) return "application/json";
        if (p.endsWith(".svg")) return "image/svg+xml";
        if (p.endsWith(".png")) return "image/png";
        if (p.endsWith(".jpg") || p.endsWith(".jpeg")) return "image/jpeg";
        if (p.endsWith(".webp")) return "image/webp";
        if (p.endsWith(".woff2")) return "font/woff2";
        if (p.endsWith(".woff")) return "font/woff";
        if (p.endsWith(".ttf")) return "font/ttf";
        if (p.endsWith(".wasm")) return "application/wasm";
        return "application/octet-stream";
    }

    private final class LocalContent extends WebViewClient {
        private WebResourceResponse denied() {
            return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                    null, new ByteArrayInputStream(new byte[0]));
        }

        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return !ENTRY.equals(request.getUrl().toString());
        }

        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            String path = url.getPath();
            if (!"https".equals(url.getScheme()) || !HOST.equals(url.getAuthority())
                    || !"GET".equals(request.getMethod()) || path == null || path.contains("..")
                    || path.contains("\\") || path.indexOf(0) >= 0) return denied();
            try {
                InputStream stream;
                String type;
                if (path.startsWith("/assets/")) {
                    stream = getAssets().open(path.substring(8), AssetManager.ACCESS_STREAMING);
                    type = mime(path);
                } else if (path.startsWith("/materials/") && !request.isForMainFrame()) {
                    stream = files.openSlides(path.substring(11));
                    type = "application/octet-stream";
                } else if (path.startsWith("/pages/") && !request.isForMainFrame()) {
                    stream = files.openPreview(path.substring(7));
                    type = "image/jpeg";
                } else return denied();
                Map<String,String> headers = new HashMap<>();
                headers.put("X-Content-Type-Options", "nosniff");
                headers.put("Cache-Control", "no-store");
                headers.put("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                        + "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
                        + "connect-src 'self' blob: data:; frame-src 'none'; base-uri 'none'; form-action 'none'");
                String encoding = type.startsWith("text/") || type.equals("application/javascript") ? "UTF-8" : null;
                return new WebResourceResponse(type, encoding, 200, "OK", headers, stream);
            } catch (Exception ignored) { return denied(); }
        }
    }

    /** Only explicit, locally written messages reach the UI, never stack traces or API response bodies. */
    static final class Problem extends IOException {
        private static final long serialVersionUID = 1L;
        Problem(String text) { super(text); }
    }

    interface Task { JSONObject run() throws Exception; }

    private void submit(String id, String fallback, Task task) {
        io.execute(() -> {
            try {
                JSONObject value = task.run();
                if (value != null) success(id, value);
            } catch (Problem e) { fail(id, e.getMessage()); }
            catch (OutOfMemoryError e) { fail(id, "内存不足，请关闭其他应用或换用更小的资料。"); }
            catch (Exception e) { fail(id, fallback); }
        });
    }

    void success(String id, JSONObject result) { deliver(id, true, result.toString()); }
    void fail(String id, String message) { deliver(id, false, JSONObject.quote(message)); }

    void cloudChanged() {
        runOnUiThread(() -> {
            if (web != null && !isFinishing() && !isDestroyed()) {
                web.evaluateJavascript("window.dispatchEvent(new Event('alan-cloud'))", null);
            }
        });
    }

    private void deliver(String id, boolean ok, String payload) {
        String expression = ("window.alanResult && window.alanResult(" + JSONObject.quote(id)
                + "," + ok + "," + payload + ")").replace("\u2028","\\u2028").replace("\u2029","\\u2029");
        runOnUiThread(() -> {
            if (web != null && !isFinishing() && !isDestroyed()) web.evaluateJavascript(expression, null);
        });
    }

    public final class Bridge {
        @JavascriptInterface public void call(String message) {
            if (message == null) return;
            // addJavascriptInterface is synchronous from JavaScript's perspective.
            // Large pages must not be parsed on WebView's bridge thread.
            try { io.execute(() -> parse(message)); }
            catch (java.util.concurrent.RejectedExecutionException ignored) { /* Closed. */ }
        }

        private void parse(String message) {
            // The packaged script always sends the compact request id first.
            String prefix = message.substring(0, Math.min(240, message.length()));
            java.util.regex.Matcher match = java.util.regex.Pattern
                    .compile("\"id\"\\s*:\\s*\"([A-Za-z0-9_-]{1,160})\"").matcher(prefix);
            String fallback = match.find() ? match.group(1) : null;
            if (message.length() > 14 * 1024 * 1024) {
                if (fallback != null) fail(fallback, "内容过大，请减少页数或缩小选区后再试。");
                return;
            }
            try {
                JSONObject request = new JSONObject(message);
                String id = request.getString("id");
                if (id.length() > 160) return;
                String method = request.optString("method", "");
                JSONObject p = request.optJSONObject("params");
                runOnUiThread(() -> {
                    if (web == null || isFinishing() || isDestroyed()) return;
                    dispatch(id, method, p == null ? new JSONObject() : p);
                });
            } catch (OutOfMemoryError | Exception error) {
                if (fallback != null) fail(fallback, "内容无法读取，请减少页数或缩小选区后重试。");
            }
        }
    }

    private void dispatch(String id, String method, JSONObject p) {
        switch (method) {
            case "pick":
                if (!reserve(id)) return;
                Intent open = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                        .setType("*/*").putExtra(Intent.EXTRA_LOCAL_ONLY, true)
                        .putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/pdf", "image/*",
                                "application/vnd.ms-powerpoint",
                                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                                "application/octet-stream"});
                launch(open, PICK);
                break;
            case "page":
                submit(id, "页面读取失败，请检查原件或重新导入。", () ->
                        files.page(p.getString("id"), p.optInt("page", 1), p.optInt("width", 1600)));
                break;
            case "binary":
                submit(id, "找不到这份课件，请重新导入。", () -> files.binary(p.getString("id")));
                break;
            case "exportPdf":
                if (!reserve(id)) return;
                exportName = NotebookPdf.safeName(p.optString("name", "我的作业"));
                io.execute(() -> {
                    try {
                        File tmp = NotebookPdf.prepare(getCacheDir(), p.getJSONArray("pages"));
                        runOnUiThread(() -> {
                            if (isFinishing() || isDestroyed()) { tmp.delete(); return; }
                            exportTemp = tmp;
                            Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                                    .addCategory(Intent.CATEGORY_OPENABLE).setType("application/pdf")
                                    .putExtra(Intent.EXTRA_LOCAL_ONLY, true).putExtra(Intent.EXTRA_TITLE, exportName);
                            launch(create, SAVE);
                        });
                    } catch (OutOfMemoryError | Exception e) {
                        runOnUiThread(() -> {
                            release();
                            fail(id, e instanceof Problem ? e.getMessage() : "生成 PDF 失败，请检查可用空间或减少页数。");
                        });
                    }
                });
                break;
            case "settings": vision.settings(id); break;
            case "config": success(id, vision.info()); break;
            case "ask": vision.confirm(id, p); break;
            default: fail(id, "当前版本不支持此操作。");
        }
    }

    private boolean reserve(String id) {
        if (pending != null) { fail(id, "请先完成正在进行的文件操作。"); return false; }
        pending = id;
        return true;
    }

    private void release() {
        if (exportTemp != null) exportTemp.delete();
        pending = null;
        exportName = null;
        exportTemp = null;
    }

    private void launch(Intent intent, int code) {
        try { startActivityForResult(intent, code); }
        catch (ActivityNotFoundException | SecurityException e) {
            fail(pending, "没有可用的系统文件管理器。");
            release();
        }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent intent) {
        super.onActivityResult(requestCode, resultCode, intent);
        if (pending == null || (requestCode != PICK && requestCode != SAVE)) return;
        String id = pending;
        Uri uri = intent == null ? null : intent.getData();
        if (resultCode != RESULT_OK || uri == null) {
            release();
            fail(id, requestCode == PICK ? "已取消导入" : "已取消导出");
            return;
        }
        if (!"content".equals(uri.getScheme())) {
            release();
            fail(id, "请选择系统文件管理器中的本地文件。");
            return;
        }
        if (requestCode == PICK) {
            release();
            submit(id, "无法读取文件，请选择本地的 PDF、幻灯片或图片。", () -> files.pick(uri));
        } else {
            File tmp = exportTemp;
            String name = exportName;
            exportTemp = null;
            release();
            submit(id, "保存失败，请检查位置与可用空间，再重试。", () -> {
                if (tmp == null) throw new Problem("导出已中断，请重新导出。");
                try { return files.savePdf(tmp, uri, name); }
                finally { tmp.delete(); }
            });
        }
    }
}
