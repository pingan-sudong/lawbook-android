#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线元数据回填：用 lawtext/law-flk-vol1 的 records.json 补本机库空缺的发文机关、
公布日期、施行日期。

规则（保守、可回滚）：
- 仅按标题归一化“完全一致”才匹配；
- 只补本机为空的字段，已解析出的机关/日期一律不覆盖；
- 不回填效力状态（状态码口径在不同来源间存在歧义，需人工核对）；
- 日期必须是 YYYY-MM-DD 格式。

用法：
  python3 tools/backfill_metadata.py --db app/src/main/assets/laws.db \
      --records /path/to/records.json [--dry-run]
"""
import argparse
import json
import re
import sqlite3
import unicodedata

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SKIP_PUNCT = " 《》()（）〔〕[]【】「」·,，。、:：;；-—_/\"'"


def norm(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    return "".join(c for c in s if c not in SKIP_PUNCT)


def load_records(path):
    data = json.load(open(path, encoding="utf-8"))
    if isinstance(data, dict) and "data" in data:
        data = data["data"]
    rmap = {}
    for r in data:
        k = norm(r.get("title", ""))
        if not k:
            continue
        old = rmap.get(k)
        # 同标题多版本时，优先保留机关非空的记录
        if old is None or (not old.get("zdjgName") and r.get("zdjgName")):
            rmap[k] = r
    return rmap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rmap = load_records(args.records)
    db = sqlite3.connect(args.db)
    rows = db.execute(
        "SELECT _id, title, level, office, publish, effective FROM laws"
    ).fetchall()

    stats = {"matched": 0, "office": 0, "publish": 0, "effective": 0}
    updates = []
    for _id, title, level, office, pub, eff in rows:
        r = rmap.get(norm(title))
        if not r:
            continue
        stats["matched"] += 1
        new_office = office
        new_pub = pub
        new_eff = eff
        if not office and r.get("zdjgName"):
            new_office = r["zdjgName"]
            stats["office"] += 1
        if not pub and r.get("gbrq") and DATE_RE.match(r["gbrq"]):
            new_pub = r["gbrq"]
            stats["publish"] += 1
        if not eff and r.get("sxrq") and DATE_RE.match(r["sxrq"]):
            new_eff = r["sxrq"]
            stats["effective"] += 1
        if (new_office, new_pub, new_eff) != (office, pub, eff):
            updates.append((new_office, new_pub, new_eff, _id))

    print(f"本地 {len(rows)} 条，匹配 {stats['matched']} 条")
    print(f"补发文机关 {stats['office']}，补公布日期 {stats['publish']}，补施行日期 {stats['effective']}")

    if args.dry_run:
        print("dry-run，未写库")
        return

    for office, pub, eff, _id in updates:
        db.execute(
            "UPDATE laws SET office=?, publish=?, effective=? WHERE _id=?",
            (office, pub, eff, _id),
        )
    db.execute(
        "INSERT OR REPLACE INTO meta(k,v) VALUES('metadata_note',?)",
        ("发文机关/公布/施行日期由 lawtext 开源 records.json 按标题精确匹配离线回填，仅补空缺，未改动效力状态。",),
    )
    db.commit()
    db.close()
    print(f"已写入 {len(updates)} 条更新")


if __name__ == "__main__":
    main()
