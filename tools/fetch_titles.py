#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双线更新 · 官网栏目标题采集器。

从权威官网栏目列表抓取新规标题、公布日期、详情链接；可选进详情页补文号、
施行日期。输出 import_titles.py 可直接消费的标准 JSON 清单。

目前打通的源：
  spc  最高人民法院 · 司法解释栏目（court.gov.cn）

预留扩展：gov（国务院令/政策文件）、npc（人大网法律）。

用法：
  python3 tools/fetch_titles.py --source spc --out tools/titles_spc.json
  python3 tools/fetch_titles.py --source spc --pages 3 --no-detail   # 只抓列表标题+日期
  python3 tools/fetch_titles.py --source spc --cache tools/titles_cache.json

说明：只解析官网公开 HTML，不登录、不提交表单；详情结果按 sid 缓存，重复运行不重复抓取。
"""
import argparse
import datetime
import json
import re
import time
import unicodedata
import urllib.request

BASE_SPC = "https://www.court.gov.cn"
HEAD_RE = re.compile(r"法释〔\d{4}〕\d+\s*号")
EFF_RE = re.compile(r"自(\d{4})年(\d{1,2})月(\d{1,2})日起施行")
TITLE_RE = re.compile(r"《([^《》]{6,80})》")
LIST_HREF = re.compile(r'href="/fabu/xiangqing/(\d+)\.html"')
LIST_TITLE = re.compile(r'title="([^"]*)"')
LIST_DATE = re.compile(r'<i[^>]*class="date"[^>]*>(\d{4}-\d{2}-\d{2})</i>')
LI_RE = re.compile(r"<li>(.*?)</li>", re.S)

PREFIX_RE = re.compile(r"^(?:“两高”|两高|最高人民法院|最高人民检察院)?发布")


def http_get(url: str, retry: int = 2) -> str:
    last = None
    for i in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", errors="ignore")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.0 + i)
    raise last


def clean_title(raw: str) -> str:
    """取《》内规范全称；无书名号则去掉‘发布’前缀与空白。"""
    raw = (raw or "").strip()
    m = TITLE_RE.findall(raw)
    if m:
        return max(m, key=len).strip()
    return PREFIX_RE.sub("", raw).strip()


def yn(y, mo, d):
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def fetch_spc_list(pages: int, delay: float) -> list:
    """抓最高法列表页：返回 [{sid, title, publish, url}]。"""
    out, seen = [], set()
    for p in range(1, pages + 1):
        url = BASE_SPC + "/fabu/gengduo/16.html" if p == 1 else f"{BASE_SPC}/fabu/gengduo/16_{p}.html"
        try:
            html = http_get(url)
        except Exception as e:  # noqa: BLE001
            print(f"第 {p} 页抓取失败：{e}")
            continue
        for li in LI_RE.findall(html):
            hm = LIST_HREF.search(li)
            if not hm:
                continue
            sid = hm.group(1)
            if sid in seen:
                continue
            seen.add(sid)
            tm = LIST_TITLE.search(li)
            dm = LIST_DATE.search(li)
            title = clean_title(tm.group(1) if tm else "")
            out.append({
                "sid": sid,
                "title": title,
                "publish": dm.group(1) if dm else "",
                "url": f"{BASE_SPC}/fabu/xiangqing/{sid}.html",
            })
        time.sleep(delay)
    return out


def enrich_spc(item: dict, cache: dict, delay: float) -> dict:
    """进详情页补文号、施行日期、规范标题。"""
    sid = item["sid"]
    if sid in cache:
        rec = cache[sid]
    else:
        try:
            html = http_get(item["url"])
        except Exception as e:  # noqa: BLE001
            print(f"详情 {sid} 失败：{e}")
            rec = {"num": "", "effective": "", "title": ""}
        else:
            num = HEAD_RE.search(html)
            em = EFF_RE.search(html)
            tm = TITLE_RE.findall(html)
            rec = {
                "num": re.sub(r"\s+", "", num.group(0)) if num else "",
                "effective": yn(*em.groups()) if em else "",
                "title": max(tm, key=len) if tm else "",
            }
            cache[sid] = rec
            time.sleep(delay)
    if rec["title"]:
        item["title"] = rec["title"]
    item["doc_number"] = rec["num"]
    item["effective"] = rec["effective"]
    return item


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="spc", choices=["spc"], help="栏目源")
    ap.add_argument("--out", required=True, help="输出清单 JSON 路径")
    ap.add_argument("--pages", type=int, default=5, help="抓取列表页数")
    ap.add_argument("--delay", type=float, default=0.25)
    ap.add_argument("--cache", default="tools/titles_cache.json")
    ap.add_argument("--no-detail", action="store_true", help="不进详情页，仅列表标题+日期")
    args = ap.parse_args()

    try:
        cache = json.load(open(args.cache, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}

    if args.source == "spc":
        items = fetch_spc_list(args.pages, args.delay)
        for it in items:
            if not args.no_detail:
                enrich_spc(it, cache, args.delay)
            it["office"] = "最高人民法院"
            it["level"] = "司法解释"
            it["category"] = "司法解释"
            it["source_name"] = "最高人民法院官网"

    result = []
    for it in items:
        if not it["title"]:
            continue
        result.append({
            "title": it["title"],
            "doc_number": it.get("doc_number", ""),
            "publish": it.get("publish", ""),
            "effective": it.get("effective", ""),
            "office": it.get("office", ""),
            "level": it.get("level", ""),
            "category": it.get("category", ""),
            "url": it["url"],
            "source_name": it.get("source_name", ""),
        })

    json.dump(cache, open(args.cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(result, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"完成：{len(result)} 条，写入 {args.out}")
    for r in result[:10]:
        print(f"  {r['publish']}  {r['doc_number'] or '—'}  {r['title']}")
    if len(result) > 10:
        print(f"  ……其余 {len(result) - 10} 条见清单")


if __name__ == "__main__":
    main()
