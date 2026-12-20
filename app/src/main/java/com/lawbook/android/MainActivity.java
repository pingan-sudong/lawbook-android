package com.lawbook.android;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.Toast;

import java.text.NumberFormat;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

public class MainActivity extends Activity {

    private static final String[] LEVELS = {"全部", "宪法", "法律", "行政法规", "司法解释", "部门规章", "地方性法规", "案例"};
    private static final int PAGE_SIZE = 20;
    private static final char LF = (char) 10;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final List<Law> data = new ArrayList<>();
    private LawAdapter adapter;

    private EditText etSearch;
    private ListView list;
    private TextView tvInfo, tvPage, btnPrev, btnNext, tvSubtitle, tvLoading;
    private View loading;
    private LinearLayout chips;

    private String keyword = "";
    private String level = null;
    private int page = 1;
    private int total = 0;
    private int seq = 0;
    private String dataVersion = "";
    private boolean opened = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        etSearch = findViewById(R.id.etSearch);
        list = findViewById(R.id.list);
        tvInfo = findViewById(R.id.tvInfo);
        tvPage = findViewById(R.id.tvPage);
        btnPrev = findViewById(R.id.btnPrev);
        btnNext = findViewById(R.id.btnNext);
        tvSubtitle = findViewById(R.id.tvSubtitle);
        loading = findViewById(R.id.loading);
        tvLoading = findViewById(R.id.tvLoading);
        chips = findViewById(R.id.chips);

        adapter = new LawAdapter();
        list.setAdapter(adapter);

        buildChips();

        findViewById(R.id.btnSearch).setOnClickListener(v -> doSearch());
        findViewById(R.id.btnSettings).setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsActivity.class)));
        btnPrev.setOnClickListener(v -> {
            if (page > 1) {
                page--;
                loadPage();
            }
        });
        btnNext.setOnClickListener(v -> {
            int pages = pages();
            if (page < pages) {
                page++;
                loadPage();
            }
        });
        etSearch.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEARCH) {
                doSearch();
                return true;
            }
            return false;
        });
        list.setOnItemClickListener((parent, view, position, id) -> {
            Law l = data.get(position);
            Intent i = new Intent(MainActivity.this, ReaderActivity.class);
            i.putExtra("id", l.id);
            startActivity(i);
        });

        requestStoragePermissionIfNeeded();
        initDb();
        autoCheckUpdate();
    }

    private void buildChips() {
        chips.removeAllViews();
        for (int i = 0; i < LEVELS.length; i++) {
            final String name = LEVELS[i];
            TextView tv = new TextView(this);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, dp(32));
            lp.rightMargin = dp(8);
            tv.setLayoutParams(lp);
            tv.setGravity(Gravity.CENTER);
            tv.setPadding(dp(14), 0, dp(14), 0);
            tv.setText(name);
            tv.setTextSize(13);
            tv.setBackgroundResource(R.drawable.bg_chip);
            tv.setTextColor(getResources().getColorStateList(R.color.chip_text));
            tv.setSelected(i == 0);
            tv.setOnClickListener(v -> {
                for (int j = 0; j < chips.getChildCount(); j++)
                    chips.getChildAt(j).setSelected(false);
                v.setSelected(true);
                level = name.equals("全部") ? null : name;
                page = 1;
                loadPage();
            });
            chips.addView(tv);
        }
    }

    private void initDb() {
        loading.setVisibility(View.VISIBLE);
        tvLoading.setText("正在准备法规数据…" + LF + "首次启动需要解压内置法规库，请稍候");
        new Thread(() -> {
            try {
                LawDb.get(this).open();
                int n = LawDb.get(this).total();
                String ver = LawDb.get(this).meta("data_version", "");
                ui.post(() -> {
                    opened = true;
                    dataVersion = ver;
                    tvSubtitle.setText("离线全文 " + fmt(n) + " 部 · 数据 " + ver);
                    loading.setVisibility(View.GONE);
                    loadPage();
                });
            } catch (Exception e) {
                ui.post(() -> {
                    loading.setVisibility(View.GONE);
                    new AlertDialog.Builder(MainActivity.this)
                            .setTitle("数据初始化失败")
                            .setMessage(String.valueOf(e.getMessage()))
                            .setPositiveButton("重试", (d, w) -> initDb())
                            .setNegativeButton("退出", (d, w) -> finish())
                            .show();
                });
            }
        }).start();
    }

    private void doSearch() {
        keyword = etSearch.getText().toString().trim();
        page = 1;
        hideKeyboard();
        loadPage();
    }

    private int pages() {
        return Math.max(1, (total + PAGE_SIZE - 1) / PAGE_SIZE);
    }

    private void loadPage() {
        if (!opened) return;
        final int my = ++seq;
        final String kw = keyword;
        final String lv = level;
        final int pg = page;
        tvInfo.setText("正在检索…");
        btnPrev.setAlpha(0.4f);
        btnNext.setAlpha(0.4f);
        new Thread(() -> {
            LawDb db = LawDb.get(this);
            final int count = db.count(kw, lv);
            final List<Law> rows = db.page(kw, lv, (pg - 1) * PAGE_SIZE, PAGE_SIZE);
            ui.post(() -> {
                if (my != seq) return;
                total = count;
                data.clear();
                data.addAll(rows);
                adapter.notifyDataSetChanged();
                if (page > pages()) page = pages();
                String info;
                if (TextUtils.isEmpty(kw) && lv == null) {
                    info = "共 " + fmt(total) + " 部法规 · 按公布日期排序";
                } else {
                    info = "找到 " + fmt(total) + " 条" + (TextUtils.isEmpty(kw) ? "" : "（关键词："
                            + kw + "）");
                }
                tvInfo.setText(info);
                tvPage.setText("第 " + page + " / " + pages() + " 页");
                btnPrev.setAlpha(page > 1 ? 1f : 0.35f);
                btnNext.setAlpha(page < pages() ? 1f : 0.35f);
                if (data.isEmpty()) tvInfo.setText("没有找到相关法规，换个关键词试试");
            });
        }).start();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (opened) {
            String v = LawDb.get(this).meta("data_version", "");
            if (!v.equals(dataVersion)) {
                dataVersion = v;
                int n = LawDb.get(this).total();
                tvSubtitle.setText("离线全文 " + fmt(n) + " 部 · 数据 " + v);
                loadPage();
            }
        }
    }

    @Override
    public void onBackPressed() {
        if (!TextUtils.isEmpty(etSearch.getText().toString()) || level != null) {
            etSearch.setText("");
            keyword = "";
            level = null;
            for (int j = 0; j < chips.getChildCount(); j++) chips.getChildAt(j).setSelected(j == 0);
            page = 1;
            loadPage();
        } else {
            super.onBackPressed();
        }
    }

    private void autoCheckUpdate() {
        if (!App.prefBool(App.KEY_AUTO_CHECK, true)) return;
        String today = new SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(new Date());
        if (today.equals(App.pref(App.KEY_LAST_CHECK, ""))) return;
        App.setPref(App.KEY_LAST_CHECK, today);
        new Thread(() -> {
            try {
                final UpdateManager.AppUpdate u = UpdateManager.checkAppUpdate(this);
                int current = getPackageManager().getPackageInfo(getPackageName(), 0).versionCode;
                if (u != null && u.versionCode > current) {
                    ui.post(() -> showUpdateDialog(u));
                }
            } catch (Exception ignore) {
            }
        }).start();
    }

    public void showUpdateDialog(final UpdateManager.AppUpdate u) {
        AlertDialog.Builder b = new AlertDialog.Builder(this)
                .setTitle("发现新版本 v" + u.versionName)
                .setMessage(TextUtils.isEmpty(u.changelog) ? "建议更新到最新版本。" : u.changelog)
                .setPositiveButton("立即更新", (d, w) -> downloadApk(u))
                .setNegativeButton("以后再说", null);
        if (u.force) b.setCancelable(false);
        b.show();
    }

    private void downloadApk(UpdateManager.AppUpdate u) {
        try {
            DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
            DownloadManager.Request r = new DownloadManager.Request(Uri.parse(u.apkUrl));
            r.setTitle("中国法律手册 v" + u.versionName);
            r.setDescription("正在下载更新…");
            r.setMimeType("application/vnd.android.package-archive");
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS,
                    "中国法律手册-v" + u.versionName + ".apk");
            dm.enqueue(r);
            Toast.makeText(this, "已开始下载，完成后会自动弹出安装", Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(this, "下载失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void requestStoragePermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT <= 28) {
            if (checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                    != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, 10);
            }
        }
    }

    private void hideKeyboard() {
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null) imm.hideSoftInputFromWindow(etSearch.getWindowToken(), 0);
    }

    private int dp(int v) {
        return Math.round(getResources().getDisplayMetrics().density * v);
    }

    private static String fmt(int n) {
        return NumberFormat.getIntegerInstance(Locale.CHINA).format(n);
    }

    private class LawAdapter extends BaseAdapter {
        @Override
        public int getCount() {
            return data.size();
        }

        @Override
        public Object getItem(int position) {
            return data.get(position);
        }

        @Override
        public long getItemId(int position) {
            return data.get(position).id;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            View v = convertView;
            if (v == null) v = getLayoutInflater().inflate(R.layout.item_law, parent, false);
            Law l = data.get(position);
            TextView t = v.findViewById(R.id.tvTitle);
            TextView m = v.findViewById(R.id.tvMeta);
            t.setText(l.title);
            StringBuilder sb = new StringBuilder();
            sb.append(l.level);
            if (l.category.length() > 0 && !l.category.equals(l.level)) sb.append(" · ").append(l.category);
            if (l.publish.length() > 0) sb.append(" · ").append(l.publish);
            if (l.status.length() > 0) sb.append(" · ").append(l.status);
            m.setText(sb.toString());
            return v;
        }
    }
}
