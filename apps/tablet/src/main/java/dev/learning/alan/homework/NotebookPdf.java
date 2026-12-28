package dev.learning.alan.homework;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.pdf.PdfDocument;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.util.Locale;

import dev.learning.alan.homework.MainActivity.Problem;

/** Draw the submitted pages directly in PDF coordinates. No screenshots, UI or question panes. */
final class NotebookPdf {
    private static final int W = 840, H = 1188;

    static String safeName(String original) {
        String name = original.replaceAll("[\\p{Cc}\\\\/:*?\"<>|]", "_").trim();
        if (name.toLowerCase(Locale.ROOT).endsWith(".pdf")) name = name.substring(0, name.length() - 4);
        if (name.isEmpty()) name = "我的作业";
        return name.substring(0, Math.min(name.length(), 76)) + ".pdf";
    }

    static File prepare(File cache, JSONArray pages) throws Exception {
        if (pages.length() < 1) throw new Problem("请至少选择一页作业。");
        if (pages.length() > 200) throw new Problem("一次最多导出 200 页，请分批保存。");
        File file = File.createTempFile("alan-", ".pdf", cache);
        boolean written = false;
        try {
            PdfDocument document = new PdfDocument();
            try {
                for (int n = 0; n < pages.length(); n++) {
                    PdfDocument.Page page = document.startPage(new PdfDocument.PageInfo.Builder(595, 842, n + 1).create());
                    try {
                        Canvas canvas = page.getCanvas();
                        canvas.scale(595f / W, 842f / H);
                        render(canvas, pages.getJSONObject(n));
                    } finally { document.finishPage(page); }
                }
                try (FileOutputStream stream = new FileOutputStream(file)) {
                    document.writeTo(stream);
                    stream.getFD().sync();
                }
            } finally { document.close(); }
            written = true;
            return file;
        } finally {
            if (!written) file.delete();
        }
    }

    private static void render(Canvas canvas, JSONObject page) throws Exception {
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        canvas.drawColor(Color.WHITE);
        String paper = page.optString("paper", "plain");
        if (paper.equals("dots")) {
            paint.setColor(0xffcfd9e7);
            for (int y = 12; y < H; y += 24)
                for (int x = 12; x < W; x += 24)
                    canvas.drawCircle(x, y, 1.18f, paint);
        } else if (paper.equals("grid") || paper.equals("line")) {
            boolean grid = paper.equals("grid");
            int step = grid ? 36 : 48;
            paint.setColor(grid ? 0xffdbe4ec : 0xffd3dfef);
            paint.setStrokeWidth(grid ? 1f : 1.25f);
            if (grid) {
                for (int x = 0; x <= W; x += step) canvas.drawLine(x, 0, x, H, paint);
            }
            for (int y = 0; y <= H; y += step) canvas.drawLine(0, y, W, y, paint);
        }
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
        Path path = new Path();
        JSONArray strokes = page.getJSONArray("strokes");
        for (int n = 0; n < strokes.length(); n++) {
            JSONObject stroke = strokes.getJSONObject(n);
            JSONArray points = stroke.getJSONArray("points");
            if (points.length() == 0) continue;
            paint.setColor(Color.parseColor(stroke.optString("color", "#162f50")));
            float width = Math.max(.1f, Math.min(200f, (float) stroke.optDouble("width", 3)));
            paint.setStrokeWidth(width);
            JSONArray first = points.getJSONArray(0);
            float x = (float) first.getDouble(0), y = (float) first.getDouble(1);
            if (points.length() == 1) {
                paint.setStyle(Paint.Style.FILL);
                canvas.drawCircle(x, y, width / 2, paint);
                continue;
            }
            paint.setStyle(Paint.Style.STROKE);
            path.rewind();
            path.moveTo(x, y);
            for (int i = 1; i < points.length(); i++) {
                JSONArray point = points.getJSONArray(i);
                float nx = (float) point.getDouble(0), ny = (float) point.getDouble(1);
                path.quadTo(x, y, (x + nx) / 2, (y + ny) / 2);
                x = nx;
                y = ny;
            }
            path.lineTo(x, y);
            canvas.drawPath(path, paint);
        }
    }

    private NotebookPdf() {}
}
