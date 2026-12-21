#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按法规级别确定性补全空缺的发文机关（仅补空缺，不覆盖已解析值）。

规则（保守、可解释）：
- 行政法规：依《行政法规制定程序条例》由国务院制定，机关空缺 -> 国务院；
- 部门规章：category 即制定部门（如财政部、公安部、市场监督管理总局），机关空缺 -> category；
- 地方性法规：category 只到省/自治区/直辖市，无法判断具体市/州人大常委会，不臆造，保留空缺；
- 司法解释、法律：标题无法可靠区分最高法/最高检或人大常委会，保留空缺。

用法：
  python3 tools/fill_office_rules.py --db app/src/main/assets/laws.db [--dry-run]
"""
import argparse
import sqlite3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    rows = db.execute(
        "SELECT _id, title, level, category, office FROM laws"
    ).fetchall()

    updates = []
    n_gov = 0
    n_dept = 0
    for _id, title, level, category, office in rows:
        if office and office.strip():
            continue
        new_office = None
        if level == "行政法规":
            new_office = "国务院"
            n_gov += 1
        elif level == "部门规章" and category and category.strip():
            new_office = category.strip()
            n_dept += 1
        if new_office:
            updates.append((new_office, _id))

    print(f"本地 {len(rows)} 条；行政法规补国务院 {n_gov} 条，部门规章补部门 {n_dept} 条")

    if args.dry_run:
        print("dry-run，未写库")
        return

    for office, _id in updates:
        db.execute("UPDATE laws SET office=? WHERE _id=?", (office, _id))
    db.execute(
        "INSERT OR REPLACE INTO meta(k,v) VALUES('office_rule_note',?)",
        ("机关空缺按级别确定性回填：行政法规=国务院，部门规章=制定部门；仅补空缺，未覆盖已有值，未改动效力状态。",),
    )
    db.commit()
    db.close()
    print(f"已写入 {len(updates)} 条更新")


if __name__ == "__main__":
    main()
