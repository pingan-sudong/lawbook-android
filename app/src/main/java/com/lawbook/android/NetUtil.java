package com.lawbook.android;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public class NetUtil {
    public interface Progress {
        void onProgress(long done, long total);
    }

    public static String get(String url) throws Exception {
        return request(url, "GET", null, 15000, 30000);
    }

    /** 可指定连接/读取超时的 GET（更新清单等小响应使用更短超时，避免长时间卡住）。 */
    public static String get(String url, int connectMs, int readMs) throws Exception {
        return request(url, "GET", null, connectMs, readMs);
    }

    public static String postJson(String url, String json) throws Exception {
        return request(url, "POST", json, 15000, 30000);
    }

    private static String request(String url, String method, String body,
                                  int connectMs, int readMs) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(connectMs);
        c.setReadTimeout(readMs);
        c.setRequestMethod(method);
        c.setRequestProperty("User-Agent", "LawBook-Android/1.0 (Android)");
        c.setRequestProperty("Accept", "application/json,text/plain,*/*");
        if ("POST".equals(method)) {
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json;charset=utf-8");
            byte[] data = body == null ? new byte[0] : body.getBytes(StandardCharsets.UTF_8);
            c.setFixedLengthStreamingMode(data.length);
            OutputStream os = c.getOutputStream();
            os.write(data);
            os.close();
        }
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in == null) throw new Exception("HTTP " + code);
        BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        if (code >= 400) throw new Exception("HTTP " + code + " " + sb);
        return sb.toString();
    }

    /** 下载到文件，支持 302 跳转、进度回调与完整性校验；返回实际写入字节数。 */
    public static long download(String url, File dest, Progress p) throws Exception {
        HttpURLConnection c = null;
        for (int i = 0; i < 5; i++) {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(20000);
            c.setReadTimeout(60000);
            c.setInstanceFollowRedirects(true);
            c.setRequestProperty("User-Agent", "LawBook-Android/1.0");
            int code = c.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = c.getHeaderField("Location");
                if (loc == null) throw new Exception("重定向地址为空");
                url = loc.startsWith("http") ? loc : new URL(new URL(url), loc).toString();
                continue;
            }
            if (code >= 400) throw new Exception("HTTP " + code);
            long total = c.getContentLength();
            InputStream in = c.getInputStream();
            FileOutputStream out = new FileOutputStream(dest);
            byte[] buf = new byte[64 * 1024];
            long done = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                done += n;
                if (p != null) p.onProgress(done, total);
            }
            out.flush();
            out.close();
            in.close();
            if (total > 0 && done != total) {
                throw new Exception("下载不完整：已下载 " + done + " 字节 / 期望 " + total + " 字节");
            }
            return done;
        }
        throw new Exception("重定向次数过多");
    }
}
