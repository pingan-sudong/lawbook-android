#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抓取最高人民法院官网“司法解释”栏目正文，解析每件司法解释的法释号。

输出 JSON：{ 归一化标题: {num, title, url} }，供 backfill_spc_number.py 按标题匹配回填。
- 只解析官网公开 HTML，不登录、不提交表单；
- 列表 21 页（每页 20 条），正文缓存到 --cache，重复运行不重复抓取；
- 抓不到法释号的条目不写入。

用法：
  python3 tools/fetch_spc_numbers.py --out tools/spc_numbers.json [--pages 21] [--delay 0.25]
"""
import argparse
import json
import re
import time
import unicodedata
import urllib.request

BASE = "https://www.court.gov.cn"
LIST_RE = re.compile(r'href="/fabu/xiangqing/(\d+)\.html"[^>]*?(?:title="([^"]*)")?')
NUM_RE = re.compile(r"法释〔\d{4}〕\d+\s*号")
# 正文里被《》包裹的规范文件名
TITLE_RE = re.compile(r"《([^《》]{6,80})》")
KEYWORD = re.compile(r"解释|规定|批复|安排|决定|规则|办法|意见|细则")
SKIP_PUNCT = " 《》()（）〔〕[]【】「」·,，。、:：;；-—_/\"'"


def norm(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    return "".join(c for c in s if c not in SKIP_PUNCT)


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


def extract_title(text: str) -> str:
    """取正文中第一个含关键词的《》文件名；没有则退回列表标题。"""
    for m in TITLE_RE.finditer(text):
        inner = m.group(1)
        if KEYWORD.search(inner):
            return inner.strip()
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tools/spc_numbers.json")
    ap.add_argument("--cache", default="tools/spc_cache.json")
    ap.add_argument("--pages", type=int, default=21)
    ap.add_argument("--delay", type=float, default=0.25)
    args = ap.parse_args()

    try:
        cache = json.load(open(args.cache, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}

    # 1) 收集列表 (id -> 列表标题)
    items = {}
    for p in range(1, args.pages + 1):
        url = BASE + "/fabu/gengduo/16.html" if p == 1 else f"{BASE}/fabu/gengduo/16_{p}.html"
        try:
            html = http_get(url)
        except Exception as e:  # noqa: BLE001
            print(f"第 {p} 页抓取失败：{e}")
            continue
        for m in LIST_RE.finditer(html):
            items[m.group(1)] = (m.group(2) or "").strip()
        time.sleep(args.delay)
    print(f"列表共 {len(items)} 条")

    # 2) 逐正文解析法释号
    result = {}
    for idx, (sid, list_title) in enumerate(items.items(), 1):
        if sid in cache:
            rec = cache[sid]
        else:
            detail_url = f"{BASE}/fabu/xiangqing/{sid}.html"
            try:
                html = http_get(detail_url)
            except Exception as e:  # noqa: BLE001
                print(f"正文 {sid} 失败：{e}")
                continue
            num = (NUM_RE.search(html) or [None])[0] if NUM_RE.search(html) else ""
            title = extract_title(html) or list_title
            rec = {"num": re.sub(r"\s+", "", num) if num else "", "title": title, "url": detail_url}
            cache[sid] = rec
            time.sleep(args.delay)
        if not rec["num"]:
            continue
        key = norm(rec["title"])
        if not key:
            continue
        # 同一标题多次出现时，保留已带文号的记录
        if key not in result or not result[key]["num"]:
            result[key] = rec
        if idx % 50 == 0:
            print(f"  已处理 {idx}/{len(items)}，入库 {len(result)}")

    json.dump(cache, open(args.cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(result, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"完成：{len(result)} 条带法释号，写入 {args.out}")


if __name__ == "__main__":
    main()
