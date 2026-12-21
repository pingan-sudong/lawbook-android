#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按标题把最高法官网解析到的法释号回填到本地库司法解释（仅补空缺，不覆盖已有值）。

匹配口径（从严）：
1. 标题归一化后完全一致；
2. 去机关前缀后核心一致，且该核心在官网映射中唯一（避免两高/单高混配）；
3. 文号年份与公布年份相差不超过 --max-year-gap（默认 2 年）；日期缺失放行。
被 --blocked 列出的标题一律跳过（人工复核存疑项）。

用法：
  python3 tools/backfill_spc_number.py --db ../dist/laws-full.db --map tools/spc_numbers.json \
      [--blocked tools/spc_blocked.txt] [--dry-run] [--skipped out.txt]
"""
import argparse
import json
import re
import sqlite3
import unicodedata

SKIP_PUNCT = " 《》()（）〔〕[]【】「」·,，。、:：;；-—_/\"'"
ORG_PREFIX = re.compile(r"^(最高人民法院、最高人民检察院|最高人民法院|最高人民检察院)")


def norm(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    return "".join(c for c in s if c not in SKIP_PUNCT)


def core(s: str) -> str:
    return ORG_PREFIX.sub("", norm(s))


def year_ok(num: str, publish: str, gap: int = 2) -> bool:
    """文号年份与公布年份比对。
    镜像日期 ≤2019 视为较可信的原件日期，执行相差 ≤gap 护栏（拦下修订号套原件）；
    ≥2020 多为快照/现行日期，不据此判误配，直接放行。缺日期放行。"""
    yn = re.search(r"(\d{4})", num or "")
    yp = re.search(r"(\d{4})", publish or "")
    if not yn or not yp:
        return True
    pyear = int(yp.group(1))
    if pyear > 2019:
        return True
    return abs(int(yn.group(1)) - pyear) <= gap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--map", default="tools/spc_numbers.json")
    ap.add_argument("--blocked")
    ap.add_argument("--max-year-gap", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--samples")
    ap.add_argument("--skipped")
    args = ap.parse_args()

    mapping = json.load(open(args.map, encoding="utf-8"))
    by_full, by_core, core_cnt = {}, {}, {}
    for k, v in mapping.items():
        by_full[k] = v
        c = core(v["title"])
        if c:
            core_cnt[c] = core_cnt.get(c, 0) + 1
            by_core.setdefault(c, v)

    blocked = set()
    if args.blocked:
        for line in open(args.blocked, encoding="utf-8"):
            line = line.strip()
            if line:
                blocked.add(norm(line.split("|")[-1]))

    db = sqlite3.connect(args.db)
    rows = db.execute(
        "SELECT _id,title,doc_number,publish FROM laws WHERE level='司法解释'"
    ).fetchall()

    filled, unmatched, skipped, samples = 0, 0, [], []
    updates = []
    for _id, title, num, publish in rows:
        if num:
            continue
        nf, nc = norm(title), core(title)
        rec = by_full.get(nf)
        if not rec and core_cnt.get(nc, 0) == 1:
            rec = by_core.get(nc)
        if not rec or not rec["num"]:
            unmatched += 1
            continue
        if nf in blocked or nc in blocked:
            skipped.append(f"{rec['num']} | {publish} | {title[:34]}")
            continue
        if not year_ok(rec["num"], publish, args.max_year_gap):
            skipped.append(f"{rec['num']} | {publish} | {title[:34]}")
            continue
        updates.append((rec["num"], _id))
        filled += 1
        if len(samples) < 80:
            samples.append(f"{rec['num']} | {title[:34]}")

    print(f"司法解释 {len(rows)} 条；可补 {filled}，存疑跳过 {len(skipped)}，仍无来源 {unmatched}")
    if args.samples:
        open(args.samples, "w", encoding="utf-8").write("\n".join(samples))
    if args.skipped:
        open(args.skipped, "w", encoding="utf-8").write("\n".join(skipped))
    if args.dry_run:
        print("dry-run，未写库")
        return

    for num, _id in updates:
        db.execute("UPDATE laws SET doc_number=? WHERE _id=?", (num, _id))
    db.execute(
        "INSERT OR REPLACE INTO meta(k,v) VALUES('spc_number_note',?)",
        ("司法解释法释号由最高人民法院官网栏目按标题精确匹配离线回填，仅补空缺，未覆盖已有值。",),
    )
    db.commit()
    db.close()
    print(f"已写入 {len(updates)} 条")


if __name__ == "__main__":
    main()
