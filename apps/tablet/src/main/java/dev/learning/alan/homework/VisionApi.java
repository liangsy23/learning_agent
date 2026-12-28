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

/** Confirm exactly the text and crops that leave the device. */
final class VisionApi {
    private static final String MODEL = "DeepSeek Flash";
    private final AlanCloud pipe;
    private final ExecutorService sender = Executors.newSingleThreadExecutor();
    private final MainActivity activity;
    private AlertDialog current;
    private boolean sending;

    VisionApi(MainActivity activity) {
        this.activity = activity;
        this.pipe = new AlanCloud(activity);
    }

    void close() {
        if (current != null) current.dismiss();
        pipe.close();
        sender.shutdownNow();
    }

    JSONObject info() {
        JSONObject value = new JSONObject();
        try {
            value.put("connected", pipe.ready()).put("enabled", pipe.ready())
                    .put("model", MODEL).put("host", AlanCloud.HOST);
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
        label(box, "阿蓝服务器 · " + AlanCloud.HOST + "\n" + MODEL + " · 在线答疑、批改和复查", 0xff183a84);
        android.widget.EditText account = new android.widget.EditText(activity);
        android.widget.EditText password = new android.widget.EditText(activity);
        if (ready) {
            label(box, "当前账号  " + pipe.account(), 0xff107360);
        } else {
            account.setHint("阿蓝账号");
            account.setSingleLine(true);
            account.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
            password.setHint("密码");
            password.setSingleLine(true);
            password.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
            password.setSaveEnabled(false);
            box.addView(account);
            box.addView(password);
        }
        label(box, "仅在你确认后发送预览中的文字和选区。登录有效期 7 天，密码不会保存在作业本里。", 0xff334866);
        label(box, "这台设备上的作业和笔迹保存在本机，退出登录不会清除或切换本地作业。", 0xff465872);
        TextView status = label(box, "", 0xff945109);
        AlertDialog dialog = new AlertDialog.Builder(activity, android.R.style.Theme_Material_Light_Dialog_Alert)
                .setTitle(ready ? "阿蓝账号" : "登录阿蓝").setView(scroll(box))
                .setPositiveButton(ready ? "退出登录" : "登录", null)
                .setNegativeButton(ready ? "关闭" : "取消", (d,b) -> activity.success(id, info()))
                .setOnCancelListener(d -> activity.success(id, info())).create();
        current = dialog;
        dialog.setOnDismissListener(d -> current = null);
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String name = account.getText().toString().trim();
            String secret = password.getText().toString();
            if (!ready && (name.isEmpty() || secret.isEmpty())) {
                status.setText("请输入阿蓝账号和密码。");
                return;
            }
            password.setText("");
            status.setText(ready ? "正在退出…" : "正在登录…");
            sending = true;
            dialog.setCancelable(false);
            v.setEnabled(false);
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
            sender.execute(() -> {
                String error = null;
                try {
                    if (ready) pipe.logout(); else pipe.login(name, secret);
                } catch (Problem e) { error = e.getMessage(); }
                catch (Exception e) { error = "无法连接阿蓝，请检查网络后重试。"; }
                final String message = error;
                activity.runOnUiThread(() -> {
                    sending = false;
                    if (activity.isFinishing() || activity.isDestroyed()) return;
                    if (message == null || ready) {
                        dialog.dismiss();
                        if (message == null) activity.success(id, info());
                        else activity.fail(id, "本机已退出，服务器会话将在到期后失效。");
                    } else {
                        dialog.setCancelable(true);
                        v.setEnabled(true);
                        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);
                        status.setText(message);
                        password.requestFocus();
                    }
                });
            });
        });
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
        if (!pipe.ready()) { activity.fail(id, "请先登录阿蓝，本次没有发送。"); return; }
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
        label(box, "通过阿蓝服务器发送给  ·  " + MODEL, 0xff193651);
        if (grade) label(box, "红笔批改 · 蓝色编号只在预览中标记笔迹位置，原稿不会被修改。", 0xff2455ac);
        if (recheck) label(box, "请确认截图完整、清晰，且只包含刚改的这一步。点「取消」不会发送或计费。", 0xff2455ac);
        if (mainChat) label(box, "请核对本次问题和引用的历史片段。取消后可返回调整，不会计费。", 0xff2455ac);
        label(box, (followup || mainChat) ? "仅发送下方文字，不上传截图。"
                : "将发送下方文字和 " + images.length() + " 张截图。原始文件仍留在本机。", 0xff9c400a);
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
