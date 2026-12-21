#!/usr/bin/env python3
"""纠正已确认的机关（office）错配。

口径：
- 法律：全国人大及其常委会的决定/决议/法律，机关误填国务院/两高/部委的，按标题与正文头部归位；
- 行政法规：国务院令发布的《货币政策委员会条例》机关应为国务院；
- 部门规章：机关误填“国务院”的，按正文头部“XX令第N号”取首机关归位；简称归并；
- 不改动级别、文号、日期、效力；存疑旧件保留待核。
"""
import sqlite3, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
FULL = os.path.join(BASE, "dist", "laws-full.db")
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets", "laws.db")

NPC = "全国人民代表大会"
NPCSC = "全国人民代表大会常务委员会"
SASAC = "国务院国有资产监督管理委员会"
CSRC = "中国证券监督管理委员会"
NDRC = "国家发展和改革委员会"

# 法律：明确为全国人民代表大会（大会）通过的行
CONGRESS_IDS = {
    58434354917612,  # 中国人民银行法（八届全国人大三次会议通过）
    66304663087229,  # 全国人大关于授权深圳制定特区法规规章的决定
    86671219088590,  # 全国人大关于授权国务院制定暂行规定条例的决定
    110748898432867, # 十三届全国人大一次会议关于国务院机构改革方案的决定
    149795122648910, # 国务院组织法（五届全国人大五次会议通过）
    160341753523719, # 十四届全国人大一次会议关于国务院机构改革方案的决定
    260524668081985, # 国务院组织法（2024 修订，十四届全国人大二次会议）
}

# 行政法规：国务院令发布，机关误填中国人民银行
STATE_COUNCIL_IDS = {239125781224149, 257157078592008}

# 部门机关简称归并
OFFICE_ALIAS = {"人力资源社会保障部": "人力资源和社会保障部"}

KEEP_OFFICES = {"中国人民政治协商会议", "中央人民政府委员会"}

_ORDER = re.compile(r"([一-龥、（）]+?)令第\s*\d+\s*号")
_ORG_ALIAS = {
    "国务院国资委": SASAC, "国资委": SASAC, "国务院国有资产监督管理委员会": SASAC,
    "证监会": CSRC, "中国证券监督管理委员会": CSRC,
    "国家发展改革委": NDRC, "发改委": NDRC, "国家发展和改革委员会": NDRC,
    "旅游局": "国家旅游局", "国家旅游局": "国家旅游局",
    "保密局": "国家保密局", "国家保密局": "国家保密局",
    "化学工业部": "化学工业部", "化工部": "化学工业部",
    "新闻办": "国务院新闻办公室", "国务院新闻办公室": "国务院新闻办公室",
    "建设部": "建设部", "人事部": "人事部", "林业部": "林业部", "教育部": "教育部",
}


def derive_sec_org(title, doc_number, content):
    """从正文头部“XX令第N号”提取首机关；无令时按文号代字/标题关键词兜底。"""
    m = _ORDER.search(content or "")
    if m:
        org = m.group(1).split("、")[0].lstrip("（(").strip()
        return _ORG_ALIAS.get(org, org)
    dn = (doc_number or "")
    if dn.startswith("人发") or dn.startswith("人调发"):
        return "人事部"
    t = title or ""
    if "陆生野生动物" in t:
        return "林业部"
    if "香港特别行政区" in t or "澳门地区" in t:
        return "教育部"
    if "赴台湾地区旅游" in t:
        return "国家旅游局"
    if "金融信息服务" in t:
        return "国务院新闻办公室"
    if "保守国家秘密法实施" in t:
        return "国家保密局"
    if "监控化学品" in t:
        return "化学工业部"
    if "证券交易所管理办法" in t:
        return CSRC
    return None


def fix_law_office(c):
    rows = c.execute("SELECT _id,title,office,content FROM laws WHERE level='法律'").fetchall()
    n = 0
    for _id, title, office, content in rows:
        if not office or "人民代表大会" in office or office in KEEP_OFFICES:
            continue
        new = NPC if _id in CONGRESS_IDS else (NPCSC if ("常务委员会" in (title or "") or "常务委员会" in (content or "")) else NPC)
        c.execute("UPDATE laws SET office=? WHERE _id=?", (new, _id))
        n += 1
    return n


def fix_db(dbpath, label):
    c = sqlite3.connect(dbpath)
    n_law = fix_law_office(c)
    # 行政法规机关
    for _id in STATE_COUNCIL_IDS:
        r = c.execute("SELECT office FROM laws WHERE _id=?", (_id,)).fetchone()
        if r and r[0] != "国务院":
            c.execute("UPDATE laws SET office='国务院' WHERE _id=?", (_id,))
            print(f"  [{label}] 行政法规 {_id} {r[0]} -> 国务院")
    # 部门规章：误填“国务院”机关归位
    n_sec = 0
    sec_rows = c.execute("SELECT _id,title,doc_number,content FROM laws WHERE level='部门规章' AND office='国务院'").fetchall()
    for _id, title, dn, ct in sec_rows:
        org = derive_sec_org(title, dn, ct)
        if org:
            c.execute("UPDATE laws SET office=? WHERE _id=?", (org, _id))
            n_sec += 1
    print(f"  [{label}] 部门规章机关归位 {n_sec} 条（未能核定 {len(sec_rows) - n_sec} 条保留待核）")
    # 机关简称归并
    for src, dst in OFFICE_ALIAS.items():
        cur = c.execute("UPDATE laws SET office=? WHERE office=? AND level='部门规章'", (dst, src))
        if cur.rowcount:
            print(f"  [{label}] 部门规章机关归并 {src} -> {dst}：{cur.rowcount} 条")
    c.commit(); c.close()
    print(f"  [{label}] 法律机关更正 {n_law} 条")


if __name__ == "__main__":
    print("== 全量库 =="); fix_db(FULL, "全库")
    print("== 内置库 =="); fix_db(ASSETS, "内置")
