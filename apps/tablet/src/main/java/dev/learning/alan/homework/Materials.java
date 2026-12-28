package dev.learning.alan.homework;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.pdf.PdfRenderer;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.UUID;
import java.util.zip.ZipFile;


final class Materials {
    private static final long LIMIT = 128L * 1024 * 1024;
    private static final long SLIDE_LIMIT = 48L * 1024 * 1024;
    private final ContentResolver resolver;
    private final File dir;
    private final LinkedHashMap<String, byte[]> previews = new LinkedHashMap<>();

    Materials(Context app) {
        this(app, new File(app.getFilesDir(), "materials"));
    }

    Materials(Context app, File location) {
        resolver = app.getContentResolver();
        dir = location;
    }

    private String name(Uri uri, String fallback) {
        try (Cursor c = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && !c.isNull(0)) {
                String value = c.getString(0).replaceAll("[\\p{Cc}\\p{Cf}]", "").trim();
                if (!value.isEmpty()) return value.substring(0, Math.min(240, value.length()));
            }
        } catch (RuntimeException ignore) { /* Some providers omit the name. */ }
        return fallback;
    }

    private static long copy(InputStream input, OutputStream out, long limit) throws IOException {
        if (input == null || out == null) throw new IOException();
        long bytes = 0;
        byte[] buffer = new byte[64 * 1024];
        for (int n; (n = input.read(buffer)) >= 0;) {
            bytes += n;
            if (bytes > limit) throw new Problem("文件超过 128 MB，请先拆分或压缩资料。");
            out.write(buffer, 0, n);
        }
        if (bytes == 0) throw new Problem("选中的文件是空文件。");
        out.flush();
        return bytes;
    }

    JSONObject pick(Uri uri) throws Exception {
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException();
        String title = name(uri, "导入资料");
        File tmp = File.createTempFile("read-", ".part", dir);
        try {
            long size;
            try (InputStream in = resolver.openInputStream(uri); FileOutputStream out = new FileOutputStream(tmp)) {
                size = copy(in, out, LIMIT);
                out.getFD().sync();
            }
            byte[] header = new byte[1024];
            int read;
            try (InputStream in = new FileInputStream(tmp)) { read = in.read(header); }
            int count = 1;
            String kind;
            if (new String(header, 0, read, StandardCharsets.ISO_8859_1).contains("%PDF-")) {
                kind = "pdf";
                try (PdfRenderer doc = pdf(tmp)) {
                    count = doc.getPageCount();
                    if (count < 1) throw new IOException();
                } catch (Exception bad) { throw new Problem("PDF 已加密或损坏，请使用可正常打开的未加密版本。"); }
            } else if (header[0] == 'P' && header[1] == 'K') {
                kind = "pptx";
                try (ZipFile zip = new ZipFile(tmp)) {
                    if (zip.getEntry("ppt/presentation.xml") == null) throw new Problem("请选择 PowerPoint 幻灯片。");
                }
            } else if (header[0] == (byte) 0xd0 && header[1] == (byte) 0xcf &&
                       header[2] == 0x11 && header[3] == (byte) 0xe0) {
                kind = "ppt";
            } else {
                kind = "image";
                bounds(tmp);
            }
            if (kind.startsWith("ppt") && size > SLIDE_LIMIT) {
                throw new Problem("幻灯片超过 48 MB，请拆分课件或先另存为 PDF。");
            }
            String id = UUID.randomUUID() + "." + kind;
            File dest = new File(dir, id);
            if (!tmp.renameTo(dest)) throw new IOException();
            return new JSONObject().put("id", id).put("kind", kind).put("name", title).put("count", count);
        } finally {
            if (tmp.exists()) tmp.delete();
        }
    }

    private File owned(String id, boolean slides) throws Problem {
        if (id == null || !id.matches("[0-9a-f-]{36}\\." + (slides ? "pptx?" : "(pdf|image)"))) {
            throw new Problem("资料编号无效，请重新导入。");
        }
        File file = new File(dir, id);
        if (!file.isFile()) throw new Problem("这份资料已不可用，请重新导入。");
        return file;
    }

    InputStream openSlides(String id) throws IOException { return new FileInputStream(owned(id, true)); }

    // Use same-origin image requests instead of base64 in a multi-megabyte JS expression.
    // The active page and its predecessor suffice for reloads while the next page renders.
    private synchronized String keepPreview(byte[] jpeg) {
        String token = UUID.randomUUID() + ".jpg";
        previews.put(token, jpeg);
        while (previews.size() > 2) previews.remove(previews.keySet().iterator().next());
        return "/pages/" + token;
    }

    synchronized InputStream openPreview(String token) throws IOException {
        byte[] bytes = previews.get(token);
        if (bytes == null) throw new IOException();
        return new ByteArrayInputStream(bytes);
    }
    JSONObject binary(String id) throws Exception {
        owned(id, true);
        return new JSONObject().put("url", "/materials/" + id);
    }

    private static PdfRenderer pdf(File file) throws IOException {
        ParcelFileDescriptor fd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
        try { return new PdfRenderer(fd); }
        catch (IOException | RuntimeException e) { fd.close(); throw e; }
    }

    private static BitmapFactory.Options bounds(File file) throws Problem {
        BitmapFactory.Options b = new BitmapFactory.Options();
        b.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(file.getPath(), b);
        if (b.outWidth <= 0 || b.outHeight <= 0)
            throw new Problem("无法识别这份资料。请选择 PDF、PPT、PPTX 或可读取的图片。");
        return b;
    }

    private static int orientation(File file) {
        try {
            return new ExifInterface(file.getAbsolutePath()).getAttributeInt(
                    ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
        } catch (Exception e) { return ExifInterface.ORIENTATION_NORMAL; }
    }

    private static Bitmap image(File file, int width) throws Exception {
        int exif = orientation(file);
        boolean turned = exif >= 5 && exif <= 8;
        BitmapFactory.Options b = bounds(file);
        double ratio = scale(turned ? b.outHeight : b.outWidth, turned ? b.outWidth : b.outHeight, width);
        // Decode downsampled from disk before transforming, never at full camera resolution.
        int sample = 1;
        while (sample < 65536 && (sample * 2 <= 1.0 / ratio ||
                (double) b.outWidth * b.outHeight / sample / sample > 6_500_000)) sample *= 2;
        BitmapFactory.Options opts = new BitmapFactory.Options();
        opts.inSampleSize = sample;
        Bitmap decoded = BitmapFactory.decodeFile(file.getPath(), opts);
        if (decoded == null) throw new IOException();
        Matrix transform = new Matrix();
        switch (exif) {
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL: transform.setScale(-1, 1); break;
            case ExifInterface.ORIENTATION_ROTATE_180: transform.setRotate(180); break;
            case ExifInterface.ORIENTATION_FLIP_VERTICAL: transform.setScale(1, -1); break;
            case ExifInterface.ORIENTATION_TRANSPOSE: transform.setRotate(90); transform.postScale(-1, 1); break;
            case ExifInterface.ORIENTATION_ROTATE_90: transform.setRotate(90); break;
            case ExifInterface.ORIENTATION_TRANSVERSE: transform.setRotate(270); transform.postScale(-1, 1); break;
            case ExifInterface.ORIENTATION_ROTATE_270: transform.setRotate(270); break;
        }
        float s = (float) Math.min(1.0, ratio * sample);
        transform.postScale(s, s);
        Bitmap result = Bitmap.createBitmap(decoded, 0, 0, decoded.getWidth(), decoded.getHeight(), transform, true);
        if (result != decoded) decoded.recycle();
        return result;
    }

    private static double scale(int w, int h, int width) {
        double fit = Math.min((double) width / Math.max(1, w), 3600.0 / Math.max(1, h));
        return Math.min(fit, Math.sqrt(4_300_000.0 / Math.max(1.0, (double) w * h)));
    }

    JSONObject page(String id, int number, int width) throws Exception {
        File file = owned(id, false);
        width = Math.min(3000, Math.max(320, width));
        Bitmap bitmap = null;
        try {
            if (id.endsWith(".pdf")) {
                try (PdfRenderer doc = pdf(file)) {
                    if (number < 1 || number > doc.getPageCount()) throw new Problem("页码不在这份 PDF 的范围内。");
                    try (PdfRenderer.Page page = doc.openPage(number - 1)) {
                        int w = page.getWidth(), h = page.getHeight();
                        double scale = scale(w, h, width);
                        bitmap = Bitmap.createBitmap(Math.max(1, (int) Math.round(w * scale)),
                                Math.max(1, (int) Math.round(h * scale)), Bitmap.Config.ARGB_8888);
                        bitmap.eraseColor(Color.WHITE);
                        page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                    }
                }
            } else {
                bitmap = image(file, width);
                if (bitmap.hasAlpha()) {
                    Bitmap bg = Bitmap.createBitmap(bitmap.getWidth(), bitmap.getHeight(), Bitmap.Config.ARGB_8888);
                    bg.eraseColor(Color.WHITE);
                    new android.graphics.Canvas(bg).drawBitmap(bitmap, 0f, 0f, null);
                    bitmap.recycle();
                    bitmap = bg;
                }
            }
            ByteArrayOutputStream encoded = new ByteArrayOutputStream();
            if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 92, encoded)) throw new IOException();
            String url = keepPreview(encoded.toByteArray());
            return new JSONObject().put("url", url).put("width", bitmap.getWidth()).put("height", bitmap.getHeight());
        } finally { if (bitmap != null) bitmap.recycle(); }
    }

    JSONObject savePdf(File tmp, Uri uri, String filename) throws Exception {
        try (FileInputStream source = new FileInputStream(tmp); OutputStream out = resolver.openOutputStream(uri, "wt")) {
            copy(source, out, Long.MAX_VALUE);
        }
        return new JSONObject().put("name", name(uri, filename));
    }
}
