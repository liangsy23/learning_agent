package dev.learning.alan.homework;

import android.app.AlertDialog;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.util.Base64;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import dev.learning.alan.homework.MainActivity.Problem;

/** The vault edition never asks for, stores, or receives the provider credential. */
final class VisionApi {
    private static final String MODEL = "gpt-6-luna";
    private final VaultPipe pipe;
    private final ExecutorService sender = Executors.newSingleThreadExecutor();
    private final MainActivity activity;
    private AlertDialog current;
    private boolean sending;

    VisionApi(MainActivity activity) {
        this.activity = activity;
        this.pipe = new VaultPipe(activity::vaultChanged);
    }

    void close() {
        if (current != null) current.dismiss();
        pipe.close();
        sender.shutdownNow();
    }

    JSONObject info() {
        JSONObject value = new JSONObject();
        try {
            value.put("connected", pipe.connected()).put("enabled", pipe.ready())
                    .put("model", MODEL).put("host", "api.openai.com");
        } catch (org.json.JSONException ignored) { /* constant keys */ }
        return value;
    }

    private int dp(int units) { return Math.round(activity.getResources().getDisplayMetrics().density * units); }
    private LinearLayout column() {
        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(10), dp(22), dp(6));
        box.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        return box;
    }

    private ScrollView scroll(LinearLayout box) {
        ScrollView view = new ScrollView(activity);
        view.addView(box);
        return view;
    }

    private TextView label(LinearLayout box, String text, int color) {
        TextView line = new TextView(activity);
        line.setText(text);
        line.setTextColor(color);
        line.setTextSize(14);
        line.setPadding(0, dp(8), 0, dp(4));
        box.addView(line);
        return line;
    }

    private boolean available(String id) {
        if (current != null && current.isShowing()) {
            activity.fail(id, "请先完成屏幕上的确认。");
            return false;
        }
        if (sending) {
            activity.fail(id, "上次提问正在处理，请稍后再试。");
            return false;
        }
        return true;
    }

    void settings(String id) {
        if (!available(id)) return;
        LinearLayout box = column();
        boolean ready = pipe.ready();
        String state = ready ? "电脑已连接，Windows 凭据已就绪。尚需实际请求确认权限和额度。"
                : pipe.connected() ? "电脑已连接，请在 Windows 上打开「设置阿蓝密钥」保存凭据。"
                : "电脑未连接。请在 Windows 上启动阿蓝作业本保险库版。";
        label(box, state, ready ? 0xff107360 : 0xff945109);
        label(box, "OpenAI  ·  " + MODEL + "  ·  低推理强度", 0xff183a84);
        label(box, "每次最多输出 1200 token，含推理用量。最多两张图。发送前逐次确认，不会自动重发或改用其他模型。", 0xff334866);
        label(box, "密钥只由电脑端读取。请勿在作业或提问中输入密钥。此版的在线功能需要连接电脑，断开后仍可书写、离线验算和导出。", 0xff465872);
        AlertDialog dialog = new AlertDialog.Builder(activity, android.R.style.Theme_Material_Light_Dialog_Alert)
                .setTitle("电脑保险库").setView(scroll(box))
                .setPositiveButton("知道了", (d,b) -> activity.success(id, info()))
                .setOnCancelListener(d -> activity.success(id, info())).create();
        current = dialog;
        dialog.setOnDismissListener(d -> current = null);
        dialog.show();
    }

    private void preview(LinearLayout box, String image) throws Exception {
        if (image.length() > 8_000_000 || !image.startsWith("data:image/jpeg;base64,")) throw new Problem("图片过大或格式有误，请缩小选区。");
        String body = image.substring(image.indexOf(',') + 1);
        byte[] bytes = Base64.decode(body, Base64.DEFAULT);
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);
        int edge = Math.max(bounds.outWidth, bounds.outHeight);
        if (edge > 1600 || Math.min(bounds.outWidth, bounds.outHeight) <= 0)
            throw new Problem("请将选区限制在 1600 像素以内。");
        BitmapFactory.Options opts = new BitmapFactory.Options();
        opts.inSampleSize = Math.max(1, edge / 420);
        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
        if (bitmap == null) throw new Problem("选区图片无法读取，请重新圈选。");
        ImageView view = new ImageView(activity);
        view.setImageBitmap(bitmap);
        view.setContentDescription("即将发送的选区截图");
        view.setScaleType(ImageView.ScaleType.FIT_CENTER);
        view.setAdjustViewBounds(true);
        view.setMaxHeight(dp(148));
        view.setBackgroundColor(Color.WHITE);
        box.addView(view, LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
    }

    void confirm(String id, JSONObject request) {
        if (!available(id)) return;
        if (!pipe.ready()) { activity.fail(id, "电脑保险库未就绪，本次没有发送。"); return; }
        String prompt = request.optString("prompt", "").trim();
        JSONArray supplied = request.optJSONArray("images");
        JSONArray images = supplied == null ? new JSONArray() : supplied;
        boolean mainChat = request.optBoolean("mainChat", false);
        boolean grade = request.optBoolean("grade", false);
        boolean recheck = request.optBoolean("recheck", false);
        if (mainChat && (grade || recheck || images.length() != 0)) {
            activity.fail(id, "主对话只发送预览中的文字。如需看图，请从作业圈选。");
            return;
        }
        if (recheck && (grade || request.optBoolean("followup", false) || images.length() != 1)) {
            activity.fail(id, "复查只能单独发送当前这一步的一张截图。");
            return;
        }
        boolean followup = request.optBoolean("followup", false) && !grade && images.length() == 0;
        if (prompt.isEmpty() || prompt.length() > 5000 || images.length() > 2) {
            activity.fail(id, "请缩短问题，含前文最多 5000 字符，可附两张截图。");
            return;
        }
        LinearLayout box = column();
        label(box, "电脑转发至 api.openai.com  ·  " + MODEL, 0xff193651);
        if (grade) label(box, "红笔批改 · 蓝色编号只在预览中标记笔迹位置，原稿不会被修改。", 0xff2455ac);
        if (recheck) label(box, "请确认截图完整、清晰，且只包含刚改的这一步。点「取消」不会发送或计费。", 0xff2455ac);
        if (mainChat) label(box, "请核对本次问题和引用的历史片段。取消后可返回调整，不会计费。", 0xff2455ac);
        label(box, (followup || mainChat) ? "仅发送下方文字，不上传截图。按实际用量计费，含推理最多输出 1200 token。"
                : "将发送下方文字和 " + images.length() + " 张截图。含图片、推理的用量按 OpenAI 价格计费。输出上限 1200 token。", 0xff9c400a);
        try {
            for (int n = 0; n < images.length(); n++) preview(box, images.getString(n));
        } catch (Problem invalid) { activity.fail(id, invalid.getMessage()); return; }
        catch (Exception | OutOfMemoryError e) { activity.fail(id, "无法预览图片，请重新圈选。"); return; }
        label(box, prompt, 0xff263951);
        AlertDialog dialog = new AlertDialog.Builder(activity, android.R.style.Theme_Material_Light_Dialog_Alert)
                .setTitle(mainChat ? "确认发送学习对话" : recheck ? "确认复查这一步" : followup ? "确认发送追问" : "确认本次发送").setView(scroll(box))
                .setNegativeButton("取消", (d,b) -> activity.fail(id, "已取消发送"))
                .setOnCancelListener(d -> activity.fail(id, "已取消发送"))
                .setPositiveButton("确认发送", (d,b) -> {
                    sending = true;
                    sender.execute(() -> {
                        try { activity.success(id, pipe.ask(prompt, images, grade, recheck)); }
                        catch (Problem e) { activity.fail(id, e.getMessage()); }
                        catch (java.net.SocketTimeoutException e) { activity.fail(id, "服务响应超时，请先查看用量再决定是否重试。"); }
                        catch (OutOfMemoryError | Exception e) { activity.fail(id, "连接中断，未自动重试。请先核对用量。"); }
                        finally { activity.runOnUiThread(() -> sending = false); }
                    });
                }).create();
        dialog.setOnDismissListener(d -> current = null);
        current = dialog;
        if ((followup || recheck || mainChat) && dialog.getWindow() != null) dialog.getWindow().setDimAmount(0f);
        dialog.show();
    }

}
