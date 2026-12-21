#!/usr/bin/env python3
"""修正旧解析器把《废止部分司法解释及相关规范性文件的决定》(法释〔2020〕16号)
误取为被废止旧件自身文号的问题。

口径：
- 仅恢复最高法官网页面逐条核定的 5 条现代解释为真实文号；
- 其余被误填 2020〕16 的旧批复/复函/解释，自身文号镜像未收录，清空为待核；
- 合法废止决定行(_id=27370631303573)号保留不动；
- 不改动机关、日期、效力状态。
"""
import sqlite3, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
FULL = os.path.join(BASE, "dist", "laws-full.db")
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets", "laws.db")

DECISION_ID = 27370631303573
INJECTED = "法释〔2020〕16号"

# _id -> 官网核定文号
RESTORE = {
    20995806595069: "法释〔2016〕5号",   # 物权法解释（一）
    42996891532495: "法释〔2018〕2号",   # 夫妻债务解释
    81292609911673: "法释〔2018〕12号", # 民法总则诉讼时效解释
    215109053957883: "法释〔2018〕20号", # 建工解释二(2018)
    268461581125700: "法释〔2017〕6号", # 婚姻法解释二补充规定
}

# 内置库按标题回填（前述 5 条中内置库已有正确号的不动；仅补空）
ASSETS_TITLE = [
    ("%适用《中华人民共和国物权法》若干问题的解释（一）%", "法释〔2016〕5号"),
    ("%适用《中华人民共和国民法总则》诉讼时效制度若干问题的解释%", "法释〔2018〕12号"),
    ("%适用《中华人民共和国婚姻法》若干问题的解释（二）的补充规定%", "法释〔2017〕6号"),
]


def fix_full():
    c = sqlite3.connect(FULL)
    before = c.execute("SELECT COUNT(*) FROM laws WHERE doc_number=?", (INJECTED,)).fetchone()[0]
    for _id, num in RESTORE.items():
        cur = c.execute("UPDATE laws SET doc_number=? WHERE _id=?", (num, _id))
        print(f"  恢复 {_id} -> {num} (rows={cur.rowcount})")
    # 清空其余误填（排除决定行）
    c.execute(
        "UPDATE laws SET doc_number='' WHERE doc_number=? AND _id<>?",
        (INJECTED, DECISION_ID),
    )
    after = c.execute("SELECT COUNT(*) FROM laws WHERE doc_number=?", (INJECTED,)).fetchone()[0]
    cnt = c.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    chars = c.execute("SELECT COALESCE(SUM(LENGTH(content)),0) FROM laws").fetchone()[0]
    c.execute("UPDATE meta SET v=? WHERE k='count'", (str(cnt),))
    c.execute("UPDATE meta SET v=? WHERE k='chars'", (str(chars),))
    c.commit(); c.close()
    print(f"  全库 2020〕16 挂号: {before} -> {after}（决定行保留 1）；count={cnt} chars={chars}")


def fix_assets():
    c = sqlite3.connect(ASSETS)
    for like, num in ASSETS_TITLE:
        row = c.execute("SELECT _id,title,doc_number FROM laws WHERE title LIKE ?", (like,)).fetchall()
        for _id, title, dn in row:
            if dn:
                print(f"  内置库已有号，跳过 {_id} {dn}")
                continue
            c.execute("UPDATE laws SET doc_number=? WHERE _id=?", (num, _id))
            print(f"  内置库回填 {_id} -> {num}")
    cnt = c.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    chars = c.execute("SELECT COALESCE(SUM(LENGTH(content)),0) FROM laws").fetchone()[0]
    c.execute("UPDATE meta SET v=? WHERE k='count'", (str(cnt),))
    c.execute("UPDATE meta SET v=? WHERE k='chars'", (str(chars),))
    c.commit(); c.close()
    print(f"  内置库 count={cnt} chars={chars}")


if __name__ == "__main__":
    print("== 全量库 =="); fix_full()
    print("== 内置库 =="); fix_assets()
