#!/usr/bin/env python3
"""以内置库标题对齐全量库的发文机关（office）。

仅同步机关，不动文号/级别/日期/效力。规则：
- 标题在全库唯一机关集合中且只有 1 个非空机关：内置库机关与之一致即可，不一致则覆盖；
- 同一标题对应多个机关（跨级别/新旧版本）：跳过，不猜；
- 全库缺失的标题：保留内置原值；
- 历史机关（政协、中央人民政府委员会）保留不动。
"""
import sqlite3, os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
FULL = os.path.join(BASE, "dist", "laws-full.db")
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets", "laws.db")

KEEP = {"中国人民政治协商会议", "中央人民政府委员会"}


def main():
    f = sqlite3.connect(FULL)
    full_office = defaultdict(set)
    for t, o in f.execute("SELECT title, office FROM laws"):
        if o:
            full_office[t].add(o)
    f.close()

    a = sqlite3.connect(ASSETS)
    stats = defaultdict(lambda: {"upd": 0, "amb": 0, "miss": 0, "ok": 0})
    for _id, level, title, office in a.execute("SELECT _id, level, title, office FROM laws"):
        st = stats[level]
        if title not in full_office:
            st["miss"] += 1; continue
        orgs = full_office[title]
        if len(orgs) > 1:
            st["amb"] += 1; continue
        target = next(iter(orgs))
        if office in KEEP:
            st["ok"] += 1; continue
        if office == target:
            st["ok"] += 1; continue
        a.execute("UPDATE laws SET office=? WHERE _id=?", (target, _id))
        st["upd"] += 1
    a.commit(); a.close()

    print("级别 | 覆盖 | 多机关跳过 | 全库缺失 | 已一致")
    for lv, st in sorted(stats.items()):
        print(f"{lv} | {st['upd']} | {st['amb']} | {st['miss']} | {st['ok']}")


if __name__ == "__main__":
    main()
