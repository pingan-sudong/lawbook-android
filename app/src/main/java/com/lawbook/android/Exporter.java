package com.lawbook.android;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.pdf.PdfDocument;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;

/** 导出 Markdown / PDF，并写入系统“下载”目录 */
public class Exporter {

    private static final char LF = (char) 10;

    public static class Result {
        public Uri uri;
        public String path;
        public String name;
        public long size;
    }

    public static String safeName(String s) {
        if (s == null || s.length() == 0) s = "法律法规";
        StringBuilder sb = new StringBuilder();
        for (char c : s.toCharArray()) {
            if (isInvalidNameChar(c)) sb.append('_');
            else sb.append(c);
        }
        s = sb.toString().trim();
        if (s.length() > 70) s = s.substring(0, 70);
        return s;
    }

    private static boolean isInvalidNameChar(char c) {
        return c == (char) 92 || c == '/' || c == ':' || c == '*' || c == '?' || c == '"'
                || c == '<' || c == '>' || c == '|' || c == (char) 13 || c == LF;
    }

    public static String buildMarkdown(Law law) {
        StringBuilder sb = new StringBuilder();
        sb.append("# ").append(law.title).append(LF).append(LF);
        if (law.office != null && law.office.length() > 0)
            sb.append("- 发布机关：").append(law.office).append(LF);
        if (law.docNumber != null && law.docNumber.length() > 0)
            sb.append("- 发文文号：").append(law.docNumber).append(LF);
        sb.append("- 类别：").append(law.level);
        if (law.category != null && law.category.length() > 0 && !law.category.equals(law.level))
            sb.append("（").append(law.category).append("）");
        sb.append(LF);
        if (law.publish.length() > 0) sb.append("- 公布日期：").append(law.publish).append(LF);
        if (law.effective.length() > 0) sb.append("- 施行日期：").append(law.effective).append(LF);
        if (law.abolishDate != null && law.abolishDate.length() > 0)
            sb.append("- 废止日期：").append(law.abolishDate).append(LF);
        sb.append("- 时效性：").append(law.status).append(LF);
        if (law.note != null && law.note.length() > 0)
            sb.append("- 效力备注：").append(law.note).append(LF);
        sb.append(LF).append("---").append(LF).append(LF);
        String body = law.content;
        body = body.replace("<!-- INFO END -->", "");
        // 去掉重复的一级标题（手工按行处理，避免正则转义）
        body = dropFirstHeading(body);
        sb.append(body.trim()).append(LF).append(LF);
        sb.append("---").append(LF).append(LF).append("数据来源：国家法律法规数据库/国家规章库（经 LawRefBook/Laws 开源镜像整理）").append(LF);
        return sb.toString();
    }

    private static String dropFirstHeading(String body) {
        String[] lines = body.split(String.valueOf(LF), -1);
        boolean dropped = false;
        StringBuilder out = new StringBuilder();
        for (String line : lines) {
            if (!dropped && line.trim().startsWith("# ")) {
                dropped = true;
                continue;
            }
            out.append(line).append(LF);
        }
        return out.toString();
    }

    public static Result exportMarkdown(Context ctx, Law law) throws Exception {
        String name = safeName(law.title + "(" + law.publish + ")") + ".md";
        byte[] data = buildMarkdown(law).getBytes(StandardCharsets.UTF_8);
        return saveBytes(ctx, name, "text/markdown", data);
    }

    public static Result exportPdf(Context ctx, Law law) throws Exception {
        String name = safeName(law.title + "(" + law.publish + ")") + ".pdf";
        File tmp = new File(ctx.getCacheDir(), "export_" + System.currentTimeMillis() + ".pdf");
        FileOutputStream fos = new FileOutputStream(tmp);
        renderPdf(fos, law);
        fos.close();
        return saveFile(ctx, name, "application/pdf", tmp);
    }

    private static void renderPdf(OutputStream out, Law law) throws Exception {
        final int W = 595, H = 842, M = 52;
        final int contentW = W - M * 2;
        PdfDocument doc = new PdfDocument();

        TextPaint title = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        title.setTypeface(MarkdownUtil.titleTypeface());
        title.setColor(Color.BLACK);
        title.setTextSize(17f);

        TextPaint meta = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        meta.setTypeface(Typeface.SANS_SERIF);
        meta.setColor(Color.parseColor("#555555"));
        meta.setTextSize(9.5f);

        TextPaint body = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        body.setTypeface(Typeface.SANS_SERIF);
        body.setColor(Color.parseColor("#111111"));
        body.setTextSize(11f);

        TextPaint h2 = new TextPaint(body);
        h2.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
        h2.setTextSize(13f);

        TextPaint h3 = new TextPaint(body);
        h3.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
        h3.setTextSize(12f);

        TextPaint quote = new TextPaint(body);
        quote.setColor(Color.parseColor("#666666"));

        TextPaint footer = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        footer.setTypeface(Typeface.SANS_SERIF);
        footer.setColor(Color.parseColor("#999999"));
        footer.setTextSize(8.5f);

        MarkdownUtil.Doc parsed = MarkdownUtil.parse(law.content);
        List<MarkdownUtil.Block> blocks = parsed.blocks;

        int pageNo = 1;
        PdfDocument.Page page = null;
        Canvas canvas = null;
        float y = M;

        // 首页标题与信息
        page = doc.startPage(new PdfDocument.PageInfo.Builder(W, H, pageNo).create());
        canvas = page.getCanvas();
        canvas.drawColor(Color.WHITE);
        StaticLayout tl = new StaticLayout(law.title, title, contentW, Layout.Alignment.ALIGN_NORMAL, 1.25f, 0, false);
        canvas.save();
        canvas.translate(M, y);
        tl.draw(canvas);
        canvas.restore();
        y += tl.getHeight() + 6;
        StringBuilder mi = new StringBuilder();
        if (law.office != null && law.office.length() > 0) mi.append(law.office);
        if (law.docNumber != null && law.docNumber.length() > 0) {
            if (mi.length() > 0) mi.append(" · ");
            mi.append(law.docNumber);
        }
        if (mi.length() > 0) mi.append(" · ");
        mi.append(law.level);
        if (law.category != null && law.category.length() > 0 && !law.category.equals(law.level))
            mi.append(" · ").append(law.category);
        if (law.publish.length() > 0) mi.append(" · 公布 ").append(law.publish);
        if (law.effective.length() > 0) mi.append(" · 施行 ").append(law.effective);
        if (law.abolishDate != null && law.abolishDate.length() > 0)
            mi.append(" · 废止 ").append(law.abolishDate);
        mi.append(" · ").append(law.status);
        canvas.drawText(mi.toString(), M, y + 10, meta);
        y += 18;
        canvas.drawLine(M, y, W - M, y, footer);
        y += 14;

        for (MarkdownUtil.Block b : blocks) {
            String text = b.text;
            if (b.type == MarkdownUtil.Block.RULE) {
                y += 8;
                canvas.drawLine(M, y, W - M, y, footer);
                y += 12;
                continue;
            }
            TextPaint p = body;
            float gap = 7;
            if (b.type == MarkdownUtil.Block.H2) {
                p = h2;
                gap = 9;
                y += 6;
            } else if (b.type == MarkdownUtil.Block.H3) {
                p = h3;
                gap = 8;
                y += 3;
            } else if (b.type == MarkdownUtil.Block.QUOTE) {
                p = quote;
            }
            if (y > H - M - 30) {
                drawFooter(canvas, footer, pageNo, W, H);
                doc.finishPage(page);
                pageNo++;
                page = doc.startPage(new PdfDocument.PageInfo.Builder(W, H, pageNo).create());
                canvas = page.getCanvas();
                canvas.drawColor(Color.WHITE);
                y = M;
            }
            int offset = 0;
            while (offset < text.length()) {
                String remain = text.substring(offset);
                StaticLayout layout = new StaticLayout(remain, p, contentW,
                        Layout.Alignment.ALIGN_NORMAL, 1.5f, 0, false);
                float avail = H - M - 24 - y;
                if (layout.getHeight() <= avail) {
                    canvas.save();
                    canvas.translate(M, y);
                    layout.draw(canvas);
                    canvas.restore();
                    y += layout.getHeight() + gap;
                    break;
                }
                int line = layout.getLineForVertical((int) Math.max(0, avail));
                int endChar = line > 0 ? layout.getLineStart(line) : 0;
                if (endChar <= 0) {
                    drawFooter(canvas, footer, pageNo, W, H);
                    doc.finishPage(page);
                    pageNo++;
                    page = doc.startPage(new PdfDocument.PageInfo.Builder(W, H, pageNo).create());
                    canvas = page.getCanvas();
                    canvas.drawColor(Color.WHITE);
                    y = M;
                    continue;
                }
                canvas.save();
                canvas.clipRect(M, y - 2, W - M, H - M - 24);
                canvas.translate(M, y);
                layout.draw(canvas);
                canvas.restore();
                offset += endChar;
                drawFooter(canvas, footer, pageNo, W, H);
                doc.finishPage(page);
                pageNo++;
                page = doc.startPage(new PdfDocument.PageInfo.Builder(W, H, pageNo).create());
                canvas = page.getCanvas();
                canvas.drawColor(Color.WHITE);
                y = M;
            }
        }

        // 末尾来源说明
        if (y > H - M - 40) {
            drawFooter(canvas, footer, pageNo, W, H);
            doc.finishPage(page);
            pageNo++;
            page = doc.startPage(new PdfDocument.PageInfo.Builder(W, H, pageNo).create());
            canvas = page.getCanvas();
            canvas.drawColor(Color.WHITE);
            y = M;
        }
        y += 10;
        canvas.drawLine(M, y, W - M, y, footer);
        y += 14;
        canvas.drawText("数据来源：国家法律法规数据库/国家规章库（经 LawRefBook/Laws 镜像整理）", M, y, footer);
        drawFooter(canvas, footer, pageNo, W, H);
        doc.finishPage(page);

        doc.writeTo(out);
        doc.close();
    }

    private static void drawFooter(Canvas c, Paint p, int no, int W, int H) {
        c.drawText("中国法律手册 · 第 " + no + " 页", W / 2f - 40, H - 24, p);
    }

    private static Result saveBytes(Context ctx, String name, String mime, byte[] data) throws Exception {
        File tmp = new File(ctx.getCacheDir(), "export_" + System.currentTimeMillis());
        FileOutputStream fos = new FileOutputStream(tmp);
        fos.write(data);
        fos.close();
        Result r = saveFile(ctx, name, mime, tmp);
        tmp.delete();
        return r;
    }

    private static Result saveFile(Context ctx, String name, String mime, File src) throws Exception {
        Result r = new Result();
        r.name = name;
        r.size = src.length();
        if (Build.VERSION.SDK_INT >= 29) {
            ContentResolver resolver = ctx.getContentResolver();
            ContentValues v = new ContentValues();
            v.put(MediaStore.Downloads.DISPLAY_NAME, name);
            v.put(MediaStore.Downloads.MIME_TYPE, mime);
            v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/中国法律手册");
            v.put(MediaStore.Downloads.IS_PENDING, 1);
            Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (uri == null) throw new Exception("无法创建下载文件");
            OutputStream os = resolver.openOutputStream(uri);
            copy(src, os);
            os.close();
            v.clear();
            v.put(MediaStore.Downloads.IS_PENDING, 0);
            resolver.update(uri, v, null, null);
            r.uri = uri;
            r.path = "下载/中国法律手册/" + name;
            return r;
        }
        File dir = new File(Environment.getExternalStoragePublicDirectory(
                Environment.DIRECTORY_DOWNLOADS), "中国法律手册");
        if (!dir.exists()) dir.mkdirs();
        File dst = new File(dir, name);
        FileOutputStream os = new FileOutputStream(dst);
        copy(src, os);
        os.close();
        r.uri = LawFileProvider.uriForDownload(dst);
        r.path = dst.getAbsolutePath();
        return r;
    }

    private static void copy(File src, OutputStream os) throws Exception {
        FileInputStream in = new FileInputStream(src);
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
        in.close();
    }
}
