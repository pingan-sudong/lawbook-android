package com.lawbook.android;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.RadioButton;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.text.NumberFormat;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

public class MainActivity extends Activity {

    private static final String[] LEVELS = {"全部", "宪法", "法律", "行政法规", "司法解释", "部门规章", "地方性法规", "案例"};
    private static final int PAGE_SIZE = 20;
    private static final char LF = (char) 10;

    private static final int TAB_ALL = 0;
    private static final int TAB_CATEGORY = 1;
    private static final int TAB_DOWNLOAD = 2;
    private static final int TAB_UPDATE = 3;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final List<Law> data = new ArrayList<>();
    private final Set<Long> selected = new HashSet<>();
    private LawAdapter adapter;
    private DownloadStore downloads;

    private EditText etSearch;
    private ListView list;
    private TextView tvInfo, tvPage, btnPrev, btnNext, tvSubtitle, tvLoading, tvTitle;
    private View loading;
    private LinearLayout chips;
    private View searchBar, chipsBar, pagerBar, updatePanel;
    private TextView btnCheckApp, tvUpdateInfo;
    private TextView navAll, navCategory, navDownload, navUpdate;

    // 底部多选浮动条
    private LinearLayout selectionBar;
    private RadioButton cbSelectAll;
    private TextView tvSelectedCount, btnStartDownload, btnCancelSelect;

    private String keyword = "";
    private String level = null;
    private int tab = TAB_ALL;
    private int page = 1;
    private int total = 0;
    private int seq = 0;
    private String dataVersion = "";
    private boolean opened = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        downloads = new DownloadStore(this);
        bindViews();
        adapter = new LawAdapter();
        list.setAdapter(adapter);

        buildChips();
        bindActions();
        switchTab(TAB_ALL);

        requestStoragePermissionIfNeeded();
        initDb();
        autoCheckUpdate();
    }

    private void bindViews() {
        etSearch = findViewById(R.id.etSearch);
        list = findViewById(R.id.list);
        tvInfo = findViewById(R.id.tvInfo);
        tvPage = findViewById(R.id.tvPage);
        btnPrev = findViewById(R.id.btnPrev);
        btnNext = findViewById(R.id.btnNext);
        tvSubtitle = findViewById(R.id.tvSubtitle);
        tvTitle = findViewById(R.id.tvTitle);
        loading = findViewById(R.id.loading);
        tvLoading = findViewById(R.id.tvLoading);
        chips = findViewById(R.id.chips);
        searchBar = findViewById(R.id.searchBar);
        chipsBar = findViewById(R.id.chipsBar);
        pagerBar = findViewById(R.id.pagerBar);
        updatePanel = findViewById(R.id.updatePanel);
        btnCheckApp = findViewById(R.id.btnCheckApp);
        tvUpdateInfo = findViewById(R.id.tvUpdateInfo);
        navAll = findViewById(R.id.navAll);
        navCategory = findViewById(R.id.navCategory);
        navDownload = findViewById(R.id.navDownload);
        navUpdate = findViewById(R.id.navUpdate);
        selectionBar = findViewById(R.id.selectionBar);
        cbSelectAll = findViewById(R.id.cbSelectAll);
        tvSelectedCount = findViewById(R.id.tvSelectedCount);
        btnStartDownload = findViewById(R.id.btnStartDownload);
        btnCancelSelect = findViewById(R.id.btnCancelSelect);
    }

    private void bindActions() {
        findViewById(R.id.btnSearch).setOnClickListener(v -> doSearch());
        findViewById(R.id.btnSettings).setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsActivity.class)));
        btnPrev.setOnClickListener(v -> {
            if (page > 1) { page--; loadPage(); }
        });
        btnNext.setOnClickListener(v -> {
            int pages = pages();
            if (page < pages) { page++; loadPage(); }
        });
        etSearch.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEARCH) { doSearch(); return true; }
            return false;
        });
        list.setOnItemClickListener((parent, view, position, id) -> {
            Law l = data.get(position);
            if (tab == TAB_DOWNLOAD) {
                String fn = downloads.fileName(l.id);
                if (fn != null && resolveExportedUri(l, fn) != null) {
                    openExportedFile(l, fn);
                } else if (fn != null) {
                    // 文件缺失：按原格式重新生成
                    regenerateFile(l);
                } else {
                    Intent i = new Intent(MainActivity.this, ReaderActivity.class);
                    i.putExtra("id", l.id);
                    startActivity(i);
                }
                return;
            }
            Intent i = new Intent(MainActivity.this, ReaderActivity.class);
            i.putExtra("id", l.id);
            startActivity(i);
        });

        navAll.setOnClickListener(v -> switchTab(TAB_ALL));
        navCategory.setOnClickListener(v -> switchTab(TAB_CATEGORY));
        navDownload.setOnClickListener(v -> switchTab(TAB_DOWNLOAD));
        navUpdate.setOnClickListener(v -> switchTab(TAB_UPDATE));

        cbSelectAll.setOnCheckedChangeListener((b, isChecked) -> {
            if (isChecked) {
                for (Law l : data) selected.add(l.id);
            } else {
                selected.clear();
            }
            refreshSelection();
            adapter.notifyDataSetChanged();
        });
        btnStartDownload.setOnClickListener(v -> startDownloadSelected());
        btnCancelSelect.setOnClickListener(v -> {
            selected.clear();
            refreshSelection();
            adapter.notifyDataSetChanged();
        });
        btnCheckApp.setOnClickListener(v -> checkAppUpdate());
    }

    private void switchTab(int t) {
        tab = t;
        selected.clear();
        searchBar.setVisibility(t == TAB_ALL || t == TAB_CATEGORY ? View.VISIBLE : View.GONE);
        chipsBar.setVisibility(t == TAB_CATEGORY ? View.VISIBLE : View.GONE);
        updatePanel.setVisibility(t == TAB_UPDATE ? View.VISIBLE : View.GONE);
        pagerBar.setVisibility(t != TAB_UPDATE ? View.VISIBLE : View.GONE);
        list.setVisibility(t == TAB_UPDATE ? View.GONE : View.VISIBLE);
        refreshSelection();

        setNavSelected(navAll, t == TAB_ALL);
        setNavSelected(navCategory, t == TAB_CATEGORY);
        setNavSelected(navDownload, t == TAB_DOWNLOAD);
        setNavSelected(navUpdate, t == TAB_UPDATE);

        if (t == TAB_UPDATE) {
            renderUpdatePanel();
            return;
        }
        page = 1;
        loadPage();
    }

    private void setNavSelected(TextView tv, boolean sel) {
        tv.setTextColor(getResources().getColor(sel ? R.color.nav_selected : R.color.nav_normal));
        tv.setTypeface(tv.getTypeface(), sel ? android.graphics.Typeface.BOLD : android.graphics.Typeface.NORMAL);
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
        final String kw = tab == TAB_DOWNLOAD ? "" : keyword;
        final String lv = tab == TAB_CATEGORY ? level : null;
        final boolean dl = tab == TAB_DOWNLOAD;
        tvInfo.setText("正在检索…");
        btnPrev.setAlpha(0.4f);
        btnNext.setAlpha(0.4f);
        new Thread(() -> {
            LawDb db = LawDb.get(this);
            List<Law> rows;
            int count;
            if (dl) {
                Set<Long> ids = downloads.ids();
                List<Law> all = new ArrayList<>();
                for (Long id : ids) {
                    Law l = db.byId(id);
                    if (l != null) all.add(l);
                }
                // 离线列表按下载时间倒序（简单按标题）
                count = all.size();
                rows = all.subList(Math.min((page - 1) * PAGE_SIZE, all.size()),
                        Math.min(page * PAGE_SIZE, all.size()));
            } else {
                count = db.count(kw, lv);
                rows = db.page(kw, lv, (page - 1) * PAGE_SIZE, PAGE_SIZE);
            }
            final int fCount = count;
            final List<Law> fRows = rows;
            ui.post(() -> {
                if (my != seq) return;
                total = fCount;
                data.clear();
                data.addAll(fRows);
                adapter.notifyDataSetChanged();
                if (page > pages()) page = pages();
                String info;
                if (dl) {
                    info = "已下载 " + fmt(total) + " 部 · 目录：" + getDownloadDir();
                } else if (TextUtils.isEmpty(kw) && lv == null) {
                    info = "共 " + fmt(total) + " 部法规 · 按公布日期排序";
                } else {
                    info = "找到 " + fmt(total) + " 条" + (TextUtils.isEmpty(kw) ? "" : "（关键词：" + kw + "）");
                }
                tvInfo.setText(info);
                tvPage.setText("第 " + page + " / " + pages() + " 页");
                btnPrev.setAlpha(page > 1 ? 1f : 0.35f);
                btnNext.setAlpha(page < pages() ? 1f : 0.35f);
                if (data.isEmpty()) tvInfo.setText(dl ? "还没有下载的法规，去“全部”里勾选下载" : "没有找到相关法规，换个关键词试试");
                refreshSelection();
            });
        }).start();
    }

    /** 刷新底部多选浮动条：有勾选才浮出，显示全选状态与已选数量。 */
    private void refreshSelection() {
        boolean has = !selected.isEmpty();
        selectionBar.setVisibility(has ? View.VISIBLE : View.GONE);
        tvSelectedCount.setText("已选 " + selected.size() + " 部");
        boolean allChecked = !data.isEmpty();
        for (Law l : data) if (!selected.contains(l.id)) { allChecked = false; break; }
        cbSelectAll.setOnCheckedChangeListener(null);
        cbSelectAll.setChecked(allChecked);
        cbSelectAll.setOnCheckedChangeListener((b, c) -> {
            if (c) for (Law l : data) selected.add(l.id); else selected.clear();
            refreshSelection();
            adapter.notifyDataSetChanged();
        });
    }

    /** 先选导出格式（默认 Markdown），再批量导出选中法规。 */
    private void startDownloadSelected() {
        if (selected.isEmpty()) {
            Toast.makeText(this, "请先勾选要下载的法规", Toast.LENGTH_SHORT).show();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("选择导出格式")
                .setItems(new String[]{"Markdown（.md）", "PDF（.pdf）"},
                        (d, which) -> doDownloadSelected(which == 0))
                .setCancelable(true)
                .show();
    }

    /**
     * 逐条导出选中法规：文件真正写入手机「下载/中国法律手册」目录，
     * 弹出水平进度条逐条显示；完成后提示文件所在目录，可打开文件夹查看。
     */
    private void doDownloadSelected(final boolean md) {
        final List<Long> ids = new ArrayList<>(selected);
        final int total = ids.size();
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setTitle("正在下载到手机");
        pd.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        pd.setMax(total);
        pd.setCancelable(false);
        pd.setMessage("准备下载 " + total + " 部…");
        pd.show();

        new Thread(() -> {
            int added = 0;
            int failed = 0;
            String lastFile = null;
            for (int i = 0; i < total; i++) {
                final long id = ids.get(i);
                Law law = LawDb.get(this).byId(id);
                if (law != null) {
                    try {
                        Exporter.Result r = md ? Exporter.exportMarkdown(this, law)
                                : Exporter.exportPdf(this, law);
                        downloads.add(id, r.name, r.uri == null ? null : r.uri.toString(), r.size);
                        lastFile = r.path;
                        added++;
                    } catch (Exception e) {
                        failed++;
                    }
                }
                final int done = i + 1;
                Law cur = law;
                ui.post(() -> {
                    pd.setProgress(done);
                    pd.setMessage("下载中 " + done + "/" + total
                            + (cur != null ? LF + truncate(cur.title, 26) : ""));
                });
                try { Thread.sleep(60); } catch (InterruptedException ignore) { }
            }
            final int fAdded = added;
            final int fFailed = failed;
            final String fLast = lastFile;
            ui.post(() -> {
                pd.dismiss();
                selected.clear();
                refreshSelection();
                adapter.notifyDataSetChanged();
                String dir = getDownloadDir();
                StringBuilder msg = new StringBuilder();
                msg.append("下载完成：").append(fAdded).append(" 部").append(LF);
                if (fFailed > 0) msg.append("失败 ").append(fFailed).append(" 部").append(LF);
                msg.append("文件目录：").append(dir).append(LF);
                msg.append("可在手机「文件管理 → 下载 → 中国法律手册」中查看打开。");
                new AlertDialog.Builder(this)
                        .setTitle("下载完成")
                        .setMessage(msg.toString())
                        .setPositiveButton("打开文件夹", (d, w) -> openDownloadDir())
                        .setNegativeButton("关闭", null)
                        .show();
                loadPage();
            });
        }).start();
    }

    /** 下载目录下的导出文件实体（可能已被删）。 */
    private File exportedFile(Law l) {
        String fn = downloads.fileName(l.id);
        if (fn == null) return null;
        return new File(new File(android.os.Environment.getExternalStoragePublicDirectory(
                android.os.Environment.DIRECTORY_DOWNLOADS), "中国法律手册"), fn);
    }

    private static String fmtSize(long bytes) {
        if (bytes <= 0) return "—";
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return String.format(Locale.CHINA, "%.1f KB", bytes / 1024f);
        return String.format(Locale.CHINA, "%.1f MB", bytes / 1024f / 1024f);
    }

    private static String fmtTime(long ms) {
        if (ms <= 0) return "";
        return new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(new Date(ms));
    }

    /** 打开已导出到下载目录的文件：按扩展名匹配 Markdown / PDF，优先 MediaStore Uri，按文件名兜底查询。 */
    private void openExportedFile(Law l, String fileName) {
        Uri uri = resolveExportedUri(l, fileName);
        if (uri == null) {
            Toast.makeText(this, "文件已不在目录中，可重新导出", Toast.LENGTH_SHORT).show();
            return;
        }
        boolean pdf = fileName != null && fileName.toLowerCase().endsWith(".pdf");
        try {
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, pdf ? "application/pdf" : "text/markdown");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            Intent chooser = Intent.createChooser(i, pdf ? "选择 PDF 阅读器打开" : "选择应用打开 Markdown 文件");
            chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(chooser);
        } catch (Exception e) {
            Toast.makeText(this, "没有可打开该文件的应用，请到文件管理查看", Toast.LENGTH_LONG).show();
        }
    }

    /** 解析已导出文件可打开的 Uri；找不到返回 null。 */
    private Uri resolveExportedUri(Law l, String fileName) {
        // 1) 优先用持久化的 MediaStore/Provider Uri，并校验可读
        String stored = downloads.uri(l.id);
        if (stored != null && stored.length() > 0) {
            Uri u = Uri.parse(stored);
            if (uriReadable(u)) return u;
        }
        // 2) MediaStore 按文件名查询（29+）
        if (android.os.Build.VERSION.SDK_INT >= 29 && fileName != null) {
            Uri u = queryMediaStore(fileName);
            if (u != null) return u;
        }
        // 3) 兜底：文件路径 + 自定义 Provider（主要用于低版本）
        File f = exportedFile(l);
        if (f != null && f.exists()) return LawFileProvider.uriForDownload(f);
        return null;
    }

    private boolean uriReadable(Uri uri) {
        try (java.io.InputStream in = getContentResolver().openInputStream(uri)) {
            return in != null;
        } catch (Exception e) {
            return false;
        }
    }

    private Uri queryMediaStore(String fileName) {
        android.database.Cursor c = null;
        try {
            c = getContentResolver().query(
                    MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                    new String[]{MediaStore.Downloads._ID},
                    MediaStore.Downloads.DISPLAY_NAME + "=?",
                    new String[]{fileName},
                    null);
            if (c != null && c.moveToFirst()) {
                long id = c.getLong(0);
                return MediaStore.Downloads.EXTERNAL_CONTENT_URI.buildUpon()
                        .appendPath(String.valueOf(id)).build();
            }
        } catch (Exception ignore) {
        } finally {
            if (c != null) c.close();
        }
        return null;
    }

    private String getDownloadDir() {
        return android.os.Environment.DIRECTORY_DOWNLOADS + "/中国法律手册";
    }

    /** 文件缺失时按原格式（默认 Markdown）重新生成并打开。 */
    private void regenerateFile(Law law) {
        String fn = downloads.fileName(law.id);
        final boolean md = fn == null || !fn.toLowerCase().endsWith(".pdf");
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setMessage(md ? "正在重新生成 Markdown…" : "正在重新生成 PDF…");
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            try {
                Exporter.Result r = md ? Exporter.exportMarkdown(this, law)
                        : Exporter.exportPdf(this, law);
                downloads.add(law.id, r.name, r.uri == null ? null : r.uri.toString(), r.size);
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "已重新生成：" + r.name, Toast.LENGTH_LONG).show();
                    openExportedFile(law, r.name);
                    loadPage();
                });
            } catch (Exception e) {
                ui.post(() -> { pd.dismiss(); Toast.makeText(this, "生成失败：" + e.getMessage(), Toast.LENGTH_LONG).show(); });
            }
        }).start();
    }

    /** 打开系统文件管理器，定位到下载目录。 */
    private void openDownloadDir() {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(Uri.parse(android.os.Environment.getExternalStoragePublicDirectory(
                    android.os.Environment.DIRECTORY_DOWNLOADS).toString()),
                    "resource/folder");
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            try {
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.setType("*/*");
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(i);
            } catch (Exception ex) {
                Toast.makeText(this, "请到文件管理 → 下载 → 中国法律手册 查看", Toast.LENGTH_LONG).show();
            }
        }
    }

    private void renderUpdatePanel() {
        new Thread(() -> {
            final int n = LawDb.get(this).total();
            final String ver = LawDb.get(this).meta("data_version", "");
            final String appVer = versionName();
            final String src = LawDb.get(this).meta("data_source", "开源法规镜像");
            final String statusLine = dataStatusLine();
            ui.post(() -> tvUpdateInfo.setText(
                    "当前离线法规：" + fmt(n) + " 部" + LF
                            + "数据日期：" + ver + LF
                            + "App 版本：" + appVer + LF
                            + "数据来源：" + src + LF
                            + statusLine + LF
                            + "· 离线全文随安装包携带，无网也能查" + LF
                            + "· 法规更新：在“设置”中下载最新离线数据包（laws.zip / laws.db）整库替换" + LF
                            + "· 检查 App 新版本：获取更新清单并下载安装"));
        }).start();
    }

    /** 后台数据包更新状态的展示文本（空=空闲）。 */
    private String dataStatusLine() {
        String st = App.pref(App.KEY_DATA_STATUS, "");
        if (st.length() == 0) return "";
        switch (st) {
            case "downloading":
                String pg = App.pref(App.KEY_DATA_PROGRESS, "");
                return "● 数据包更新中" + (pg.length() > 0 ? " " + pg + "%" : "…");
            case "installing":
                return "● 正在安装数据包…";
            case "done":
                return "● 数据包已更新到最新";
            case "failed":
                return "● 数据包后台更新失败，可手动下载";
            default:
                return "";
        }
    }

    private String versionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "未知";
        }
    }

    private static String truncate(String s, int n) {
        if (s == null) return "";
        return s.length() > n ? s.substring(0, n) + "…" : s;
    }

    private void checkAppUpdate() {
        final ProgressDialog pd = UpdateUi.checking(this);
        final boolean[] cancelled = {false};
        pd.setOnCancelListener(d -> cancelled[0] = true);
        new Thread(() -> {
            try {
                final UpdateManager.AppUpdate u = UpdateManager.checkAppUpdate(this);
                int current = getPackageManager().getPackageInfo(getPackageName(), 0).versionCode;
                ui.post(() -> {
                    if (cancelled[0]) return;
                    UpdateUi.dismissIfShowing(pd);
                    if (u != null && u.versionCode > current) showUpdateDialog(u);
                    else Toast.makeText(this, "已是最新版本", Toast.LENGTH_SHORT).show();
                });
            } catch (Exception e) {
                ui.post(() -> {
                    if (cancelled[0]) return;
                    UpdateUi.dismissIfShowing(pd);
                    UpdateUi.showCheckError(this, e.getMessage(), this::checkAppUpdate);
                });
            }
        }).start();
    }

    public void showUpdateDialog(final UpdateManager.AppUpdate u) {
        new AlertDialog.Builder(this)
                .setTitle("发现新版本 v" + u.versionName)
                .setMessage(TextUtils.isEmpty(u.changelog) ? "建议更新到最新版本。" : u.changelog)
                .setPositiveButton("立即更新", (d, w) -> downloadApk(u))
                .setNegativeButton("以后再说", null)
                .show();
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

    private void autoCheckUpdate() {
        if (!App.prefBool(App.KEY_AUTO_CHECK, true)) return;
        String today = new SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(new Date());
        if (today.equals(App.pref(App.KEY_LAST_CHECK, ""))) return;
        App.setPref(App.KEY_LAST_CHECK, today);
        new Thread(() -> {
            // 1) APK 版本检查（有新版本再弹提示）
            try {
                final UpdateManager.AppUpdate u = UpdateManager.checkAppUpdate(this);
                int current = getPackageManager().getPackageInfo(getPackageName(), 0).versionCode;
                if (u != null && u.versionCode > current) ui.post(() -> showUpdateDialog(u));
            } catch (Exception ignore) {
            }
            // 2) 数据包后台更新：下载进度与状态写入偏好，更新面板可见
            try {
                App.setPref(App.KEY_DATA_STATUS, "downloading");
                final int[] lastPg = {-1};
                UpdateManager.DataUpdate du = UpdateManager.silentCheckData(this, (done, total) -> {
                    if (total > 0) {
                        int p = (int) (done * 100 / total);
                        App.setPref(App.KEY_DATA_PROGRESS, String.valueOf(p));
                        if (p / 10 != lastPg[0] / 10) {
                            lastPg[0] = p;
                            ui.post(this::renderUpdatePanel);
                        }
                    }
                });
                if (du != null && du.db != null) {
                    App.setPref(App.KEY_DATA_STATUS, "installing");
                    LawDb.get(this).replaceWith(du.db);
                    LawDb.get(this).open();
                    App.setPref(App.KEY_DATA_VERSION, du.dataVersion);
                    String now = new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(new Date());
                    App.setPref(App.KEY_LAST_DATA_UPDATE, now);
                    App.setPref(App.KEY_DATA_STATUS, "done");
                    App.setPref(App.KEY_DATA_PROGRESS, "");
                    ui.post(this::refreshAfterDataUpdate);
                    ui.post(this::renderUpdatePanel);
                } else {
                    App.setPref(App.KEY_DATA_STATUS, "");
                    App.setPref(App.KEY_DATA_PROGRESS, "");
                    ui.post(this::renderUpdatePanel);
                }
            } catch (Exception e) {
                App.setPref(App.KEY_DATA_STATUS, "failed");
                App.setPref(App.KEY_DATA_PROGRESS, "");
                ui.post(this::renderUpdatePanel);
            }
        }).start();
    }

    /** 后台数据包替换后刷新副标题与列表。 */
    private void refreshAfterDataUpdate() {
        if (!opened) return;
        String ver = LawDb.get(this).meta("data_version", "");
        dataVersion = ver;
        int n = LawDb.get(this).total();
        tvSubtitle.setText("离线全文 " + fmt(n) + " 部 · 数据 " + ver);
        loadPage();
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
        if (tab != TAB_ALL) { switchTab(TAB_ALL); return; }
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

    private void openUrl(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "无法打开浏览器", Toast.LENGTH_SHORT).show();
        }
    }

    private int dp(int v) {
        return Math.round(getResources().getDisplayMetrics().density * v);
    }

    private static String fmt(int n) {
        return NumberFormat.getIntegerInstance(Locale.CHINA).format(n);
    }

    private class LawAdapter extends BaseAdapter {
        @Override
        public int getCount() { return data.size(); }

        @Override
        public Object getItem(int position) { return data.get(position); }

        @Override
        public long getItemId(int position) { return data.get(position).id; }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            View v = convertView;
            if (v == null) v = getLayoutInflater().inflate(R.layout.item_law, parent, false);
            Law l = data.get(position);
            TextView t = v.findViewById(R.id.tvTitle);
            TextView type = v.findViewById(R.id.tvType);
            TextView tag = v.findViewById(R.id.tvStatus);
            TextView officeTv = v.findViewById(R.id.tvOffice);
            TextView datesTv = v.findViewById(R.id.tvDates);
            TextView fileTv = v.findViewById(R.id.tvFile);
            RadioButton rb = v.findViewById(R.id.cbSelect);
            View dot = v.findViewById(R.id.roundDot);

            t.setText(l.title);

            // 类型徽标
            if (TextUtils.isEmpty(l.level)) {
                type.setVisibility(View.GONE);
            } else {
                type.setText(l.level);
                type.setVisibility(View.VISIBLE);
            }
            StatusHelper.applyTag(tag, l.status);

            // 机关 · 文号
            StringBuilder ob = new StringBuilder();
            if (l.office.length() > 0) ob.append(l.office);
            if (l.docNumber.length() > 0) {
                if (ob.length() > 0) ob.append(" · ");
                ob.append(l.docNumber);
            }
            officeTv.setText(ob.toString());
            officeTv.setVisibility(ob.length() == 0 ? View.GONE : View.VISIBLE);

            // 公布 / 施行日期
            StringBuilder db = new StringBuilder();
            if (l.publish.length() > 0) db.append("公布：").append(l.publish);
            if (l.effective.length() > 0) {
                if (db.length() > 0) db.append("　");
                db.append("施行：").append(l.effective);
            }
            datesTv.setText(db.toString());
            datesTv.setVisibility(db.length() == 0 ? View.GONE : View.VISIBLE);

            // 下载页：文件名 / 大小 / 时间
            StringBuilder fb = new StringBuilder();
            if (tab == TAB_DOWNLOAD) {
                String fn = downloads.fileName(l.id);
                boolean missing = fn != null && resolveExportedUri(l, fn) == null;
                if (fn != null) fb.append(missing ? "⚠️ " : "📄 ").append(fn);
                long sz = downloads.size(l.id);
                if (sz > 0) fb.append(" · ").append(fmtSize(sz));
                String tm = fmtTime(downloads.downloadTime(l.id));
                if (tm.length() > 0) fb.append(" · ").append(tm);
                if (missing) fb.append(" · 文件已缺失");
            }
            fileTv.setText(fb.toString());
            fileTv.setVisibility(fb.length() == 0 ? View.GONE : View.VISIBLE);

            // 选择框：全部/分类页勾选=加入待下载；下载页勾选=移除离线收藏。
            rb.setOnCheckedChangeListener(null);
            boolean checked = tab == TAB_DOWNLOAD ? downloads.isDownloaded(l.id) : selected.contains(l.id);
            rb.setChecked(checked);
            dot.setVisibility(checked ? View.VISIBLE : View.GONE);
            rb.setOnCheckedChangeListener((b, c) -> {
                dot.setVisibility(c ? View.VISIBLE : View.GONE);
                if (tab == TAB_DOWNLOAD) {
                    if (!c) {
                        downloads.remove(l.id);
                        Toast.makeText(MainActivity.this, "已移除离线收藏", Toast.LENGTH_SHORT).show();
                        loadPage();
                    }
                } else {
                    if (c) selected.add(l.id); else selected.remove(l.id);
                    refreshSelection();
                }
            });
            return v;
        }
    }
}
