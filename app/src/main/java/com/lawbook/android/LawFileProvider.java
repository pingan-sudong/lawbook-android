package com.lawbook.android;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.net.Uri;
import android.os.Environment;
import android.os.ParcelFileDescriptor;

import java.io.File;

/** 极简文件共享 Provider：只暴露“下载/中国法律手册”和缓存目录，避免 FileUriExposedException */
public class LawFileProvider extends ContentProvider {
    public static final String AUTHORITY = "com.lawbook.android.files";

    public static Uri uriForCache(File f) {
        return Uri.parse("content://" + AUTHORITY + "/cache/" + Uri.encode(f.getName()));
    }

    public static Uri uriForDownload(File f) {
        return Uri.parse("content://" + AUTHORITY + "/downloads/" + Uri.encode(f.getName()));
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws java.io.FileNotFoundException {
        try {
            java.util.List<String> seg = uri.getPathSegments();
            if (seg.size() < 2) throw new SecurityException("bad uri");
            String kind = seg.get(0);
            String name = seg.get(1);
            if (name.contains("..") || name.contains("/")) throw new SecurityException("bad name");
            File f;
            if ("cache".equals(kind)) {
                f = new File(getContext().getCacheDir(), name);
            } else if ("downloads".equals(kind)) {
                f = new File(new File(Environment.getExternalStoragePublicDirectory(
                        Environment.DIRECTORY_DOWNLOADS), "中国法律手册"), name);
            } else {
                throw new SecurityException("bad kind");
            }
            return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
        } catch (SecurityException e) {
            throw new java.io.FileNotFoundException(e.getMessage());
        }
    }

    @Override
    public String getType(Uri uri) {
        String p = uri.getLastPathSegment();
        if (p == null) return "application/octet-stream";
        if (p.endsWith(".pdf")) return "application/pdf";
        if (p.endsWith(".md")) return "text/markdown";
        if (p.endsWith(".apk")) return "application/vnd.android.package-archive";
        return "application/octet-stream";
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        return 0;
    }
}
