#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双线更新 · 补丁层 schema 迁移工具（幂等）。

设计：在既有 laws 表上增补“来源 / 对账状态”元数据列，不改动既有正文与检索逻辑。
  - 主线镜像行：source='mirror'，patch_status='merged'（已是主线）
  - 官方补录行：source='official'，patch_status='pending'（待镜像对账）

补丁状态流转：
  pending  ──对账一致──▶ matched ──并入主线──▶ merged
     │
     └──元数据/正文冲突──▶ conflict（人工裁决，不自动合并）

用法：
  python3 tools/migrate_patch_schema.py --db <laws.db>            # 补列并回填默认值
  python3 tools/migrate_patch_schema.py --db <laws.db> --check    # 只校验不改
  python3 tools/migrate_patch_schema.py --db <laws.db> --dry-run  # 只打印待补列

说明：本脚本只增补列，不删除、不重写既有数据；可重复执行。
"""
import argparse
import hashlib
import re
import sqlite3

# (列名, 列定义)。既有镜像行由默认值回填为 mirror / merged。
SCHEMA_COLS = [
    ("source", "TEXT NOT NULL DEFAULT 'mirror'"),
    ("patch_status", "TEXT NOT NULL DEFAULT 'merged'"),
    ("source_url", "TEXT NOT NULL DEFAULT ''"),
    ("fetched_at", "TEXT NOT NULL DEFAULT ''"),
    ("verify_at", "TEXT NOT NULL DEFAULT ''"),
    ("mirror_id", "INTEGER"),
    ("content_hash", "TEXT NOT NULL DEFAULT ''"),
    ("has_content", "INTEGER NOT NULL DEFAULT 1"),
]

VALID_STATUS = {"pending", "matched", "conflict", "merged", "title_only"}
VALID_SOURCE = {"mirror", "official"}


def content_hash(text: str) -> str:
    """正文归一化（去全部空白）后取 SHA-256，用于对账时比对正文一致性。"""
    norm = re.sub(r"\s+", "", text or "")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def existing_cols(db: sqlite3.Connection) -> set:
    return {r[1] for r in db.execute("PRAGMA table_info(laws)")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--check", action="store_true", help="只校验，不修改")
    ap.add_argument("--dry-run", action="store_true", help="只打印待补列")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    cols = existing_cols(db)
    missing = [c for c, _ in SCHEMA_COLS if c not in cols]

    print(f"现有列：{sorted(cols)}")
    if missing:
        print(f"待补列：{missing}")
    else:
        print("补丁层列已齐全，无需迁移。")

    if args.dry_run or args.check:
        if not args.check:
            return
        # --check：校验既有行默认值是否合规
        if "patch_status" in cols:
            bad = db.execute(
                "SELECT COUNT(*) FROM laws WHERE patch_status NOT IN (%s)"
                % ",".join("?" for _ in VALID_STATUS),
                tuple(VALID_STATUS),
            ).fetchone()[0]
            print(f"非法 patch_status 行数：{bad}")
        if "source" in cols:
            bad = db.execute(
                "SELECT COUNT(*) FROM laws WHERE source NOT IN (%s)"
                % ",".join("?" for _ in VALID_SOURCE),
                tuple(VALID_SOURCE),
            ).fetchone()[0]
            print(f"非法 source 行数：{bad}")
        return

    for name, defn in SCHEMA_COLS:
        if name not in cols:
            db.execute(f"ALTER TABLE laws ADD COLUMN {name} {defn}")
            print(f"  已补列 {name} {defn}")

    db.commit()

    total = db.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    print(f"\n迁移完成：laws 共 {total} 行")
    print("按来源 / 状态分布：")
    for src, st, cnt in db.execute(
        "SELECT source, patch_status, COUNT(*) FROM laws GROUP BY source, patch_status ORDER BY source, patch_status"
    ):
        print(f"  {src:<9} {st:<10} {cnt}")
    db.close()


if __name__ == "__main__":
    main()
