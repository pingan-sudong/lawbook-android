#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双线更新 · 标题占位入库工具（2a）。

场景：官方栏目已公布新规名称、但正文尚未被镜像/本库收录时，先把标题作为
“占位条目”入库；用户在 App 内看到标题后，可跳转官方网站查阅正文。待后续镜像
或官方补录到正文，再由对账流程（2b/对账脚本）把占位行转为完整条目。

占位行标记：
  source='official'，patch_status='title_only'，has_content=0，
  content_hash=''，source_url 存官网详情链接，fetched_at 记录入库日期。

清单 JSON 格式（数组，对象字段）：
  title        必填，规范全称
  doc_number   文号（可空）
  publish      公布日期 YYYY-MM-DD（可空）
  effective    施行日期 YYYY-MM-DD（可空）
  office       发布机关（可空）
  level        级别：法律 / 行政法规 / 司法解释 / 部门规章 / 地方性法规（可空）
  category     分类（可空）
  url          官网详情链接（可空，但占位条目建议必填）
  source_name  清单来源栏目名（可空，仅备注）

用法：
  python3 tools/import_titles.py --db <laws.db> --json titles.json [--dry-run]
  python3 tools/import_titles.py --db <laws.db> --json titles.json \
      --level 司法解释 --office 最高人民法院
"""
import argparse
import datetime
import json
import sqlite3
import unicodedata

SKIP_PUNCT = " 《》()（）〔〕[]【】「」·,，。、:：;；-—_/\"'"


def norm(s: str) -> str:
    """标题归一化：NFKC + 去除书名号/空格/标点，用于跨写法去重。"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    return "".join(c for c in s if c not in SKIP_PUNCT)


def placeholder_content(url: str) -> str:
    if url:
        return f"（本条为标题占位，正文暂未收录，请到官方网站查阅：{url}）"
    return "（本条为标题占位，正文暂未收录，具体以官方公布文本为准。）"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--json", required=True, help="标题清单 JSON 文件")
    ap.add_argument("--level", default="", help="清单级别兜底（条目未填 level 时使用）")
    ap.add_argument("--office", default="", help="发布机关兜底")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不写库")
    args = ap.parse_args()

    items = json.load(open(args.json, encoding="utf-8"))
    if not isinstance(items, list):
        raise SystemExit("清单 JSON 必须是数组")

    # 批次内先按文号（无文号按归一化标题）归并，重复条目合并到一条，字段取更全者
    merged, order = {}, []
    dup_in_batch = 0
    for raw in items:
        title = (raw.get("title") or "").strip()
        if not title:
            continue
        number = (raw.get("doc_number") or "").strip()
        key = ("num", number) if number else ("title", norm(title))
        if key not in merged:
            merged[key] = dict(raw, title=title)
            order.append(key)
        else:
            dup_in_batch += 1
            base = merged[key]
            for f in ("publish", "effective", "office", "level", "category", "url", "source_name"):
                if not (base.get(f) or "") and raw.get(f):
                    base[f] = raw[f]
            if len(norm(raw["title"])) > len(norm(base["title"])):
                base["title"] = raw["title"]
    items = [merged[k] for k in order]

    today = datetime.date.today().isoformat()
    db = sqlite3.connect(args.db)

    # 预载全库标题归一化索引（无文号条目按标题去重）
    existing = db.execute(
        "SELECT _id, title, doc_number, has_content FROM laws"
    ).fetchall()
    by_num = {r[2]: r for r in existing if r[2]}
    by_title = {norm(r[1]): r for r in existing}

    added, updated, skipped = [], [], []

    for it in items:
        title = (it.get("title") or "").strip()
        if not title:
            continue
        number = (it.get("doc_number") or "").strip()
        url = (it.get("url") or "").strip()
        level = (it.get("level") or args.level or "").strip()
        office = (it.get("office") or args.office or "").strip()
        category = (it.get("category") or level or "").strip()
        publish = (it.get("publish") or "").strip()
        effective = (it.get("effective") or "").strip()
        source_name = (it.get("source_name") or "").strip()

        hit = by_num.get(number) if number else None
        if hit is None:
            hit = by_title.get(norm(title))

        if hit is not None:
            _id, _t, _num, has = hit
            if has == 1:
                skipped.append((title, "已有正文，不覆盖"))
                continue
            # 已是占位：更新元数据与链接
            if not args.dry_run:
                db.execute(
                    """UPDATE laws SET level=?, category=?, office=?, doc_number=?,
                       publish=?, effective=?, source_url=?, note=?, content=?
                       WHERE _id=?""",
                    (level, category, office, number, publish, effective, url,
                     f"标题占位；来源：{source_name}" if source_name else "标题占位",
                     placeholder_content(url), _id),
                )
            updated.append(title)
            continue

        note = "标题占位，正文待更新，以官方公布文本为准"
        if source_name:
            note += f"；来源：{source_name}"
        row = (
            title, level, category, office, number, publish, effective, "",
            "", note, placeholder_content(url),
            "official", "title_only", url, today, "", None, "", 0,
        )
        if not args.dry_run:
            nid = db.execute("SELECT COALESCE(MAX(_id),0)+1 FROM laws").fetchone()[0]
            db.execute(
                """INSERT INTO laws(_id,title,level,category,office,doc_number,publish,
                   effective,abolish_date,status,note,content,source,patch_status,
                   source_url,fetched_at,verify_at,mirror_id,content_hash,has_content)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (nid,) + row,
            )
        added.append(title)

    if not args.dry_run:
        n = db.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
        chars = db.execute("SELECT SUM(length(content)) FROM laws").fetchone()[0] or 0
        db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('count',?)", (str(n),))
        db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('chars',?)", (str(chars),))
        db.commit()

    print(f"清单条目：{len(items)}（批次内归并重复 {dup_in_batch} 条）")
    print(f"新增占位：{len(added)}")
    for t in added:
        print("  +", t)
    print(f"更新占位：{len(updated)}")
    for t in updated:
        print("  ~", t)
    print(f"跳过（已有正文）：{len(skipped)}")
    for t, why in skipped:
        print("  -", t, why)
    if args.dry_run:
        print("\n[dry-run] 未写库")
    else:
        n = db.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
        print(f"\n完成：laws 共 {n} 行")
    db.close()


if __name__ == "__main__":
    main()
