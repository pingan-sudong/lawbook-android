#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通稿清洗 + 效力核定离线审计（只读，默认不改库）。

输出复核清单 JSON，分四类问题：
  news_drop / news_review   通稿或非规范文件嫌疑（按 clean_rules.json）
  missing_date              标“现行有效”但公布/施行日期均空，效力无依据
  tail_*                    附则（正文末尾）解析出的施行/废止与源库标注交叉核对
  abolish_no_date           已废止但缺废止日期

效力核定两条口径：
  1) 末尾附则解析：施行日期、本法废止/失效；排除“《旧名》同时废止”这类废止他人的表述；
  2) 官方标注：本脚本不联网，冲突项只标记进复核队列，不自动改状态；官方核定以发布机关官网为准。

用法：
  python3 tools/audit_status.py --db <laws.db> --out dist/status-audit.json
  python3 tools/audit_status.py --db <laws.db> --print        # 同时打印摘要样例
"""
import argparse
import datetime
import json
import os
import re
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RULES = os.path.join(ROOT, "tools", "clean_rules.json")

EFF_RE = re.compile(r"自(\d{4})年(\d{1,2})月(\d{1,2})日起施行")
# 主语为本法的废止/失效表述（紧贴：本条例/本规定…自××起废止）
SELF_ABOLISH_RE = re.compile(
    r"本(?:条例|规定|办法|解释|法|细则|规则|规程)(?:自\d{4}年\d{1,2}月\d{1,2}日)?"
    r"(?:起)?(?:废止|失效)")
# 废止旧法表述（排除，不改本法效力）
OLD_ABOLISH_RE = re.compile(r"《[^》]+》(?:同时)?废止")
# 明确指向旧规/抵触条款的表述，不视为本法自身废止
NON_SELF_MARK = ("相抵触", "不一致", "同时废止", "旧", "以前制定", "原")


def yn(y, mo, d):
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def tail_text(content: str) -> str:
    lines = [x.strip() for x in content.splitlines() if x.strip()]
    return "\n".join(lines[-12:])


def parse_tail(content: str) -> dict:
    """解析附则：施行日期、是否本法自身废止/失效。"""
    tail = tail_text(content)
    eff = ""
    m = EFF_RE.search(tail)
    if m:
        eff = yn(*m.groups())
    self_abolish = False
    for seg in re.split(r"[；;。\n]", tail):
        if OLD_ABOLISH_RE.search(seg):
            continue
        if any(m in seg for m in NON_SELF_MARK):
            continue
        if SELF_ABOLISH_RE.search(seg):
            self_abolish = True
            break
    return {"effective": eff, "self_abolish": self_abolish}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--rules", default=DEFAULT_RULES)
    ap.add_argument("--print", action="store_true", help="打印摘要与样例")
    args = ap.parse_args()

    rules = json.load(open(args.rules, encoding="utf-8"))
    drop_kw = rules["title_keywords"]["drop"]
    review_kw = rules["title_keywords"]["review"]
    body_sig = rules.get("body_signals", [])
    art_re = re.compile(rules["native_structure"]["article_regex"])

    db = sqlite3.connect(args.db)
    issues = []
    summary = {}

    for _id, title, level, status, pub, eff, abolish, content in db.execute(
            "SELECT _id,title,level,status,publish,effective,abolish_date,content FROM laws"):
        title = title or ""
        content = content or ""
        row = {"id": _id, "title": title, "level": level, "status": status,
               "publish": pub or "", "effective": eff or "", "source_url": ""}

        # 1) 通稿 / 非规范文件
        hit_drop = next((k for k in drop_kw if k in title), "")
        hit_review = next((k for k in review_kw if k in title), "")
        has_article = bool(art_re.search(content))
        body_news = any(s in content for s in body_sig)
        if hit_drop:
            issues.append({**row, "category": "news_drop", "action": "drop",
                           "detail": f"标题命中剔除关键词：{hit_drop}"})
            continue
        if hit_review or (body_news and not has_article):
            why = f"标题命中复核词：{hit_review}" if hit_review else "正文新闻叙述且无条文结构"
            issues.append({**row, "category": "news_review", "action": "review",
                           "detail": why})
            continue

        # 2) 效力无依据：现行有效但日期均空
        if status == "现行有效" and not pub and not eff:
            issues.append({**row, "category": "missing_date", "action": "review",
                           "detail": "标现行有效，但公布/施行日期均空"})

        # 3) 附则交叉核对
        tail = parse_tail(content)
        if tail["effective"]:
            if not eff:
                issues.append({**row, "category": "tail_effective_missing", "action": "review",
                               "detail": f"附则施行日期 {tail['effective']}，库内 effective 为空"})
            elif eff != tail["effective"]:
                issues.append({**row, "category": "tail_effective_review", "action": "review",
                               "detail": f"附则原始施行 {tail['effective']}，库内 {eff}（或为修订日期，口径待核）"})
        if tail["self_abolish"] and status == "现行有效":
            issues.append({**row, "category": "self_abolish_review", "action": "review",
                           "detail": "附则疑似本法废止/失效，库内标现行有效，待官方核定"})

        # 4) 已废止缺日期
        if status == "已废止" and not abolish:
            issues.append({**row, "category": "abolish_no_date", "action": "review",
                           "detail": "已废止但缺废止日期"})

    for it in issues:
        summary[it["category"]] = summary.get(it["category"], 0) + 1

    report = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "scanned": db.execute("SELECT COUNT(*) FROM laws").fetchone()[0],
        "issue_count": len(issues),
        "summary": dict(sorted(summary.items())),
        "issues": issues,
    }
    db.close()

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"扫描 {report['scanned']} 条，问题 {len(issues)} 条")
    for k, v in report["summary"].items():
        print(f"  {k}: {v}")
    if args.print:
        for cat in summary:
            sample = next((i for i in issues if i["category"] == cat), None)
            if sample:
                print(f"\n[{cat}] 样例：{sample['title'][:38]} — {sample['detail']}")


if __name__ == "__main__":
    main()
