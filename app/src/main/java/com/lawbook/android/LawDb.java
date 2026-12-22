package com.lawbook.android;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * 离线法规库。首次启动时把 assets/laws.db 复制到应用私有目录，之后只读打开。
 */
public class LawDb {
    private static final String TAG = "LawDb";
    private static final String DB_NAME = "laws.db";
    private static LawDb instance;

    private SQLiteDatabase db;
    private File dbFile;
    private final Context ctx;

    private LawDb(Context c) {
        this.ctx = c.getApplicationContext();
    }

    public static synchronized LawDb get(Context c) {
        if (instance == null) instance = new LawDb(c);
        return instance;
    }

    public File getFile() {
        return dbFile == null ? new File(ctx.getFilesDir(), DB_NAME) : dbFile;
    }

    /** 打开数据库；首次启动会复制内置库。务必在子线程调用。 */
    public synchronized SQLiteDatabase open() {
        if (db != null && db.isOpen()) return db;
        dbFile = new File(ctx.getFilesDir(), DB_NAME);
        if (!dbFile.exists() || dbFile.length() < 1024 * 1024) {
            copyAsset();
        }
        db = SQLiteDatabase.openDatabase(dbFile.getAbsolutePath(), null,
                SQLiteDatabase.OPEN_READONLY);
        try {
            db.execSQL("PRAGMA mmap_size=268435456");
            db.execSQL("PRAGMA cache_size=-16000");
        } catch (Exception ignore) {
        }
        return db;
    }

    private void copyAsset() {
        File tmp = new File(ctx.getFilesDir(), DB_NAME + ".tmp");
        try {
            InputStream in = ctx.getAssets().open(DB_NAME);
            OutputStream out = new FileOutputStream(tmp);
            byte[] buf = new byte[128 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            out.flush();
            out.close();
            in.close();
            if (dbFile.exists()) dbFile.delete();
            if (!tmp.renameTo(dbFile)) {
                // rename 失败时退化为流复制
                copyFile(tmp, dbFile);
                tmp.delete();
            }
        } catch (Exception e) {
            Log.e(TAG, "copy db failed", e);
            throw new RuntimeException("内置法规库复制失败：" + e.getMessage(), e);
        } finally {
            if (tmp.exists()) tmp.delete();
        }
    }

    private static void copyFile(File src, File dst) throws Exception {
        InputStream in = new java.io.FileInputStream(src);
        OutputStream out = new FileOutputStream(dst);
        byte[] buf = new byte[128 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        out.close();
        in.close();
    }

    public synchronized void close() {
        if (db != null) {
            try {
                db.close();
            } catch (Exception ignore) {
            }
            db = null;
        }
    }

    /** 替换为新数据库文件（数据包更新后调用） */
    public synchronized void replaceWith(File newDb) throws Exception {
        close();
        File target = new File(ctx.getFilesDir(), DB_NAME);
        File bak = new File(ctx.getFilesDir(), DB_NAME + ".bak");
        if (bak.exists()) bak.delete();
        if (target.exists() && !target.renameTo(bak)) {
            copyFile(target, bak);
            target.delete();
        }
        try {
            copyFile(newDb, target);
        } catch (Exception e) {
            if (bak.exists()) {
                try {
                    copyFile(bak, target);
                } catch (Exception ignore) {
                }
            }
            throw e;
        }
        File wal = new File(ctx.getFilesDir(), DB_NAME + "-wal");
        File shm = new File(ctx.getFilesDir(), DB_NAME + "-shm");
        File journal = new File(ctx.getFilesDir(), DB_NAME + "-journal");
        if (wal.exists()) wal.delete();
        if (shm.exists()) shm.delete();
        if (journal.exists()) journal.delete();
        if (bak.exists()) bak.delete();
    }

    /** 反斜杠字符（用 char 码构造，避免源码转义歧义） */
    private static final String BS = String.valueOf((char) 92);

    private static String escapeLike(String kw) {
        return kw.replace(BS, BS + BS).replace("%", BS + "%").replace("_", BS + "_");
    }

    private String where(String kw, String level, List<String> args) {
        StringBuilder w = new StringBuilder("1=1");
        if (level != null && level.length() > 0) {
            w.append(" AND level=?");
            args.add(level);
        }
        if (kw != null && kw.length() > 0) {
            w.append(" AND (title LIKE ? ESCAPE '").append(BS)
             .append("' OR content LIKE ? ESCAPE '").append(BS).append("')");
            String like = "%" + escapeLike(kw) + "%";
            args.add(like);
            args.add(like);
        }
        return w.toString();
    }

    /** 分页查询（不含全文，保证列表流畅） */
    public List<Law> page(String kw, String level, int offset, int limit) {
        List<Law> out = new ArrayList<>();
        try {
            List<String> args = new ArrayList<>();
            String w = where(kw, level, args);
            String order;
            if (kw != null && kw.length() > 0) {
                order = "CASE WHEN title LIKE ? ESCAPE '" + BS + "' THEN 0 ELSE 1 END, publish DESC, title";
                args.add("%" + escapeLike(kw) + "%");
            } else {
                order = "publish DESC, title";
            }
            args.add(String.valueOf(limit));
            args.add(String.valueOf(offset));
            Cursor c = open().rawQuery(
                    "SELECT _id,title,level,category,office,doc_number,publish,effective,abolish_date,status,note FROM laws WHERE "
                            + w + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                    args.toArray(new String[0]));
            while (c.moveToNext()) {
                Law l = new Law();
                l.id = c.getLong(0);
                l.title = nvl(c.getString(1));
                l.level = nvl(c.getString(2));
                l.category = nvl(c.getString(3));
                l.office = nvl(c.getString(4));
                l.docNumber = nvl(c.getString(5));
                l.publish = nvl(c.getString(6));
                l.effective = nvl(c.getString(7));
                l.abolishDate = nvl(c.getString(8));
                l.status = nvl(c.getString(9));
                l.note = nvl(c.getString(10));
                out.add(StatusHelper.normalize(l));
            }
            c.close();
        } catch (Exception e) {
            Log.e(TAG, "page failed", e);
        }
        return out;
    }

    public int count(String kw, String level) {
        try {
            List<String> args = new ArrayList<>();
            String w = where(kw, level, args);
            Cursor c = open().rawQuery("SELECT COUNT(*) FROM laws WHERE " + w,
                    args.toArray(new String[0]));
            int n = c.moveToFirst() ? c.getInt(0) : 0;
            c.close();
            return n;
        } catch (Exception e) {
            Log.e(TAG, "count failed", e);
            return 0;
        }
    }

    private java.util.Set<String> columns() {
        java.util.Set<String> s = new java.util.HashSet<>();
        Cursor cc = open().rawQuery("PRAGMA table_info(laws)", null);
        while (cc.moveToNext()) s.add(cc.getString(1));
        cc.close();
        return s;
    }

    public Law byId(long id) {
        Cursor c = null;
        try {
            java.util.Set<String> cols = columns();
            StringBuilder sql = new StringBuilder(
                    "SELECT _id,title,level,category,office,doc_number,publish,effective,abolish_date,status,note,content");
            if (cols.contains("has_content")) sql.append(",has_content");
            if (cols.contains("source_url")) sql.append(",source_url");
            sql.append(" FROM laws WHERE _id=?");
            c = open().rawQuery(sql.toString(), new String[]{String.valueOf(id)});
            if (c.moveToFirst()) {
                Law l = new Law();
                l.id = c.getLong(0);
                l.title = nvl(c.getString(1));
                l.level = nvl(c.getString(2));
                l.category = nvl(c.getString(3));
                l.office = nvl(c.getString(4));
                l.docNumber = nvl(c.getString(5));
                l.publish = nvl(c.getString(6));
                l.effective = nvl(c.getString(7));
                l.abolishDate = nvl(c.getString(8));
                l.status = nvl(c.getString(9));
                l.note = nvl(c.getString(10));
                l.content = nvl(c.getString(11));
                int hi = c.getColumnIndex("has_content");
                l.hasContent = hi < 0 || c.getInt(hi) != 0;
                int si = c.getColumnIndex("source_url");
                l.sourceUrl = si < 0 ? "" : nvl(c.getString(si));
                return StatusHelper.normalize(l);
            }
        } catch (Exception e) {
            Log.e(TAG, "byId failed", e);
        } finally {
            if (c != null) c.close();
        }
        return null;
    }

    public String meta(String key, String def) {
        Cursor c = null;
        try {
            c = open().rawQuery("SELECT v FROM meta WHERE k=?", new String[]{key});
            if (c.moveToFirst()) return c.getString(0);
        } catch (Exception ignore) {
        } finally {
            if (c != null) c.close();
        }
        return def;
    }

    public int total() {
        try {
            return Integer.parseInt(meta("count", "0"));
        } catch (Exception e) {
            return 0;
        }
    }

    /** 读取全量法规元信息（校准用，不含正文）。 */
    public List<Law> allForCalibration() {
        List<Law> out = new ArrayList<>();
        Cursor c = null;
        try {
            c = open().rawQuery(
                    "SELECT _id,title,level,category,office,doc_number,publish,effective,abolish_date,status,note FROM laws", null);
            while (c.moveToNext()) {
                Law l = new Law();
                l.id = c.getLong(0);
                l.title = nvl(c.getString(1));
                l.level = nvl(c.getString(2));
                l.category = nvl(c.getString(3));
                l.office = nvl(c.getString(4));
                l.docNumber = nvl(c.getString(5));
                l.publish = nvl(c.getString(6));
                l.effective = nvl(c.getString(7));
                l.abolishDate = nvl(c.getString(8));
                l.status = nvl(c.getString(9));
                l.note = nvl(c.getString(10));
                out.add(StatusHelper.normalize(l));
            }
        } catch (Exception e) {
            Log.e(TAG, "allForCalibration failed", e);
        } finally {
            if (c != null) c.close();
        }
        return out;
    }

    /** 校准回写：更新单条法规的日期、机关、状态、备注。 */
    public synchronized void applyCalibration(Law l) {
        SQLiteDatabase writable = null;
        try {
            // open() 以只读打开；用可写方式重新打开私有库副本进行更新。
            File f = getFile();
            writable = SQLiteDatabase.openDatabase(f.getAbsolutePath(), null,
                    SQLiteDatabase.OPEN_READWRITE);
            writable.execSQL(
                    "UPDATE laws SET office=?, doc_number=?, publish=?, effective=?, abolish_date=?, status=?, note=? WHERE _id=?",
                    new Object[]{l.office, l.docNumber, l.publish, l.effective,
                            l.abolishDate, l.status, l.note, l.id});
        } catch (Exception e) {
            Log.e(TAG, "applyCalibration failed", e);
        } finally {
            if (writable != null) try { writable.close(); } catch (Exception ignore) {}
        }
    }

    /** 写入 meta 键值（校准日期等）。 */
    public synchronized void setMeta(String key, String value) {
        SQLiteDatabase writable = null;
        try {
            File f = getFile();
            writable = SQLiteDatabase.openDatabase(f.getAbsolutePath(), null,
                    SQLiteDatabase.OPEN_READWRITE);
            writable.execSQL("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)",
                    new Object[]{key, value});
        } catch (Exception e) {
            Log.e(TAG, "setMeta failed", e);
        } finally {
            if (writable != null) try { writable.close(); } catch (Exception ignore) {}
        }
    }

    private static String nvl(String s) {
        return s == null ? "" : s;
    }
}
