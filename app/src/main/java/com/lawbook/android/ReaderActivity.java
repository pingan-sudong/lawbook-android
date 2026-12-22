package com.lawbook.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.View;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

/** 阅读页：信息卡片 + 字号调节、分页浏览、导出 Markdown / PDF */
public class ReaderActivity extends Activity {

    private static final int PAGE_BUDGET = 900;
    private static final char LF = (char) 10;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Law law;
    private MarkdownUtil.Doc doc;
    private List<List<MarkdownUtil.Block>> pages = new ArrayList<>();
    private int pageIndex = 0;
    private int fontSp = 17;

    private TextView tvTitle, tvStatus, tvOffice, tvDocNumber, tvPublish, tvEffective,
            tvAbolish, tvNote, tvBody, tvPage, btnPrev, btnNext;
    private TextView placeholderBox, tvPlaceholder, btnOpenSite;
    private ScrollView scroll;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_reader);

        long id = getIntent().getLongExtra("id", 0);
        tvTitle = findViewById(R.id.tvTitle);
        tvStatus = findViewById(R.id.tvStatus);
        tvOffice = findViewById(R.id.tvOffice);
        tvDocNumber = findViewById(R.id.tvDocNumber);
        tvPublish = findViewById(R.id.tvPublish);
        tvEffective = findViewById(R.id.tvEffective);
        tvAbolish = findViewById(R.id.tvAbolish);
        tvNote = findViewById(R.id.tvNote);
        tvBody = findViewById(R.id.tvBody);
        tvPage = findViewById(R.id.tvPage);
        btnPrev = findViewById(R.id.btnPrevPage);
        btnNext = findViewById(R.id.btnNextPage);
        scroll = findViewById(R.id.scroll);
        placeholderBox = findViewById(R.id.placeholderBox);
        tvPlaceholder = findViewById(R.id.tvPlaceholder);
        btnOpenSite = findViewById(R.id.btnOpenSite);

        try {
            fontSp = Integer.parseInt(App.pref(App.KEY_FONT, "17"));
        } catch (Exception e) {
            fontSp = 17;
        }
        tvBody.setTextSize(fontSp);

        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
        findViewById(R.id.btnFontMinus).setOnClickListener(v -> changeFont(-1));
        findViewById(R.id.btnFontPlus).setOnClickListener(v -> changeFont(1));
        findViewById(R.id.btnDownload).setOnClickListener(v -> showDownloadDialog());
        findViewById(R.id.btnFeedback).setOnClickListener(v -> showFeedback());
        btnPrev.setOnClickListener(v -> turnPage(-1));
        btnNext.setOnClickListener(v -> turnPage(1));

        new Thread(() -> {
            final Law l = LawDb.get(this).byId(id);
            ui.post(() -> bind(l));
        }).start();
    }

    private void bind(Law l) {
        if (l == null) {
            Toast.makeText(this, "未找到该法规", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }
        law = l;
        tvTitle.setText(l.title);
        StatusHelper.applyTag(tvStatus, l.status);

        setLine(tvOffice, "发布机关：", l.office);
        setLine(tvDocNumber, "发文文号：", l.docNumber);
        setLine(tvPublish, "公布日期：", l.publish);
        setLine(tvEffective, "施行日期：", l.effective);
        if (!TextUtils.isEmpty(l.abolishDate)) {
            tvAbolish.setText("废止日期：" + l.abolishDate);
            tvAbolish.setVisibility(View.VISIBLE);
        } else {
            tvAbolish.setVisibility(View.GONE);
        }

        if (!TextUtils.isEmpty(l.note)) {
            tvNote.setText(l.note);
            tvNote.setVisibility(View.VISIBLE);
        } else if (StatusHelper.ABOLISH.equals(l.status)) {
            tvNote.setText("本文件已废止，不得作为现行裁判依据；历史案件适用请以主管机关公布文本为准。");
            tvNote.setVisibility(View.VISIBLE);
        } else {
            tvNote.setVisibility(View.GONE);
        }

        if (!l.hasContent) {
            showPlaceholder(l);
            return;
        }

        doc = MarkdownUtil.parse(l.content);
        pages = doc.paginate(PAGE_BUDGET);
        int saved = 0;
        try {
            saved = Integer.parseInt(App.pref("pos_" + l.id, "0"));
        } catch (Exception ignore) {
        }
        pageIndex = Math.min(Math.max(0, saved), pages.size() - 1);
        renderPage();
    }

    private void setLine(TextView tv, String label, String value) {
        if (TextUtils.isEmpty(value)) {
            tv.setVisibility(View.GONE);
        } else {
            tv.setText(label + value);
            tv.setVisibility(View.VISIBLE);
        }
    }

    /** 标题占位态：隐藏正文与翻页，提示并提供官网原文入口。 */
    private void showPlaceholder(Law l) {
        tvBody.setVisibility(View.GONE);
        placeholderBox.setVisibility(View.VISIBLE);
        btnPrev.setVisibility(View.GONE);
        btnNext.setVisibility(View.GONE);
        tvPage.setVisibility(View.GONE);
        if (!TextUtils.isEmpty(l.sourceUrl)) {
            btnOpenSite.setVisibility(View.VISIBLE);
            btnOpenSite.setOnClickListener(v -> openSite(l.sourceUrl));
        } else {
            btnOpenSite.setVisibility(View.GONE);
        }
    }

    private void openSite(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "没有可打开链接的浏览器", Toast.LENGTH_LONG).show();
        }
    }

    private void changeFont(int delta) {
        fontSp = Math.max(13, Math.min(30, fontSp + delta));
        App.setPref(App.KEY_FONT, String.valueOf(fontSp));
        tvBody.setTextSize(fontSp);
        renderPage();
    }

    private void turnPage(int delta) {
        int n = pageIndex + delta;
        if (n < 0 || n >= pages.size()) return;
        pageIndex = n;
        renderPage();
        scroll.scrollTo(0, 0);
    }

    private void renderPage() {
        if (pages.isEmpty()) return;
        if (pageIndex >= pages.size()) pageIndex = pages.size() - 1;
        List<MarkdownUtil.Block> page = pages.get(pageIndex);
        tvBody.setText(MarkdownUtil.render(page, fontSp));
        tvPage.setText("第 " + (pageIndex + 1) + " / " + pages.size() + " 页");
        btnPrev.setAlpha(pageIndex > 0 ? 1f : 0.35f);
        btnNext.setAlpha(pageIndex < pages.size() - 1 ? 1f : 0.35f);
        if (law != null) App.setPref("pos_" + law.id, String.valueOf(pageIndex));
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (law != null) App.setPref("pos_" + law.id, String.valueOf(pageIndex));
    }

    private void showFeedback() {
        if (law == null) return;
        new AlertDialog.Builder(this)
                .setTitle("纠错反馈")
                .setMessage("如发现条文缺漏、效力标注有误，请记录以下信息并反馈给开发者：" + LF + LF
                        + "标题：" + law.title + LF
                        + "文号：" + (TextUtils.isEmpty(law.docNumber) ? "—" : law.docNumber) + LF
                        + "发布机关：" + (TextUtils.isEmpty(law.office) ? "—" : law.office) + LF + LF
                        + "本应用数据以国家法律法规数据库、国家规章库及发布机关公布的正式文本为准。")
                .setPositiveButton("知道了", null)
                .show();
    }

    private void showDownloadDialog() {
        if (law == null) return;
        if (!law.hasContent) {
            Toast.makeText(this, "本条暂无正文，暂不支持导出", Toast.LENGTH_SHORT).show();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("导出全文")
                .setItems(new String[]{"Markdown（.md）", "PDF（.pdf）"}, (d, which) -> export(which == 0))
                .setCancelable(true)
                .setNegativeButton("关闭", null)
                .show();
    }

    private void export(final boolean md) {
        final ProgressDialog pd = new ProgressDialog(this);
        pd.setMessage(md ? "正在生成 Markdown…" : "正在生成 PDF，请稍候…");
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            try {
                final Exporter.Result r = md ? Exporter.exportMarkdown(this, law)
                        : Exporter.exportPdf(this, law);
                ui.post(() -> {
                    pd.dismiss();
                    new AlertDialog.Builder(this)
                            .setTitle("导出完成")
                            .setMessage("已保存到：" + LF + r.path)
                            .setCancelable(true)
                            .setPositiveButton("打开", (d, w) -> openFile(r))
                            .setNegativeButton("关闭", null)
                            .show();
                });
            } catch (final Exception e) {
                ui.post(() -> {
                    pd.dismiss();
                    Toast.makeText(this, "导出失败：" + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private void openFile(Exporter.Result r) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW);
            String mime = r.name.endsWith(".pdf") ? "application/pdf" : "text/markdown";
            i.setDataAndType(r.uri, mime);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            Toast.makeText(this, "没有可打开该文件的应用，请到文件管理器查看", Toast.LENGTH_LONG).show();
        }
    }
}
