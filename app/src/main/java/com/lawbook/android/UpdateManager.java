package com.lawbook.android;

import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** 应用版本更新、离线数据包后台静默更新、本地数据包校验 */
public class UpdateManager {

    public static class AppUpdate {
        public int versionCode;
        public String versionName = "";
        public String changelog = "";
        public String apkUrl = "";
        public List<String> apkUrls = new ArrayList<>();
        public long apkSize = 0;          // 清单期望字节数（0 表示未提供）
        public String apkSha256 = "";     // 清单期望 SHA-256（空表示未提供）
        public boolean force;
        // —— 数据包清单字段 ——
        public String dataVersion = "";
        public String dataUrl = "";
        public String dataSha256 = "";
        public int dataCount = 0;
    }

    public static String updateUrl(Context c) {
        return App.pref(App.KEY_UPDATE_URL, App.DEFAULT_UPDATE_URL);
    }

    /** 清单连接/读取超时（清单仅几百字节，超时宜短，避免弱网长时间转圈）。 */
    private static final int MANIFEST_CONNECT_MS = 8000;
    private static final int MANIFEST_READ_MS = 10000;
    /** 多源并发的整体等待上限。 */
    private static final long MANIFEST_TOTAL_SECONDS = 15;

    /**
     * 拉取更新清单 JSON。多个地址（空格分隔）并发竞速：任一源成功即返回，
     * 不再按顺序把每个慢源都等满；整体最多等待 {@link #MANIFEST_TOTAL_SECONDS} 秒。
     */
    private static JSONObject fetchManifest(Context c) throws Exception {
        List<String> urls = new ArrayList<>();
        String conf = updateUrl(c);
        java.util.StringTokenizer st = new java.util.StringTokenizer(conf == null ? "" : conf);
        while (st.hasMoreTokens()) {
            String u = st.nextToken().trim();
            if (u.startsWith("http")) urls.add(u);
        }
        if (urls.isEmpty()) {
            throw new Exception("请先在设置中填写更新清单地址");
        }

        ExecutorService pool = Executors.newFixedThreadPool(Math.min(2, urls.size()));
        try {
            List<Callable<JSONObject>> tasks = new ArrayList<>();
            for (final String url : urls) {
                tasks.add(() -> {
                    String json = NetUtil.get(url, MANIFEST_CONNECT_MS, MANIFEST_READ_MS);
                    return new JSONObject(json.trim());
                });
            }
            try {
                return pool.invokeAny(tasks, MANIFEST_TOTAL_SECONDS, TimeUnit.SECONDS);
            } catch (TimeoutException te) {
                throw new Exception("更新服务器连接超时（约" + MANIFEST_TOTAL_SECONDS + "秒），请检查网络后重试");
            } catch (ExecutionException ee) {
                Throwable cause = ee.getCause();
                String detail = cause == null ? "" : String.valueOf(cause.getMessage());
                if (cause instanceof java.net.SocketTimeoutException
                        || cause instanceof java.net.ConnectException
                        || cause instanceof java.net.UnknownHostException
                        || cause instanceof java.io.IOException) {
                    throw new Exception("无法连接更新服务器，可能是网络受限或地址暂时不可用"
                            + (detail.isEmpty() ? "" : "（" + detail + "）"));
                }
                throw new Exception("更新清单解析失败" + (detail.isEmpty() ? "" : "：" + detail));
            }
        } finally {
            pool.shutdownNow();
        }
    }

    public static AppUpdate checkAppUpdate(Context c) throws Exception {
        JSONObject o = fetchManifest(c);
        AppUpdate u = new AppUpdate();
        u.versionCode = o.optInt("versionCode", 0);
        u.versionName = o.optString("versionName", "");
        u.changelog = o.optString("changelog", "");
        u.apkUrl = o.optString("apkUrl", "");
        u.apkUrls = toStringList(o.optJSONArray("apkUrls"), u.apkUrl);
        u.apkSize = o.optLong("apkSize", 0);
        u.apkSha256 = o.optString("apkSha256", "");
        u.force = o.optBoolean("force", false);
        if (u.versionCode <= 0 || u.apkUrls.isEmpty()) throw new Exception("清单字段不完整");
        return u;
    }

    /** 读取 URL 数组；缺省时用单个兜底地址。 */
    private static List<String> toStringList(JSONArray arr, String fallback) {
        List<String> list = new ArrayList<>();
        if (arr != null) {
            for (int i = 0; i < arr.length(); i++) {
                String s = arr.optString(i, "");
                if (s.startsWith("http")) list.add(s);
            }
        }
        if (list.isEmpty() && fallback != null && fallback.startsWith("http")) list.add(fallback);
        return list;
    }

    /** 当前是否处于 Wi-Fi（或有线）网络；用于仅 Wi-Fi 后台下载判断。 */
    private static boolean isWifiOrUnmetered(Context c) {
        try {
            ConnectivityManager cm = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return true;
            android.net.Network n = cm.getActiveNetwork();
            if (n == null) return false;
            NetworkCapabilities cap = cm.getNetworkCapabilities(n);
            if (cap == null) return false;
            boolean unmetered = cap.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
            return cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || cap.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
                    || unmetered;
        } catch (Exception e) {
            return true;
        }
    }

    /** 后台检查到的数据包更新结果。 */
    public static class DataUpdate {
        public File db;
        public String dataVersion = "";
    }

    /**
     * 后台静默检查数据包更新。
     * @return 需要安装的结果；无需更新或被网络策略跳过时返回 null。
     * 调用方负责 replaceWith 并回写 KEY_DATA_VERSION。
     */
    public static DataUpdate silentCheckData(Context c, NetUtil.Progress p) throws Exception {
        JSONObject o = fetchManifest(c);
        String dataVersion = o.optString("dataVersion", "");
        String dataUrl = o.optString("dataUrl", "");
        List<String> dataUrls = toStringList(o.optJSONArray("dataUrls"), dataUrl);
        if (dataVersion.length() == 0 || dataUrls.isEmpty()) {
            return null; // 清单未提供数据包，不更新
        }
        String saved = App.pref(App.KEY_DATA_VERSION,
                LawDb.get(c).meta("data_version", ""));
        if (dataVersion.equals(saved)) {
            return null; // 已是最新
        }
        if (App.prefBool(App.KEY_WIFI_ONLY, true) && !isWifiOrUnmetered(c)) {
            return null; // 蜂窝网络，跳过后台下载
        }
        File db = downloadDataPack(c, dataUrls, p);
        if (o.optInt("dataCount", 0) > 0) {
            int n = countRows(db);
            int expect = o.optInt("dataCount", 0);
            if (Math.abs(n - expect) * 100 > expect) {
                throw new Exception("数据包条数异常：" + n + " / 清单 " + expect);
            }
        }
        DataUpdate r = new DataUpdate();
        r.db = db;
        r.dataVersion = dataVersion;
        return r;
    }

    /** 按顺序尝试多个下载地址，前一源失败或文件不完整再换下一个；全部失败抛最后异常。 */
    private static File downloadFirst(List<String> urls, File dest, NetUtil.Progress p, long expectSize, long minBytes) throws Exception {
        Exception last = null;
        for (String url : urls) {
            try {
                if (dest.exists()) dest.delete();
                NetUtil.download(url, dest, p);
                long len = dest.exists() ? dest.length() : 0;
                boolean ok = expectSize > 0 ? len == expectSize : len >= minBytes;
                if (ok) return dest;
                last = new Exception("下载文件不完整（" + len + " 字节）");
            } catch (Exception e) {
                last = e;
            }
        }
        throw last != null ? last : new Exception("无可用下载地址");
    }

    /** 下载并校验数据包（支持 .zip 或直接 .db，多源兜底） */
    public static File downloadDataPack(Context c, List<String> urls, NetUtil.Progress p) throws Exception {
        File tmpDir = new File(c.getCacheDir(), "datapack");
        if (!tmpDir.exists()) tmpDir.mkdirs();
        File dl = new File(tmpDir, "download.bin");
        downloadFirst(urls, dl, p, 0, 1024 * 1024);
        File db;
        if (isZip(dl)) {
            db = new File(tmpDir, "laws.db");
            if (db.exists()) db.delete();
            ZipInputStream zis = new ZipInputStream(new java.io.FileInputStream(dl));
            ZipEntry e;
            boolean found = false;
            while ((e = zis.getNextEntry()) != null) {
                if (e.isDirectory()) continue;
                String n = e.getName();
                if (n.endsWith("laws.db") || n.endsWith(".db")) {
                    FileOutputStream fos = new FileOutputStream(db);
                    byte[] buf = new byte[64 * 1024];
                    int len;
                    while ((len = zis.read(buf)) > 0) fos.write(buf, 0, len);
                    fos.close();
                    found = true;
                    break;
                }
            }
            zis.close();
            dl.delete();
            if (!found) throw new Exception("压缩包内未找到 laws.db");
        } else {
            db = new File(tmpDir, "laws.db");
            if (db.exists()) db.delete();
            if (!dl.renameTo(db)) {
                copy(dl, db);
                dl.delete();
            }
        }
        validate(db);
        return db;
    }

    private static boolean isZip(File f) {
        try {
            InputStream in = new java.io.FileInputStream(f);
            int a = in.read(), b = in.read();
            in.close();
            return a == 'P' && b == 'K';
        } catch (Exception e) {
            return false;
        }
    }

    private static void copy(File src, File dst) throws Exception {
        InputStream in = new java.io.FileInputStream(src);
        FileOutputStream out = new FileOutputStream(dst);
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        out.close();
        in.close();
    }

    private static int countRows(File db) throws Exception {
        SQLiteDatabase d = null;
        Cursor c = null;
        try {
            d = SQLiteDatabase.openDatabase(db.getAbsolutePath(), null, SQLiteDatabase.OPEN_READONLY);
            c = d.rawQuery("SELECT COUNT(*) FROM laws", null);
            return c.moveToFirst() ? c.getInt(0) : 0;
        } finally {
            if (c != null) c.close();
            if (d != null) d.close();
        }
    }

    public static void validate(File db) throws Exception {
        if (!db.exists() || db.length() < 1024 * 1024) throw new Exception("数据包不完整");
        SQLiteDatabase d = null;
        Cursor c = null;
        try {
            d = SQLiteDatabase.openDatabase(db.getAbsolutePath(), null, SQLiteDatabase.OPEN_READONLY);
            c = d.rawQuery("SELECT COUNT(*) FROM laws", null);
            int n = c.moveToFirst() ? c.getInt(0) : 0;
            if (n < 100) throw new Exception("数据包内容异常（仅 " + n + " 部）");
        } finally {
            if (c != null) c.close();
            if (d != null) d.close();
        }
    }

    /** 下载新版本 APK 到应用私有缓存目录，多源兜底；按清单大小与哈希做完整性校验。 */
    public static File downloadApk(Context c, AppUpdate u, NetUtil.Progress p) throws Exception {
        File dir = new File(c.getCacheDir(), "apk");
        if (!dir.exists()) dir.mkdirs();
        File apk = new File(dir, "lawbook-update.apk");
        downloadFirst(u.apkUrls, apk, p, u.apkSize, 1024 * 1024);
        if (u.apkSha256 != null && !u.apkSha256.isEmpty()) {
            String actual = sha256(apk);
            if (!actual.equalsIgnoreCase(u.apkSha256)) {
                if (apk.exists()) apk.delete();
                throw new Exception("安装包校验未通过（哈希不一致），请重新下载");
            }
        }
        return apk;
    }

    /** 计算文件 SHA-256（小写十六进制）。 */
    private static String sha256(File f) throws Exception {
        java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
        InputStream in = new java.io.FileInputStream(f);
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) md.update(buf, 0, n);
        in.close();
        StringBuilder sb = new StringBuilder();
        for (byte b : md.digest()) sb.append(String.format("%02x", b));
        return sb.toString();
    }

    /** 拉起系统安装界面安装 APK（仍需用户在安装界面对确认，不做静默安装）。 */
    public static void installApk(Context c, File apk) {
        Uri uri = LawFileProvider.uriForCache(apk);
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(uri, "application/vnd.android.package-archive");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        c.startActivity(i);
    }
}
