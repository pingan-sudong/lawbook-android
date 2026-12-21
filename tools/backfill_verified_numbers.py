#!/usr/bin/env python3
"""回填经最高法官网页面逐条核定的司法解释法释号。

口径：
- 仅回填正文头部审委会/公布/施行日期与官网页一致的原件或其重复件；
- 官网页为修订/修改决定、而库内行为旧原件的，跳过（不套修订号）；
- 已有文号的行不覆盖；不改动机关、日期、效力状态。
"""
import sqlite3, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
FULL = os.path.join(BASE, "dist", "laws-full.db")
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets", "laws.db")

# _id -> 官网核定文号
FILL = {
    163179298164110: "法释〔2022〕6号",   # 民法典总则编解释
    129446835568814: "法释〔2021〕19号",   # 铁路人身损害 修改决定
    92885031933249: "法释〔2021〕1号",     # 刑诉法解释(2021)
    236727185648164: "法释〔2020〕28号",   # 担保制度解释
    229646138385702: "法释〔2020〕22号",   # 婚姻家庭编解释一
    126583527868181: "法释〔2020〕23号",   # 继承编解释一
    130509900089397: "法释〔2020〕24号",   # 物权编解释一
    73284257020451: "法释〔2019〕20号",    # 外商投资法解释
    5022031684317: "法释〔2019〕7号",      # 公司法规定五(重复)
    216818279279517: "法释〔2019〕7号",
    59493667214972: "法释〔2019〕3号",     # 破产法规定三(重复)
    157419194998732: "法释〔2019〕3号",
    188635991630035: "法释〔2018〕19号",   # 信用卡 修改决定
    91676233005274: "法释〔2018〕13号",     # 保险法解释四(重复)
    254532049287717: "法释〔2018〕13号",
    166798652874786: "法释〔2017〕16号",    # 公司法规定四(重复)
    230942403848514: "法释〔2017〕16号",
    195666391212283: "法释〔2015〕20号",    # 罪名补充规定(六)
    238060416754337: "法释〔2015〕14号",    # 认可执行台湾仲裁裁决
    105675746824541: "法释〔2007〕16号",    # 罪名补充规定(三)
    169431763683458: "法释〔2007〕10号",    # 破产法施行时尚未审结
}

# 内置库按规范标题补空（标题关键词 -> 核定文号）
ASSETS_TITLE = [
    ("民法典》总则编若干问题的解释", "法释〔2022〕6号"),
    ("民法典》有关担保制度的解释", "法释〔2020〕28号"),
    ("民法典》婚姻家庭编的解释（一）", "法释〔2020〕22号"),
    ("民法典》继承编的解释（一）", "法释〔2020〕23号"),
    ("民法典》物权编的解释（一）", "法释〔2020〕24号"),
    ("外商投资法》若干问题的解释", "法释〔2019〕20号"),
    ("公司法》若干问题的规定（五）", "法释〔2019〕7号"),
    ("企业破产法》若干问题的规定（三）", "法释〔2019〕3号"),
    ("保险法》若干问题的解释（四）", "法释〔2018〕13号"),
    ("公司法》若干问题的规定（四）", "法释〔2017〕16号"),
    ("认可和执行台湾地区仲裁裁决的规定", "法释〔2015〕14号"),
]


def norm(s):
    return re.sub(r"[《》〈〉（）()\s]", "", str(s or ""))


def refresh_meta(c):
    cnt = c.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    chars = c.execute("SELECT COALESCE(SUM(LENGTH(content)),0) FROM laws").fetchone()[0]
    c.execute("UPDATE meta SET v=? WHERE k='count'", (str(cnt),))
    c.execute("UPDATE meta SET v=? WHERE k='chars'", (str(chars),))
    return cnt, chars


def fix_full():
    c = sqlite3.connect(FULL)
    for _id, num in FILL.items():
        row = c.execute("SELECT title,doc_number FROM laws WHERE _id=?", (_id,)).fetchone()
        if not row:
            print(f"  缺失 {_id}，跳过"); continue
        if row[1]:
            print(f"  已有号 {_id} {row[1]}，跳过"); continue
        c.execute("UPDATE laws SET doc_number=? WHERE _id=?", (num, _id))
        print(f"  回填 {_id} -> {num}")
    cnt, chars = refresh_meta(c)
    c.commit(); c.close()
    print(f"  全库 count={cnt} chars={chars}")


def fix_assets():
    c = sqlite3.connect(ASSETS)
    for kw, num in ASSETS_TITLE:
        for _id, title, dn in c.execute("SELECT _id,title,doc_number FROM laws WHERE title LIKE ?", (f"%{kw}%",)):
            if dn:
                print(f"  内置已有号 {_id} {dn}，跳过"); continue
            c.execute("UPDATE laws SET doc_number=? WHERE _id=?", (num, _id))
            print(f"  内置回填 {_id} -> {num}")
    cnt, chars = refresh_meta(c)
    c.commit(); c.close()
    print(f"  内置 count={cnt} chars={chars}")


if __name__ == "__main__":
    print("== 全量库 =="); fix_full()
    print("== 内置库 =="); fix_assets()
