package dev.learning.alan.homework;

import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;

import dev.learning.alan.homework.MainActivity.Problem;

/** Only the native client handles login. The WebView receives no tokens or passwords. */
final class AlanCloud {
    static final String HOST = "learn.huangzhenghao.xyz";
    private static final String KEY = "alan-workbook-session-v1";
    private final SharedPreferences prefs;
    private final Runnable changed;
    private volatile String token = "";
    private volatile HttpsURLConnection active;
    private volatile boolean closed;

    AlanCloud(MainActivity activity) {
        prefs = activity.getSharedPreferences("alan-cloud", 0);
        changed = activity::cloudChanged;
        String saved = prefs.getString("sealed", "");
        if (!saved.isEmpty()) {
            try {
                String[] parts = saved.split(":");
                Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)));
                token = new String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), StandardCharsets.UTF_8);
            } catch (Exception e) { prefs.edit().clear().apply(); }
        }
    }

    private SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(KEY)) return (SecretKey)store.getKey(KEY, null);
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }

    boolean ready() { return !token.isEmpty(); }
    String account() { return prefs.getString("account", ""); }

    void login(String name, String password) throws Exception {
        String result = post("login?mobile=true", new JSONObject().put("name", name)
            .put("password", password).put("remember_session", false), "").getString("token");
        if (result.isEmpty()) throw new Problem("登录失败，请重试。");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        String sealed = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + ":" +
            Base64.encodeToString(cipher.doFinal(result.getBytes(StandardCharsets.UTF_8)), Base64.NO_WRAP);
        prefs.edit().putString("sealed", sealed).putString("account", name).apply();
        token = result;
        changed.run();
    }

    private void forget() {
        token = "";
        prefs.edit().clear().apply();
        changed.run();
    }

    void logout() throws Exception {
        try { post("logout", new JSONObject(), token); }
        finally { forget(); }
    }

    JSONObject ask(String prompt, JSONArray images, boolean grade, boolean recheck) throws Exception {
        if (!ready()) throw new Problem("请先登录阿蓝。");
        return post("workbook/ask", new JSONObject().put("mode", grade ? "grade" : recheck ? "recheck" : "ask")
            .put("prompt", prompt).put("images", images), token);
    }

    private JSONObject post(String path, JSONObject request, String session) throws Exception {
        HttpsURLConnection conn = (HttpsURLConnection)new URL("https://" + HOST + "/api/" + path).openConnection();
        active = conn;
        try {
            if (closed) throw new Problem("已关闭本次连接。");
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setConnectTimeout(12000);
            conn.setReadTimeout(110000);
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("X-Learning-Client", "1");
            if (!session.isEmpty()) conn.setRequestProperty("Authorization", "Bearer " + session);
            byte[] bytes = request.toString().getBytes(StandardCharsets.UTF_8);
            conn.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream out = conn.getOutputStream()) { out.write(bytes); }
            int status = conn.getResponseCode();
            if (status == 401) {
                if (session.isEmpty()) throw new Problem("账号或密码错误。");
                forget();
                if (path.equals("logout")) return new JSONObject();
                throw new Problem("登录已过期，请在设置里重新登录阿蓝。");
            }
            if (status == 204) return new JSONObject();
            if (status == 429) throw new Problem("请求较多，请稍后重试。");
            if (status == 413 || status == 422) throw new Problem("请检查问题或重新圈选较小的区域。");
            if (status != 200) throw new Problem("阿蓝服务暂时不可用（" + status + "），请稍后重试。");
            try (InputStream in = conn.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                int count;
                while ((count = in.read(buffer)) != -1) {
                    if (count + out.size() > 2_000_000) throw new Problem("响应过长，请缩小选区。");
                    out.write(buffer, 0, count);
                }
                return new JSONObject(out.toString("UTF-8"));
            }
        } finally {
            active = null;
            conn.disconnect();
        }
    }

    void close() {
        closed = true;
        HttpsURLConnection conn = active;
        if (conn != null) conn.disconnect();
    }
}
