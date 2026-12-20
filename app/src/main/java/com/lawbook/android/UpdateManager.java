package com.lawbook.android;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** 应用版本更新、官方法规更新检查、离线数据包更新 */
public class UpdateManager {

    public static class AppUpdate {
        public int versionCode;
        public String versionName = "";
        public String changelog = "";
        public String apkUrl = "";
        public boolean force;
    }

    public static class OfficialLaw {
        public String id;
        public String title;
        public String publish;
        public String office;
        public String type;
    }

    public static class OfficialResult {
        public int total;
        public List<OfficialLaw> list = new ArrayList<>();
    }

    public static String updateUrl(Context c) {
        return App.pref(App.KEY_UPDATE_URL, App.DEFAULT_UPDATE_URL);
    }

    public static AppUpdate checkAppUpdate(Context c) throws Exception {
        String conf = updateUrl(c);
        Exception last = null;
        java.util.StringTokenizer st = new java.util.StringTokenizer(conf == null ? "" : conf);
        while (st.hasMoreTokens()) {
            String u0 = st.nextToken().trim();
            if (!u0.startsWith("http")) continue;
            try {
                String json = NetUtil.get(u0);
                JSONObject o = new JSONObject(json.trim());
                AppUpdate u = new AppUpdate();
                u.versionCode = o.optInt("versionCode", 0);
                u.versionName = o.optString("versionName", "");
                u.changelog = o.optString("changelog", "");
                u.apkUrl = o.optString("apkUrl", "");
                u.force = o.optBoolean("force", false);
                if (u.versionCode <= 0 || u.apkUrl.length() == 0) throw new Exception("清单字段不完整");
                return u;
            } catch (Exception e) {
                last = e;
            }
        }
        throw last != null ? last : new Exception("请先在设置中填写更新清单地址");
    }

    /** 直接查询国家法律法规数据库（flk.npc.gov.cn）的官方接口，返回指定日期之后公布/修改的法规 */
    public static OfficialResult checkOfficial(String sinceDate) throws Exception {
        String today = new SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(new Date());
        JSONObject req = new JSONObject();
        req.put("searchContent", "");
        req.put("searchRange", 1);
        req.put("searchType", 2);
        req.put("pageNum", 1);
        req.put("pageSize", 100);
        JSONArray range = new JSONArray();
        range.put(sinceDate);
        range.put(today);
        req.put("gbrq", range);
        req.put("sxx", new JSONArray());
        String resp = NetUtil.postJson("https://flk.npc.gov.cn/law-search/search/list", req.toString());
        JSONObject o = new JSONObject(resp);
        OfficialResult r = new OfficialResult();
        r.total = o.optInt("total", 0);
        JSONArray rows = o.optJSONArray("rows");
        if (rows != null) {
            for (int i = 0; i < rows.length(); i++) {
                JSONObject x = rows.optJSONObject(i);
                if (x == null) continue;
                OfficialLaw l = new OfficialLaw();
                l.id = x.optString("bbbs");
                l.title = stripTags(x.optString("title"));
                l.publish = x.optString("gbrq");
                l.office = x.optString("zdjgName");
                l.type = x.optString("flxz");
                r.list.add(l);
            }
        }
        return r;
    }

    /** 去掉 <tag> 形式的 HTML 标签 */
    private static String stripTags(String s) {
        if (s == null) return "";
        StringBuilder out = new StringBuilder();
        int i = 0;
        while (i < s.length()) {
            if (s.charAt(i) == '<') {
                int end = s.indexOf('>', i);
                if (end > i) {
                    i = end + 1;
                    continue;
                }
            }
            out.append(s.charAt(i));
            i++;
        }
        return out.toString();
    }

    /** 下载并校验数据包（支持 .zip 或直接 .db） */
    public static File downloadDataPack(Context c, String url, NetUtil.Progress p) throws Exception {
        File tmpDir = new File(c.getCacheDir(), "datapack");
        if (!tmpDir.exists()) tmpDir.mkdirs();
        File dl = new File(tmpDir, "download.bin");
        if (dl.exists()) dl.delete();
        NetUtil.download(url, dl, p);
        File db;
        if (url.toLowerCase(Locale.ROOT).endsWith(".zip") || isZip(dl)) {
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

    private static void validate(File db) throws Exception {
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
}
