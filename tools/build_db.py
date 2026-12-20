#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从开源数据仓库 LawRefBook/Laws 生成 Android 离线法规库 laws.db。

用法：
  git clone --depth 1 https://github.com/LawRefBook/Laws.git
  python3 tools/build_db.py --laws ../Laws --out app/src/main/assets/laws.db

数据仓库本身由脚本从国家法律法规数据库（flk.npc.gov.cn）与国家规章库同步，
本脚本只负责把 sqlite 元数据与 Markdown 正文合并成一个可直接打包的库。
"""
import argparse
import datetime
import hashlib
import os
import re
import sqlite3
import sys


def find_md(root, folder, name, pub):
    cands = []
    if pub:
        cands.append(os.path.join(root, folder, f"{name}({pub}).md"))
    cands.append(os.path.join(root, folder, f"{name}.md"))
    if name.startswith("民法典 "):
        cands.append(os.path.join(root, folder, name[4:] + ".md"))
    for p in cands:
        if os.path.exists(p):
            return p
    return None


def insert_rows(out, db_path, root, level_override=None, category_override=None, id_prefix=""):
    src = sqlite3.connect(db_path)
    cats = {r[0]: (r[1], r[2]) for r in src.execute("select id,name,folder from category")}
    rows = list(src.execute(
        "select id,level,name,publish,valid_from,valid_to,category_id from law"))
    ok = skipped = 0
    for lid, level, name, pub, vin, vto, cid in rows:
        cname, folder = cats.get(cid, ("", ""))
        p = find_md(root, folder, name, pub)
        if not p:
            skipped += 1
            continue
        txt = open(p, encoding="utf-8-sig").read()
        title = name
        m = re.match(r"#\s+(.+)", txt)
        if m:
            title = m.group(1).strip()
        status = "现行有效" if (not vto or vto == "2099-12-31") else "已废止"
        raw_id = id_prefix + str(lid)
        _id = int(hashlib.md5(raw_id.encode("utf-8")).hexdigest()[:12], 16)
        out.execute(
            "INSERT OR REPLACE INTO laws(_id,title,level,category,office,publish,effective,status,content) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (_id, title, level_override or level, category_override or cname, "",
             pub or "", vin or "", status, txt))
        ok += 1
    src.close()
    return ok, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--laws", required=True, help="LawRefBook/Laws 仓库根目录")
    ap.add_argument("--out", required=True, help="输出 laws.db 路径")
    ap.add_argument("--no-dlc", action="store_true", help="不合并 DLC 地方性法规")
    ap.add_argument("--data-version", default=datetime.date.today().isoformat())
    args = ap.parse_args()

    root = os.path.abspath(args.laws)
    if not os.path.exists(os.path.join(root, "db.sqlite3")):
        sys.exit("未找到 db.sqlite3，请确认 --laws 指向 LawRefBook/Laws 仓库")
    if os.path.exists(args.out):
        os.remove(args.out)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)

    out = sqlite3.connect(args.out)
    out.execute("PRAGMA page_size=4096")
    out.execute("""CREATE TABLE laws(
        _id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        level TEXT NOT NULL,
        category TEXT,
        office TEXT,
        publish TEXT,
        effective TEXT,
        status TEXT,
        content TEXT NOT NULL)""")
    out.execute("CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)")
    out.execute("CREATE INDEX idx_title ON laws(title)")
    out.execute("CREATE INDEX idx_level ON laws(level)")
    out.execute("CREATE INDEX idx_publish ON laws(publish)")

    ok, skipped = insert_rows(out, os.path.join(root, "db.sqlite3"), root)
    print(f"主体：{ok} 部，跳过 {skipped}")

    if not args.no_dlc:
        dlc_root = os.path.join(root, "DLC")
        if os.path.isdir(dlc_root):
            total = 0
            for name in sorted(os.listdir(dlc_root)):
                db = os.path.join(dlc_root, name, "db.sqlite3")
                if not os.path.isfile(db):
                    continue
                prov = name.replace("地方法规", "")
                n, sk = insert_rows(out, db, os.path.join(dlc_root, name),
                                    level_override="地方性法规",
                                    category_override=prov,
                                    id_prefix="dlc/" + prov + "/")
                total += n
                print(f"  {prov}：{n} 部（跳过 {sk}）")
            print(f"地方性法规合计：{total} 部")

    n = out.execute("select count(*) from laws").fetchone()[0]
    chars = out.execute("select sum(length(content)) from laws").fetchone()[0] or 0
    out.execute("insert or replace into meta values('count',?)", (str(n),))
    out.execute("insert or replace into meta values('chars',?)", (str(chars),))
    out.execute("insert or replace into meta values('data_version',?)", (args.data_version,))
    out.execute("insert or replace into meta values('built',?)", (args.data_version,))
    out.execute("insert or replace into meta values('data_source',?)",
                ("国家法律法规数据库/国家规章库（经 LawRefBook/Laws 同步）",))
    out.commit()
    out.close()
    size = os.path.getsize(args.out) / 1e6
    print(f"完成：{n} 部，{chars} 字，{size:.1f} MB -> {args.out}")


if __name__ == "__main__":
    main()
