package com.lawbook.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.text.NumberFormat;
import java.util.Collections;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public class SettingsActivity extends Activity {

    private static final char LF = (char) 10;
    private static final int REQ_LOCAL_PACK = 1001;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView tvVersion, tvDataInfo;
    private EditText etUpdateUrl, etDataUrl;
    private CheckBox cbAuto;
    private ProgressDialog progress;

    private int versionCode = 1;
    private String versionName = "1.0.0";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_settings);

        tvVersion = findViewById(R.id.tvVersion);
        tvDataInfo = findViewById(R.id.tvDataInfo);
        etUpdateUrl = findViewById(R.id.etUpdateUrl);
        etDataUrl = findViewById(R.id.etDataUrl);
        cbAuto = findViewById(R.id.cbAuto);

        try {
            PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            versionCode = pi.versionCode;
            versionName = pi.versionName;
        } catch (Exception ignore) {
        }
        tvVersion.setText("当前版本 v" + versionName + "（versionCode " + versionCode + "）");

        etUpdateUrl.setText(App.pref(App.KEY_UPDATE_URL, App.DEFAULT_UPDATE_URL));
        etDataUrl.setText(App.pref(App.KEY_DATA_URL, App.DEFAULT_DATA_URL));
        cbAuto.setChecked(App.prefBool(App.KEY_AUTO_CHECK, true));

        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
        findViewById(R.id.btnCheckUpdate).setOnClickListener(v -> checkAppUpdate());
        findViewById(R.id.btnDataPack).setOnClickListener(v -> downloadDataPack());
        findViewById(R.id.btnLocalFile).setOnClickListener(v -> pickLocalFile());
        findViewById(R.id.btnSave).setOnClickListener(v -> save());
        findViewById(R.id.btnWebsite).setOnClickListener(v -> openUrl("https://flk.npc.gov.cn/"));

        new Thread(() -> {
            LawDb db = LawDb.get(this);
            final int n = db.total();
            final String ver = db.meta("data_version", "");
            final String chars = db.meta("chars", "0");
            final String last = App.pref(App.KEY_LAST_DATA_UPDATE, "");
            final String st = App.pref(App.KEY_DATA_STATUS, "");
            final String pg = App.pref(App.KEY_DATA_PROGRESS, "");
            String statusLine = "";
            if ("downloading".equals(st)) statusLine = LF + "● 数据包更新中" + (pg.length() > 0 ? " " + pg + "%" : "…");
            else if ("installing".equals(st)) statusLine = LF + "● 正在安装数据包…";
            else if ("done".equals(st)) statusLine = LF + "● 数据包已更新到最新";
            else if ("failed".equals(st)) statusLine = LF + "● 数据包后台更新失败，可手动下载";
            long c = 0;
            try {
                c = Long.parseLong(chars);
            } catch (Exception ignore) {
            }
            final long charsFinal = c;
            final String statusFinal = statusLine;
            ui.post(() -> tvDataInfo.setText("内置法规 " + NumberFormat.getIntegerInstance(Locale.CHINA).format(n)
                    + " 部，全文约 " + (charsFinal / 10000) + " 万字" + LF + "数据日期：" + ver
                    + (last.length() > 0 ? LF + "上次后台数据更新：" + last : "")
                    + statusFinal
                    + LF + "覆盖：宪法、法律、行政法规、司法解释、部门规章、地方性法规、案例"));
        }).start();
    }

    private void save() {
        String u = etUpdateUrl.getText().toString().trim();
        String d = etDataUrl.getText().toString().trim();
        if (u.length() > 0 && !u.startsWith("http")) {
            Toast.makeText(this, "更新清单地址需以 http(s):// 开头", Toast.LENGTH_SHORT).show();
            return;
        }
        if (d.length() > 0 && !d.startsWith("http")) {
            Toast.makeText(this, "数据包地址需以 http(s):// 开头", Toast.LENGTH_SHORT).show();
            return;
        }
        App.setPref(App.KEY_UPDATE_URL, u);
        App.setPref(App.KEY_DATA_URL, d);
        App.setPrefBool(App.KEY_AUTO_CHECK, cbAuto.isChecked());
        Toast.makeText(this, "已保存", Toast.LENGTH_SHORT).show();
    }

    private void checkAppUpdate() {
        final ProgressDialog pd = UpdateUi.checking(this);
        final boolean[] cancelled = {false};
        pd.setOnCancelListener(d -> cancelled[0] = true);
        new Thread(() -> {
            try {
                final UpdateManager.AppUpdate u = UpdateManager.checkAppUpdate(this);
                ui.post(() -> {
                    if (cancelled[0]) return;
                    UpdateUi.dismissIfShowing(pd);
                    if (u == null) {
                        UpdateUi.showCheckError(this, "更新清单格式不正确或地址不可用。", this::checkAppUpdate);
                    } else if (u.versionCode > versionCode) {
                        new AlertDialog.Builder(this)
                                .setTitle("发现新版本 v" + u.versionName)
                                .setMessage(TextUtils.isEmpty(u.changelog) ? "建议更新到最新版本。" : u.changelog)
                                .setPositiveButton("立即更新", (d, w) -> downloadApk(u))
                                .setNegativeButton("以后再说", null)
                                .show();
                    } else {
                        Toast.makeText(this, "已是最新版本 v" + versionName, Toast.LENGTH_SHORT).show();
                    }
                });
            } catch (final Exception e) {
                ui.post(() -> {
                    if (cancelled[0]) return;
                    UpdateUi.dismissIfShowing(pd);
                    UpdateUi.showCheckError(this, e.getMessage(), this::checkAppUpdate);
                });
            }
        }).start();
    }

    private void downloadApk(UpdateManager.AppUpdate u) {
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        pd.setMax(100);
        pd.setCancelable(false);
        pd.setMessage("正在下载新版本…");
        pd.show();
        new Thread(() -> {
            try {
                File apk = UpdateManager.downloadApk(this, u, (done, total) -> {
                    if (total > 0) {
                        final int p = (int) (done * 100 / total);
                        ui.post(() -> {
                            pd.setProgress(p);
                            pd.setMessage("正在下载新版本… " + p + "%（" + fmtMB(done) + " / " + fmtMB(total) + "）");
                        });
                    }
                });
                ui.post(() -> pd.setMessage("正在准备安装…"));
                UpdateManager.installApk(this, apk);
                ui.post(pd::dismiss);
            } catch (Exception e) {
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "下载失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private static String fmtMB(long bytes) {
        return String.format(Locale.getDefault(), "%.1fMB", bytes / 1024.0 / 1024.0);
    }

    /** 在线下载：已内置默认数据包直链，无需手填；留空时回退默认地址。 */
    private void downloadDataPack() {
        String url = etDataUrl.getText().toString().trim();
        App.setPref(App.KEY_DATA_URL, url);
        if (url.length() == 0) url = App.DEFAULT_DATA_URL;
        final String dlUrl = url;
        new AlertDialog.Builder(this)
                .setTitle("更新离线数据")
                .setMessage("将下载全量法规库并整库替换本机数据（包体约 150MB，以实际下载为准）。" + LF
                        + "数据包先下载到本机临时目录，安装完成后自动清理；更新后的法规在应用内离线可用。" + LF
                        + "更新期间请勿退出应用。")
                .setPositiveButton("开始更新", (d, w) -> doDownload(dlUrl))
                .setNegativeButton("取消", null)
                .show();
    }

    private void doDownload(final String url) {
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        pd.setMessage("正在下载数据包…");
        pd.setMax(100);
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            try {
                File db = UpdateManager.downloadDataPack(this, Collections.singletonList(url), (done, totalSize) -> {
                    if (totalSize > 0) {
                        final int p = (int) (done * 100 / totalSize);
                        ui.post(() -> pd.setProgress(p));
                    }
                });
                ui.post(() -> pd.setMessage("正在安装数据…"));
                installDb(db);
                final String ver = LawDb.get(this).meta("data_version", "");
                final int n = LawDb.get(this).total();
                ui.post(() -> {
                    pd.dismiss();
                    new AlertDialog.Builder(this)
                            .setTitle("数据更新完成")
                            .setMessage("当前法规 " + n + " 部，数据日期 " + ver)
                            .setPositiveButton("知道了", null)
                            .show();
                });
            } catch (final Exception e) {
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "更新失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    // —— 本地数据包导入 ——

    private void pickLocalFile() {
        Intent i = new Intent(Intent.ACTION_GET_CONTENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{
                "application/octet-stream", "application/zip", "application/x-zip-compressed",
                "application/x-sqlite3", "application/vnd.sqlite3", "application/x-sqlite3"});
        startActivityForResult(i, REQ_LOCAL_PACK);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_LOCAL_PACK || resultCode != RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        installLocalPack(data.getData());
    }

    private void installLocalPack(Uri uri) {
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setMessage("正在导入本地数据包…");
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            try {
                File db = unpackLocalPack(uri);
                installDb(db);
                final int n = LawDb.get(this).total();
                final String ver = LawDb.get(this).meta("data_version", "");
                ui.post(() -> {
                    pd.dismiss();
                    new AlertDialog.Builder(this)
                            .setTitle("数据更新完成")
                            .setMessage("当前法规 " + n + " 部，数据日期 " + ver)
                            .setPositiveButton("知道了", null)
                            .show();
                });
            } catch (final Exception e) {
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "导入失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    /** 读取本地选择的文件，支持 .db 直接库与含 laws.db 的 zip，返回可安装的数据库文件。 */
    private File unpackLocalPack(Uri uri) throws Exception {
        File tmpDir = new File(getCacheDir(), "datapack");
        if (!tmpDir.exists()) tmpDir.mkdirs();
        File bin = new File(tmpDir, "local.bin");
        if (bin.exists()) bin.delete();

        ContentResolver cr = getContentResolver();
        InputStream in = cr.openInputStream(uri);
        FileOutputStream out = new FileOutputStream(bin);
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        out.close();
        in.close();

        if (isZipBin(bin)) {
            File db = new File(tmpDir, "laws.db");
            if (db.exists()) db.delete();
            ZipInputStream zis = new ZipInputStream(new FileInputStream(bin));
            ZipEntry e;
            boolean found = false;
            while ((e = zis.getNextEntry()) != null) {
                if (e.isDirectory()) continue;
                String name = e.getName();
                if (name.endsWith("laws.db") || name.endsWith(".db")) {
                    FileOutputStream fos = new FileOutputStream(db);
                    while ((n = zis.read(buf)) > 0) fos.write(buf, 0, n);
                    fos.close();
                    found = true;
                    break;
                }
            }
            zis.close();
            bin.delete();
            if (!found) throw new Exception("压缩包内未找到 laws.db");
            return db;
        }

        File db = new File(tmpDir, "laws.db");
        if (db.exists()) db.delete();
        if (!bin.renameTo(db)) {
            copyFile(bin, db);
            bin.delete();
        }
        return db;
    }

    private void installDb(File db) throws Exception {
        UpdateManager.validate(db);
        LawDb.get(this).replaceWith(db);
        LawDb.get(this).open();
        cleanTempPack();
    }

    /** 安装完成后清理缓存里的数据包临时文件（download.bin / laws.db）。 */
    private void cleanTempPack() {
        try {
            File dir = new File(getCacheDir(), "datapack");
            if (dir.exists()) {
                File[] fs = dir.listFiles();
                if (fs != null) for (File f : fs) f.delete();
            }
        } catch (Exception ignore) {
        }
    }

    private static boolean isZipBin(File f) {
        try {
            InputStream in = new FileInputStream(f);
            int a = in.read(), b = in.read();
            in.close();
            return a == 'P' && b == 'K';
        } catch (Exception e) {
            return false;
        }
    }

    private static void copyFile(File src, File dst) throws Exception {
        InputStream in = new FileInputStream(src);
        OutputStream out = new FileOutputStream(dst);
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        out.close();
        in.close();
    }

    private void openUrl(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "无法打开浏览器", Toast.LENGTH_SHORT).show();
        }
    }
}
