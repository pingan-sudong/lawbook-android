package com.lawbook.android;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.HashSet;
import java.util.Set;

/**
 * 离线下载记录。记录已下载到手机的法规；文件实体落在系统“下载/中国法律手册”目录，
 * 本类保存 id、文件名、MediaStore/Provider  Uri 与时间戳，记录存 SharedPreferences。
 */
public class DownloadStore {
    private static final String KEY = "downloaded_laws";
    private static final String KEY_TIME = "downloaded_time";
    private static final String KEY_FILE = "downloaded_file";
    private static final String KEY_URI = "downloaded_uri";
    private static final String KEY_SIZE = "downloaded_size";

    private final SharedPreferences sp;

    public DownloadStore(Context c) {
        sp = c.getSharedPreferences("lawbook_downloads", Context.MODE_PRIVATE);
    }

    public boolean isDownloaded(long id) {
        return sp.contains(KEY_TIME + id);
    }

    public void toggle(long id) {
        if (isDownloaded(id)) remove(id);
        else add(id, null, null);
    }

    public void add(long id) {
        add(id, null, null, 0);
    }

    public void add(long id, String fileName) {
        add(id, fileName, null, 0);
    }

    public void add(long id, String fileName, String uri) {
        add(id, fileName, uri, 0);
    }

    public void add(long id, String fileName, String uri, long size) {
        Set<String> set = new HashSet<>(sp.getStringSet(KEY, new HashSet<>()));
        set.add(String.valueOf(id));
        SharedPreferences.Editor e = sp.edit();
        e.putStringSet(KEY, set).putLong(KEY_TIME + id, System.currentTimeMillis());
        if (fileName != null) e.putString(KEY_FILE + id, fileName);
        if (uri != null) e.putString(KEY_URI + id, uri);
        if (size > 0) e.putLong(KEY_SIZE + id, size);
        e.apply();
    }

    public String fileName(long id) {
        return sp.getString(KEY_FILE + id, null);
    }

    public String uri(long id) {
        return sp.getString(KEY_URI + id, null);
    }

    public long size(long id) {
        return sp.getLong(KEY_SIZE + id, 0);
    }

    /** 下载时间戳（毫秒），无则 0。 */
    public long downloadTime(long id) {
        return sp.getLong(KEY_TIME + id, 0);
    }

    public void remove(long id) {
        Set<String> set = new HashSet<>(sp.getStringSet(KEY, new HashSet<>()));
        set.remove(String.valueOf(id));
        sp.edit().putStringSet(KEY, set)
                .remove(KEY_TIME + id).remove(KEY_FILE + id)
                .remove(KEY_URI + id).remove(KEY_SIZE + id).apply();
    }

    public Set<Long> ids() {
        Set<String> set = sp.getStringSet(KEY, new HashSet<>());
        Set<Long> out = new HashSet<>();
        for (String s : set) {
            try {
                out.add(Long.parseLong(s));
            } catch (Exception ignore) {
            }
        }
        return out;
    }

    public int count() {
        return ids().size();
    }
}
