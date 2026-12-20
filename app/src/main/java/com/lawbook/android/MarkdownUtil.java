package com.lawbook.android;

import android.graphics.Color;
import android.graphics.Typeface;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.text.style.StyleSpan;
import android.text.style.TypefaceSpan;

import java.util.ArrayList;
import java.util.List;

/**
 * 极简 Markdown 解析：只处理法规文本里实际出现的标题、段落、引用、列表和加粗。
 * 不引入第三方库，保证离线可用。
 */
public class MarkdownUtil {

    private static final char CR = (char) 13;
    private static final char LF = (char) 10;

    public static class Block {
        public static final int H2 = 1, H3 = 2, P = 3, QUOTE = 4, LIST = 5, RULE = 6;
        public String text;
        public int type;

        Block(String t, int ty) {
            text = t;
            type = ty;
        }
    }

    public static class Doc {
        public final List<Block> blocks = new ArrayList<>();
        public String plain = "";

        public List<List<Block>> paginate(int budget) {
            List<List<Block>> pages = new ArrayList<>();
            List<Block> cur = new ArrayList<>();
            int chars = 0;
            for (Block b : blocks) {
                int len = b.text.length() + (b.type == Block.P ? 1 : 0);
                if (!cur.isEmpty() && chars + len > budget) {
                    pages.add(cur);
                    cur = new ArrayList<>();
                    chars = 0;
                }
                cur.add(b);
                chars += len;
            }
            if (!cur.isEmpty()) pages.add(cur);
            if (pages.isEmpty()) pages.add(new ArrayList<Block>());
            return pages;
        }
    }

    public static Doc parse(String md) {
        Doc doc = new Doc();
        if (md == null) md = "";
        String[] lines = md.replace(String.valueOf(CR) + String.valueOf(LF), String.valueOf(LF))
                .replace(String.valueOf(CR), String.valueOf(LF))
                .split(String.valueOf(LF), -1);
        boolean inMeta = md.contains("INFO END");
        StringBuilder plain = new StringBuilder();
        for (String raw : lines) {
            String line = raw.trim();
            if (line.length() == 0) continue;
            if (line.startsWith("<!--") && line.contains("INFO END")) {
                inMeta = false;
                continue;
            }
            if (line.startsWith("# ")) continue; // 标题已在页头显示
            if (inMeta) continue;                // 题注/公布信息由界面单独显示
            if (line.startsWith("## ")) {
                doc.blocks.add(new Block(clean(line.substring(3)), Block.H2));
                plain.append(line.substring(3)).append(LF);
            } else if (line.startsWith("### ")) {
                doc.blocks.add(new Block(clean(line.substring(4)), Block.H3));
                plain.append(line.substring(4)).append(LF);
            } else if (line.startsWith("#### ")) {
                doc.blocks.add(new Block(clean(line.substring(5)), Block.H3));
                plain.append(line.substring(5)).append(LF);
            } else if (line.startsWith(">")) {
                String t = clean(line.substring(1).trim());
                if (t.length() > 0) {
                    doc.blocks.add(new Block(t, Block.QUOTE));
                    plain.append(t).append(LF);
                }
            } else if (line.equals("---") || line.equals("***")) {
                doc.blocks.add(new Block("", Block.RULE));
            } else if (isListItem(line)) {
                doc.blocks.add(new Block("· " + clean(line.substring(1).trim()), Block.LIST));
                plain.append(line.substring(1).trim()).append(LF);
            } else {
                String t = clean(line);
                if (t.length() > 0) {
                    doc.blocks.add(new Block(t, Block.P));
                    plain.append(t).append(LF);
                }
            }
        }
        doc.plain = plain.toString();
        return doc;
    }

    private static boolean isListItem(String line) {
        if (line.length() < 2) return false;
        char c0 = line.charAt(0);
        return (c0 == '-' || c0 == '*') && Character.isWhitespace(line.charAt(1));
    }

    /** 去掉行内标记，保留可读文本 */
    private static String clean(String s) {
        s = s.replace("**", "").replace("__", "").replace("`", "");
        s = stripLinks(s);
        s = stripTags(s);
        return s.trim();
    }

    /** 手工解析 [text](url)，保留 text，避免正则转义 */
    private static String stripLinks(String s) {
        StringBuilder out = new StringBuilder();
        int i = 0;
        while (i < s.length()) {
            if (s.charAt(i) == '[') {
                int close = s.indexOf(']', i);
                if (close > i && close + 1 < s.length() && s.charAt(close + 1) == '(') {
                    int paren = s.indexOf(')', close + 1);
                    if (paren > close + 1) {
                        out.append(s, i + 1, close);
                        i = paren + 1;
                        continue;
                    }
                }
            }
            out.append(s.charAt(i));
            i++;
        }
        return out.toString();
    }

    /** 去掉 <tag> 形式的 HTML 标签 */
    private static String stripTags(String s) {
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

    public static CharSequence render(List<Block> page, float baseSp) {
        SpannableStringBuilder sb = new SpannableStringBuilder();
        for (int i = 0; i < page.size(); i++) {
            Block b = page.get(i);
            if (b.type == Block.RULE) {
                sb.append(LF + "────────────────" + LF + LF);
                continue;
            }
            if (b.type == Block.H2 || b.type == Block.H3) sb.append(LF);
            int start = sb.length();
            sb.append(b.text);
            int end = sb.length();
            if (b.type == Block.H2) {
                sb.setSpan(new StyleSpan(Typeface.BOLD), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sb.setSpan(new RelativeSizeSpan(1.18f), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sb.append(LF);
            } else if (b.type == Block.H3) {
                sb.setSpan(new StyleSpan(Typeface.BOLD), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sb.setSpan(new RelativeSizeSpan(1.07f), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sb.append(LF);
            } else if (b.type == Block.QUOTE) {
                sb.setSpan(new ForegroundColorSpan(Color.parseColor("#6B7280")), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sb.append(LF);
            } else if (b.type == Block.LIST) {
                sb.append(LF);
            } else {
                sb.append(LF).append(LF);
            }
        }
        return sb;
    }

    /** 供 PDF 使用：按块返回，便于逐段排版 */
    public static List<Block> blocks(Doc doc) {
        return doc.blocks;
    }

    public static Typeface bodyTypeface() {
        return Typeface.create(Typeface.SANS_SERIF, Typeface.NORMAL);
    }

    public static Typeface titleTypeface() {
        return Typeface.create(Typeface.SERIF, Typeface.BOLD);
    }

    /** 仅有样式用途，避免某些设备 TypefaceSpan 需要字符串构造 */
    public static Object mono() {
        return new TypefaceSpan("monospace");
    }
}
