#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
官方来源补录工具：把最高法公众号/官网发布稿中的司法解释全文解析入库。

适用场景：开源镜像尚未收录、但官方公众号已转载全文的新规（如解释三）。
仅补录空缺标题；已存在的标题按正文更新元数据，不改动效力状态以外的既有字段。

用法：
  python3 tools/import_official.py --db ../dist/laws-full.db --url <微信/官网文章链接>
  python3 tools/import_official.py --db app/src/main/assets/laws.db --url <链接> [--office 最高人民法院]

说明：
  - 正文从“为正确适用/为依法惩治…”之类解释引言起，到最后一条为止；
  - 会议通过日期、公布文号、施行日期从正文正则提取；缺省留空，不臆造。
"""
import argparse
import json
import re
import sqlite3
import urllib.request
import html as ihtml

HEAD_RE = re.compile(r"法释〔\d{4}〕\d+\s*号")
MEET_RE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日[^。]*?审判委员会第([0-9]+)次会议通过")
EFF_RE = re.compile(r"自(\d{4})年(\d{1,2})月(\d{1,2})日起施行")
PUB_RE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日[^。]*?公布")
REL_RE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日，最高人民法院(?:、最高人民检察院)?[^，。]*发布")
LAW_KW = ("解释", "规定", "批复", "决定", "安排", "办法", "规则")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", errors="ignore")


def paragraphs(doc: str) -> list:
    m = re.search(r'<div[^>]*id="js_content"[^>]*>(.*?)</div>\s*<script', doc, re.S)
    if not m:
        m = re.search(r'<div[^>]*class="detail"[^>]*>(.*?)</div>\s*<script', doc, re.S)
    body = m.group(1) if m else doc
    body = re.sub(r"<br\s*/?>", "\n", body)
    body = re.sub(r"</p>", "\n", body)
    body = ihtml.unescape(re.sub(r"<[^>]+>", "", body))
    return [p.strip() for p in body.split("\n") if p.strip()]


def yn(y, mo, d):
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def extract_title(doc: str, paras: list) -> str:
    candidates = re.findall(r"《([^《》]+)》", doc)
    candidates = [c for c in candidates if any(k in c for k in LAW_KW)]
    if candidates:
        title = max(candidates, key=len)  # 最长的通常是完整全称（含两高）
    else:
        m = re.search(r"<meta[^>]*property=\"og:title\"[^>]*content=\"([^\"]+)\"", doc)
        raw = m.group(1) if m else ""
        inner = re.search(r"《([^《》]+)》", raw)
        title = inner.group(1) if inner else raw
        if not title:
            for p in paras:
                if p.startswith("第一条"):
                    break
                if len(p) > 8 and "发布" not in p:
                    title = p.replace(" ", "")
                    break
    return title.replace("〈", "《").replace("〉", "》")


def build_content(title, meeting, session, pub, number, eff, body_paras):
    head = [f"# {title}"]
    if meeting:
        head.append(f"{meeting} 最高人民法院审判委员会第{session}次会议通过")
    if pub and number:
        head.append(f"{pub} {number}公布")
    if eff:
        head.append(f"{eff} 施行")
    head.append("<!-- INFO END -->")
    return "\n\n".join(head + ["\n\n".join(body_paras)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--url", required=False)
    ap.add_argument("--html", help="本地已保存的文章 HTML，避免重复联网")
    ap.add_argument("--office", default="最高人民法院")
    ap.add_argument("--title", help="覆盖解析出的标题")
    ap.add_argument("--publish", help="覆盖公布日期 YYYY-MM-DD")
    ap.add_argument("--effective", help="覆盖施行日期 YYYY-MM-DD")
    ap.add_argument("--meeting", help="覆盖通过日期 YYYY-MM-DD")
    ap.add_argument("--session", help="覆盖审委会届次编号")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.html:
        doc = open(args.html, encoding="utf-8", errors="ignore").read()
    else:
        doc = fetch(args.url)
    paras = paragraphs(doc)
    title = args.title or extract_title(doc, paras)
    number = (HEAD_RE.search(doc) or [None])[0] if HEAD_RE.search(doc) else ""
    mm = MEET_RE.search(doc)
    meeting = args.meeting or (yn(*mm.groups()[:3]) if mm else "")
    session = args.session or (mm.group(4) if mm else "")
    me = EFF_RE.search(doc)
    eff = args.effective or (yn(*me.groups()) if me else "")
    mp = PUB_RE.search(doc)
    mr = REL_RE.search(doc)
    if args.publish:
        pub = args.publish
    elif mr:
        pub = yn(*mr.groups())
    elif mp:
        pub = yn(*mp.groups())
    else:
        pub = meeting

    # 正文：从解释引言段到最后一条，并保留末条后的废止/过渡条款
    start = next((i for i, p in enumerate(paras) if re.match(r"^(为正确适用|为依法|为保护|根据)", p)), None)
    if start is None:
        start = next((i for i, p in enumerate(paras) if p.startswith("第一条")), 0)
    end = max(i for i, p in enumerate(paras) if re.match(r"^第[一二三四五六七八九十百]+条", p))
    tail = re.compile(r"^(责任编辑|相关报道|来源：|打印本页|字号|版权所有|ICP|地址：|邮编|总机|举报电话|中国共产党新闻网|中国政府网|中国人大网|中国政协网|中国法院网|最高人民检察院|人民法院|诉讼资产网|全国人民)")
    j = end + 1
    while j < len(paras) and not tail.match(paras[j]):
        end = j
        j += 1
    body = paras[start:end + 1]

    content = build_content(title, meeting, session, pub, number, eff, body)
    print("标题：", title)
    print("文号：", number, "| 通过：", meeting, "| 公布：", pub, "| 施行：", eff)
    print("正文段落：", len(body), "| 正文字数：", len(content))

    if args.dry_run:
        print("\n--- 预览 ---\n" + content[:600])
        return

    db = sqlite3.connect(args.db)
    exist = db.execute("SELECT _id FROM laws WHERE title=?", (title,)).fetchone()
    if exist:
        db.execute("UPDATE laws SET level=?, category=?, office=?, doc_number=?, publish=?, effective=?, content=? WHERE _id=?",
                   ("司法解释", "司法解释", args.office, number, pub, eff, content, exist[0]))
        print("已更新既有条目 _id=", exist[0])
    else:
        nid = (db.execute("SELECT COALESCE(MAX(_id),0)+1 FROM laws").fetchone()[0])
        db.execute("INSERT INTO laws(_id,title,level,category,office,doc_number,publish,effective,abolish_date,status,note,content) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (nid, title, "司法解释", "司法解释", args.office, number, pub, eff, "", "现行有效", "", content))
        print("已插入新条目 _id=", nid)

    # 重算 count / chars
    n = db.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    chars = db.execute("SELECT SUM(length(content)) FROM laws").fetchone()[0] or 0
    db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('count',?)", (str(n),))
    db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('chars',?)", (str(chars),))
    db.commit()
    db.close()
    print("完成：", n, "部，", chars, "字")


if __name__ == "__main__":
    main()
