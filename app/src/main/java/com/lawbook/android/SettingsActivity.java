package com.lawbook.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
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
import java.text.NumberFormat;
import java.util.Locale;

public class SettingsActivity extends Activity {

    private static final char LF = (char) 10;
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
        etDataUrl.setText(App.pref(App.KEY_DATA_URL, ""));
        cbAuto.setChecked(App.prefBool(App.KEY_AUTO_CHECK, true));

        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
        findViewById(R.id.btnCheckUpdate).setOnClickListener(v -> checkAppUpdate());
        findViewById(R.id.btnOfficial).setOnClickListener(v -> checkOfficial());
        findViewById(R.id.btnDataPack).setOnClickListener(v -> downloadDataPack());
        findViewById(R.id.btnSave).setOnClickListener(v -> save());
        findViewById(R.id.btnWebsite).setOnClickListener(v -> openUrl("https://flk.npc.gov.cn/"));

        new Thread(() -> {
            LawDb db = LawDb.get(this);
            final int n = db.total();
            final String ver = db.meta("data_version", "");
            final String chars = db.meta("chars", "0");
            long c = 0;
            try {
                c = Long.parseLong(chars);
            } catch (Exception ignore) {
            }
            final long charsFinal = c;
            ui.post(() -> tvDataInfo.setText("内置法规 " + NumberFormat.getIntegerInstance(Locale.CHINA).format(n)
                    + " 部，全文约 " + (charsFinal / 10000) + " 万字" + LF + "数据日期：" + ver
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
        final ProgressDialog pd = showProgress("正在检查新版本…");
        new Thread(() -> {
            try {
                final UpdateManager.AppUpdate u = UpdateManager.checkAppUpdate(this);
                ui.post(() -> {
                    pd.dismiss();
                    if (u == null) {
                        Toast.makeText(this, "更新清单格式不正确或地址不可用", Toast.LENGTH_LONG).show();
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
                    pd.dismiss();
                    Toast.makeText(this, "检查失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private void downloadApk(UpdateManager.AppUpdate u) {
        try {
            android.app.DownloadManager dm = (android.app.DownloadManager)
                    getSystemService(DOWNLOAD_SERVICE);
            android.app.DownloadManager.Request r =
                    new android.app.DownloadManager.Request(Uri.parse(u.apkUrl));
            r.setTitle("中国法律手册 v" + u.versionName);
            r.setMimeType("application/vnd.android.package-archive");
            r.setNotificationVisibility(android.app.DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            r.setDestinationInExternalPublicDir(android.os.Environment.DIRECTORY_DOWNLOADS,
                    "中国法律手册-v" + u.versionName + ".apk");
            dm.enqueue(r);
            Toast.makeText(this, "已开始下载，完成后自动弹出安装", Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(this, "下载失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void checkOfficial() {
        final ProgressDialog pd = showProgress("正在连接国家法律法规数据库…");
        final String since = LawDb.get(this).meta("data_version", "2026-01-01");
        new Thread(() -> {
            try {
                final UpdateManager.OfficialResult r = UpdateManager.checkOfficial(since);
                ui.post(() -> {
                    pd.dismiss();
                    if (r.total == 0) {
                        Toast.makeText(this, "自 " + since + " 以来官网暂无新公布法规", Toast.LENGTH_LONG).show();
                        return;
                    }
                    StringBuilder sb = new StringBuilder();
                    sb.append("自 ").append(since).append(" 以来，官网共新增/更新 ").append(r.total).append(" 部。").append(LF).append(LF);
                    int n = Math.min(r.list.size(), 12);
                    for (int i = 0; i < n; i++) {
                        UpdateManager.OfficialLaw l = r.list.get(i);
                        sb.append("· ").append(l.title).append("（").append(l.publish).append("）").append(LF);
                    }
                    if (r.total > n) sb.append("……").append(LF);
                    sb.append(LF).append("提示：官网未开放全文批量接口，离线库通过数据包更新；可点“打开官网”查看原文。");
                    new AlertDialog.Builder(this)
                            .setTitle("官网法规更新")
                            .setMessage(sb.toString())
                            .setPositiveButton("打开官网", (d, w) -> openUrl("https://flk.npc.gov.cn/"))
                            .setNeutralButton("查看首条", (d, w) -> {
                                if (!r.list.isEmpty())
                                    openUrl("https://flk.npc.gov.cn/detail?bbbs=" + r.list.get(0).id
                                            + "&title=" + Uri.encode(r.list.get(0).title));
                            })
                            .setNegativeButton("关闭", null)
                            .show();
                });
            } catch (final Exception e) {
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "连接失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private void downloadDataPack() {
        String url = etDataUrl.getText().toString().trim();
        if (url.length() == 0) {
            Toast.makeText(this, "请先填写数据包地址（laws.zip 或 laws.db）并保存", Toast.LENGTH_LONG).show();
            etDataUrl.requestFocus();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("更新离线数据")
                .setMessage("将下载最新法规库并替换本机数据，大小约 30–90MB。" + LF + "更新期间请勿退出应用。")
                .setPositiveButton("开始更新", (d, w) -> doDownload(url))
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
                File db = UpdateManager.downloadDataPack(this, url, (done, totalSize) -> {
                    if (totalSize > 0) {
                        final int p = (int) (done * 100 / totalSize);
                        ui.post(() -> pd.setProgress(p));
                    }
                });
                ui.post(() -> pd.setMessage("正在安装数据…"));
                LawDb.get(this).replaceWith(db);
                LawDb.get(this).open();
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

    private ProgressDialog showProgress(String msg) {
        ProgressDialog pd = new ProgressDialog(this);
        pd.setMessage(msg);
        pd.setCancelable(false);
        pd.show();
        return pd;
    }

    private void openUrl(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "无法打开浏览器", Toast.LENGTH_SHORT).show();
        }
    }
}
