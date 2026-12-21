#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线回填空缺的发文机关与文号（仅补空缺，不覆盖已解析值；保守、可回滚）。

文号(doc_number) 来源：正文头部的
  - 〔YYYY〕号 / [YYYY]号：如 法释〔2025〕15号、国发〔1985〕34号、财会〔2016〕22号
  - 令号：如 国务院令第646号、公安部令第115号、国务院、中央军委令第438号

发文机关(office) 来源：
  - 行政法规空缺 -> 国务院（军委联合令在头部有明确表述时取头部机关）
  - 部门规章空缺 -> category（制定部门）
  - 司法解释 -> 按标题区分最高法 / 最高检 / 两高；残差按最高人民法院
  - 法律 -> 按标题区分全国人大常委会 / 全国人大；无法判断的保留空缺
  - 地方性法规 -> 取头部“XX人民政府令 / XX人大常委会 / XX人大”中的机关；
    头部无明确机关的保留空缺，不臆造市州。

不处理：效力状态、公布/施行日期；不改动已有值。

用法：
  python3 tools/backfill_number_office.py --db app/src/main/assets/laws.db [--dry-run] [--samples out.txt]
"""
import argparse
import re
import sqlite3

# 〔YYYY〕字头号：如 法释〔2025〕15号、财会〔2016〕22号、〔1999〕外经贸管发第702号
NUM_A = re.compile(r"[一-龥]{0,14}〔\d{4}〕[一-龥（）()]{0,10}第?\d+\s*号")
# 令号：机关前缀需以政府/部/委/局/署/院/会等结尾，避免“嘉政令”这类简称误抓
ORG_SUFFIX = r"(?:人民政府|人民代表大会常务委员会|人民代表大会|部|委员会|总局|总署|局|院|会|军事委员会)"
# 令号两种写法：公安部令第115号 / 北京市人民政府第263号令
LING_NO = r"(?:令(?:\d{4}年)?第?\d+\s*号|第\d+\s*号令)"
NUM_B = re.compile(rf"[一-龥·]{{2,24}}?{ORG_SUFFIX}{LING_NO}")
# 令〔YYYY〕号：如 中国人民银行令〔2021〕第3号
NUM_C = re.compile(rf"[一-龥]{{2,14}}令〔\d{{4}}〕第?\d+\s*号")
# 令YYYY年第号：如 商务部令》2008年第16号、央行令2022年第7号
NUM_E = re.compile(rf"[一-龥]{{2,14}}令》?\d{{4}}年第?\d+\s*号")
# 令号前的机关前缀（去掉令号本身）
ORG_B = re.compile(rf"([一-龥·、]{{2,24}}?{ORG_SUFFIX}){LING_NO}")
ORG_PC = re.compile(r"[一-龥·]{2,20}?人民代表大会常务委员会")
ORG_PE = re.compile(r"[一-龥·]{2,20}?人民代表大会")
ORDINAL = re.compile(r"第[一二三四五六七八九十百零\d]+届|第[一二三四五六七八九十百零\d]+次会议")
GENERIC_GOV = {"省政府", "自治区政府", "省人民政府", "自治区人民政府", "市政府"}
REGION_RE = re.compile(r"^([一-龥]{2,12}?(?:维吾尔自治区|壮族自治区|回族自治区|自治区|省|市))")


def region_of(title: str, category: str) -> str:
    m = REGION_RE.match(title or "")
    if m:
        return m.group(1)
    return (category or "").strip()


def head_of(content: str) -> str:
    h = content.split("<!-- INFO END -->")[0] if "<!-- INFO END -->" in content else content[:300]
    # 剔除标题行（# 开头），避免标题里的机关字样被当成发布机关
    return "\n".join(x for x in h.splitlines() if not x.strip().startswith("#"))


def clean_org(s: str) -> str:
    if not s:
        return ""
    s = ORDINAL.sub("", s)
    s = re.sub(r"^(经|根据|依据|由|根据|按照)\s*", "", s)
    s = re.sub(r"\s+", "", s)
    return s.strip("、，。 ")


def pick_number(head: str) -> str:
    for rx in (NUM_A, NUM_E, NUM_C, NUM_B):
        m = rx.search(head)
        if m:
            num = re.sub(r"\s+", "", m.group(0))
            num = re.sub(r"^(公布的|简称|原|根据|依据|由|按照)", "", num)
            num = re.sub(r"第[一二三四五六七八九十百零\d]+届", "", num)
            # 源码头部叠字笔误归一：部部令->部令、局局令->局令、政府政府令->政府令
            num = re.sub(r"(政府|部|局|委|署|院|会)\1令", r"\1令", num)
            return num
    return ""


def complete_region(org: str, title: str, category: str) -> str:
    """机关名缺省/市后缀时，用标题地区补全，如 云南人民代表大会常务委员会 -> 云南省人大常委会。"""
    if not org:
        return org
    if re.search(r"(省|市|自治区|州|县|区)", org):
        return org
    region = region_of(title, category)
    if region and org.startswith(region[:-1]):
        return region + org[len(region) - 1:]
    return org


def normalize_number(num: str, lvl: str, title: str, category: str) -> str:
    """地方法规泛称政府令补地区前缀，如 自治区人民政府令第217号 -> 新疆维吾尔自治区人民政府令第217号。"""
    if lvl != "地方性法规":
        return num
    for g in sorted(GENERIC_GOV, key=len, reverse=True):
        if num.startswith(g):
            region = region_of(title, category)
            rest = num[len(g):]
            if rest.startswith("人民政府"):
                rest = rest[len("人民政府"):]
            return f"{region}人民政府{rest}"
    return num


def office_for(lvl: str, title: str, category: str, head: str) -> str:
    """返回应补的机关；空串表示保留空缺。"""
    if lvl == "行政法规":
        mo = ORG_B.search(head)
        if mo and ("军事委员会" in mo.group(1) or "国务院" in mo.group(1)):
            return clean_org(mo.group(1))
        return "国务院"
    if lvl == "部门规章":
        return category.strip() if category and category.strip() else ""
    if lvl == "司法解释":
        if "最高人民法院" in title and "最高人民检察院" in title:
            return "最高人民法院、最高人民检察院"
        if "最高人民检察院" in title:
            return "最高人民检察院"
        if "最高人民法院" in title:
            return "最高人民法院"
        return "最高人民法院"
    if lvl == "法律":
        if "全国人民代表大会常务委员会" in title:
            return "全国人民代表大会常务委员会"
        if "全国人民代表大会" in title:
            return "全国人民代表大会"
        return ""
def derive_local(title: str, category: str, head: str) -> str:
    """从头部推导地方法规机关：政府令 -> 人民政府；否则人大常委会 / 人大。"""
    mo = ORG_B.search(head)
    if mo and "人民政府" in mo.group(1):
        org = clean_org(mo.group(1))
        if org in GENERIC_GOV:
            org = f"{region_of(title, category)}人民政府"
        return org
    mo = ORG_PC.search(head)
    if mo:
        return complete_region(clean_org(mo.group(0)), title, category)
    mo = ORG_PE.search(head)
    if mo:
        return complete_region(clean_org(mo.group(0)), title, category)
    return ""


def office_for(lvl: str, title: str, category: str, head: str) -> str:
    """返回应补的机关；空串表示保留空缺。"""
    if lvl == "行政法规":
        mo = ORG_B.search(head)
        if mo and ("军事委员会" in mo.group(1) or "国务院" in mo.group(1)):
            return clean_org(mo.group(1))
        return "国务院"
    if lvl == "部门规章":
        return category.strip() if category and category.strip() else ""
    if lvl == "司法解释":
        if "最高人民法院" in title and "最高人民检察院" in title:
            return "最高人民法院、最高人民检察院"
        if "最高人民检察院" in title:
            return "最高人民检察院"
        if "最高人民法院" in title:
            return "最高人民法院"
        return "最高人民法院"
    if lvl == "法律":
        if "全国人民代表大会常务委员会" in title:
            return "全国人民代表大会常务委员会"
        if "全国人民代表大会" in title:
            return "全国人民代表大会"
        return ""
    if lvl == "地方性法规":
        return derive_local(title, category, head)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--samples", help="把回填样例写到指定文件")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    rows = db.execute(
        "SELECT _id,title,level,category,office,doc_number,content FROM laws"
    ).fetchall()

    stat = {"num": {}, "off": {}}
    samples = []
    updates = []
    for _id, title, lvl, category, office, num, content in rows:
        head = head_of(content)
        new_num = num
        new_off = office
        if not num:
            pn = pick_number(head)
            if pn:
                pn = normalize_number(pn, lvl, title, category or "")
                new_num = pn
                stat["num"][lvl] = stat["num"].get(lvl, 0) + 1
                if len(samples) < 60:
                    samples.append(f"[文号] {lvl} | {pn} | {title[:34]}")
        if not office:
            po = office_for(lvl, title, category or "", head)
            if po:
                new_off = po
                stat["off"][lvl] = stat["off"].get(lvl, 0) + 1
                if len(samples) < 60:
                    samples.append(f"[机关] {lvl} | {po} | {title[:34]}")
        elif lvl == "地方性法规":
            # 纠正早期回填把地方政府规章误标为人大常委会的错配（以头部令号/通过机关为准）
            derived = derive_local(title, category or "", head)
            if derived:
                cur_gov, cur_pc = "人民政府" in office, "人民代表大会" in office
                der_gov, der_pc = "人民政府" in derived, "人民代表大会" in derived
                if (cur_gov and der_pc) or (cur_pc and der_gov):
                    new_off = derived
                    stat["off"][lvl] = stat["off"].get(lvl, 0) + 1
                    if len(samples) < 60:
                        samples.append(f"[机关纠正] {lvl} | {office} -> {derived} | {title[:30]}")
        if (new_num, new_off) != (num, office):
            updates.append((new_off, new_num, _id))

    print(f"本地 {len(rows)} 条")
    print("补文号：", stat["num"], "合计", sum(stat["num"].values()))
    print("补机关：", stat["off"], "合计", sum(stat["off"].values()))

    if args.samples:
        with open(args.samples, "w", encoding="utf-8") as f:
            f.write("\n".join(samples))
        print(f"样例已写入 {args.samples}")

    if args.dry_run:
        print("dry-run，未写库")
        return

    for office, num, _id in updates:
        db.execute("UPDATE laws SET office=?, doc_number=? WHERE _id=?", (office, num, _id))
    db.execute(
        "INSERT OR REPLACE INTO meta(k,v) VALUES('number_office_note',?)",
        ("文号/机关由正文头部〔YYYY〕号、令号及通过/公布机关离线解析回填，仅补空缺，未覆盖已有值，未改动效力状态。",),
    )
    db.commit()
    db.close()
    print(f"已写入 {len(updates)} 条更新")


if __name__ == "__main__":
    main()
