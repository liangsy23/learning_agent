package dev.learning.alan.homework;

import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.system.Os;
import android.system.OsConstants;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import dev.learning.alan.homework.MainActivity.Problem;

/** A single authenticated local peer, one explicit request at a time. No replay. */
public final class VaultPipe {
    private static final String NAME = "dev.learning.alan.homework.vault.v1";
    private static final String LOST = "电脑连接已断开，请先检查本次用量。不会自动重试。";
    private final Object lock = new Object();
    private LocalServerSocket listener;
    private LocalSocket peer;
    private boolean closed, linked, available;
    private Pending pending;

    private static final class Pending {
        final String id = UUID.randomUUID().toString();
        final CountDownLatch done = new CountDownLatch(1);
        JSONObject reply;
    }

    private final Runnable changed;
    VaultPipe(Runnable changed) {
        this.changed = changed;
        runAsync("alan-vault-accept", this::listen);
    }

    private static void runAsync(String name, Runnable work) {
        Thread thread = new Thread(work, name);
        thread.setDaemon(true);
        thread.start();
    }

    boolean connected() { synchronized (lock) { return linked; } }
    boolean ready() { synchronized (lock) { return linked && available; } }

    private void listen() {
        try (LocalServerSocket server = new LocalServerSocket(NAME)) {
            synchronized (lock) {
                if (closed) return;
                listener = server;
            }
            while (true) {
                synchronized (lock) { if (closed) return; }
                LocalSocket socket = server.accept();
                try {
                    int uid = socket.getPeerCredentials().getUid();
                    if (uid != 2000 && uid != 0) continue;
                    synchronized (lock) {
                        if (closed) return;
                        peer = socket;
                    }
                    serve(socket);
                } catch (Exception ignored) {
                    // Disconnect invalid or interrupted sessions without logging data.
                } finally {
                    disconnect(socket);
                }
            }
        } catch (Exception ignored) {
            // An unavailable bridge never disables the offline workbook.
        } finally {
            synchronized (lock) { listener = null; }
        }
    }

    private void serve(LocalSocket socket) throws Exception {
        socket.setSoTimeout(10000);
        InputStream in = new BufferedInputStream(socket.getInputStream(), 8192);
        JSONObject hello = read(in, 4096);
        if (!"hello".equals(hello.optString("kind")) || !(hello.opt("ready") instanceof Boolean)) return;
        socket.setSoTimeout(0);
        write(socket, "{\"kind\":\"ready\"}");
        synchronized (lock) {
            if (closed || peer != socket) return;
            linked = true;
            available = hello.getBoolean("ready");
        }
        changed.run();
        while (true) {
            JSONObject msg = read(in, 2_000_000);
            if ("status".equals(msg.optString("kind"))) {
                if (!(msg.opt("ready") instanceof Boolean)) continue;
                synchronized (lock) {
                    if (peer != socket || closed) return;
                    available = msg.getBoolean("ready");
                }
                changed.run();
                write(socket, "{\"kind\":\"status\"}");
                continue;
            }
            synchronized (lock) {
                if (peer != socket || closed) return;
                if (pending == null || !pending.id.equals(msg.optString("id"))) continue;
                pending.reply = msg;
                pending.done.countDown();
                pending = null;
            }
        }
    }

    private static JSONObject read(InputStream in, int limit) throws Exception {
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        for (int b; (b = in.read()) != -1;) {
            if (b == '\n') return new JSONObject(buf.toString("UTF-8"));
            if (buf.size() >= limit) throw new IOException();
            buf.write(b);
        }
        throw new IOException();
    }

    private static void write(LocalSocket socket, String line) throws IOException {
        OutputStream out = socket.getOutputStream();
        synchronized (out) {
            out.write((line + "\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
        }
    }

    JSONObject ask(String prompt, JSONArray images, boolean grade, boolean recheck) throws Exception {
        if (prompt == null || prompt.trim().isEmpty() || prompt.length() > 5000
                || images == null || images.length() > 2) throw new Problem("请检查提问文字和截图。");
        if (recheck && (grade || images.length() != 1)) throw new Problem("复查需要单独发送一步的截图。");
        final LocalSocket socket;
        final Pending job = new Pending();
        synchronized (lock) {
            if (closed || !linked || !available || peer == null) throw new Problem("电脑接口尚未就绪，本次没有发送。");
            if (pending != null) throw new Problem("已有问题正在处理，请勿重复发送。");
            socket = peer;
            pending = job;
        }
        try {
            // The deadline also covers a stalled write. The worker is bound to
            // this exact socket, even if a new peer connects later.
            runAsync("alan-vault-write", () -> {
                try {
                    String line = new JSONObject().put("kind", "ask").put("id", job.id)
                            .put("prompt", prompt).put("images", images)
                            .put("grade", grade).put("recheck", recheck).toString();
                    synchronized (lock) {
                        if (closed || peer != socket || pending != job) return;
                    }
                    write(socket, line);
                } catch (Exception ignored) { disconnect(socket); }
            });
            if (!job.done.await(135, TimeUnit.SECONDS)) {
                disconnect(socket);
                throw new Problem("响应超时，请先查看用量。不会自动重试。");
            }
        } catch (InterruptedException e) {
            disconnect(socket);
            Thread.currentThread().interrupt();
            throw new Problem(LOST);
        }
        JSONObject reply = job.reply;
        if (reply == null) throw new Problem(LOST);
        if (!Boolean.TRUE.equals(reply.opt("ok"))) {
            String reason = reply.optString("error", "");
            // Never pass through wire dumps, credentials or long exception details.
            if (!reason.matches("[\\u3400-\\u9fff0-9 A-Za-z。，、；：！？（）()·.%-]{1,160}")
                    || reason.matches(".*[A-Za-z0-9_-]{21,}.*") || reason.contains("sk-"))
                reason = "电脑接口未能完成请求，请检查服务状态与用量。";
            throw new Problem(reason);
        }
        if (!(reply.opt("text") instanceof String) || reply.getString("text").trim().isEmpty())
            throw new Problem("未收到有效回答，请先检查用量。");
        JSONObject result = new JSONObject().put("text", reply.getString("text"))
                .put("limited", reply.optBoolean("limited", false));
        for (String field : new String[]{"input", "output"}) {
            long value = reply.optLong(field, -1);
            if (value >= 0) result.put(field, value);
        }
        return result;
    }

    private void disconnect(LocalSocket socket) {
        boolean notify = false;
        synchronized (lock) {
            if (peer == socket) {
                notify = linked && !closed;
                peer = null;
                linked = available = false;
                if (pending != null) pending.done.countDown();
                pending = null;
            }
        }
        stop(socket);
        if (notify) changed.run();
    }

    private static void stop(LocalSocket socket) {
        try { Os.shutdown(socket.getFileDescriptor(), OsConstants.SHUT_RDWR); } catch (Exception ignored) {}
        try { socket.close(); } catch (Exception ignored) {}
    }

    void close() {
        LocalServerSocket server;
        LocalSocket current;
        synchronized (lock) {
            closed = true;
            linked = available = false;
            server = listener;
            current = peer;
        }
        if (server != null) {
            try { Os.shutdown(server.getFileDescriptor(), OsConstants.SHUT_RDWR); } catch (Exception ignored) {}
            try { server.close(); } catch (Exception ignored) {}
        }
        if (current != null) disconnect(current);
    }
}
