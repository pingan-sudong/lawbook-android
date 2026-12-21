package com.lawbook.android;

import android.content.Context;
import android.graphics.Color;
import android.widget.TextView;

/** 法规时效性标签的渲染：颜色、文案、兜底规则。 */
public final class StatusHelper {

    private StatusHelper() {}

    public static final String OK = "现行有效";
    public static final String ABOLISH = "已废止";
    public static final String PENDING = "尚未施行";
    public static final String PARTIAL = "部分修改";

    /** 内置兜底废止清单（标题片段 → 废止依据），仅作源数据缺失时的安全修正。 */
    private static final String[][] ABOLISH_FALLBACK = {
            {"合同法》若干问题的解释（一）", "法释〔2020〕16号《最高人民法院关于废止部分司法解释及相关规范性文件的决定》，自2021-01-01起废止"},
            {"合同法》若干问题的解释（二）", "法释〔2020〕16号《最高人民法院关于废止部分司法解释及相关规范性文件的决定》，自2021-01-01起废止"},
    };

    /** 应用兜底规则：返回修正后的 status / note。 */
    public static Law normalize(Law l) {
        if (l == null) return l;
        if (l.title == null) l.title = "";
        if (l.level == null) l.level = "";
        if (l.category == null) l.category = "";
        if (l.office == null) l.office = "";
        if (l.docNumber == null) l.docNumber = "";
        if (l.publish == null) l.publish = "";
        if (l.effective == null) l.effective = "";
        if (l.abolishDate == null) l.abolishDate = "";
        if (l.status == null) l.status = "";
        if (l.note == null) l.note = "";
        if (l.content == null) l.content = "";
        if (l.status.length() == 0) l.status = OK;
        for (String[] fb : ABOLISH_FALLBACK) {
            if (l.title != null && l.title.contains(fb[0])) {
                l.status = ABOLISH;
                if (l.note == null || l.note.length() == 0) l.note = fb[1];
                if (l.abolishDate == null || l.abolishDate.length() == 0) l.abolishDate = "2021-01-01";
            }
        }
        return l;
    }

    public static int textColor(String status) {
        switch (status == null ? "" : status) {
            case ABOLISH: return Color.parseColor("#C0392B");
            case PENDING: return Color.parseColor("#B8860B");
            case PARTIAL: return Color.parseColor("#D97706");
            default: return Color.parseColor("#1E8E5A");
        }
    }

    public static int bgColor(String status) {
        switch (status == null ? "" : status) {
            case ABOLISH: return Color.parseColor("#FBEAE8");
            case PENDING: return Color.parseColor("#FBF3DF");
            case PARTIAL: return Color.parseColor("#FDF0E0");
            default: return Color.parseColor("#E6F4EC");
        }
    }

    /** 给状态标签 TextView 设置颜色与文案。 */
    public static void applyTag(TextView tv, String status) {
        if (status == null || status.length() == 0) status = OK;
        tv.setText(status);
        tv.setTextColor(textColor(status));
        tv.setBackgroundResource(R.drawable.bg_status_tag);
        tv.getBackground().setTint(bgColor(status));
    }
}
