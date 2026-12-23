#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 lawrefbook.github.io 官方搜索索引生成真实正文 URL 映射表，并内嵌到 web/index.html。

背景：App 主库目录来自 lawrefbook，但其详情页文件名会去掉《》〈〉“”等标点、
括号注释以及超长标题省略号；前端按标题直接拼 URL 会 404。
本脚本按官方 search-index.json 生成 (标题, 公布日) -> 真实路径 的精确映射，
既作为在线包 web/data/url-map.json 供每日同步，也 gzip+base64 内嵌进主页面离线可用。

用法：
  python3 tools/refresh_urlmap.py            # 抓取并写入映射表 + 内嵌
  python3 tools/refresh_urlmap.py --offline  # 仅用现有 web/data/url-map.json 重新内嵌
"""
import base64
import datetime
import gzip
import io
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
OUT = os.path.join(WEB, 'data', 'url-map.json')
MASTER = os.path.join(WEB, 'index.html')
INDEX_URL = 'https://lawrefbook.github.io/search-index.json'
SITE = 'https://lawrefbook.github.io'
PUB_RE = re.compile(r'(\d{4}-\d{2}-\d{2})/?$')


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', errors='replace')


def build_map():
    raw = json.loads(http_get(INDEX_URL))
    secs = [x[1] for x in raw['s']]
    rows = []
    for title, slug, sec, *_ in raw['i']:
        if sec < 0 or sec >= len(secs):
            continue
        m = PUB_RE.search(slug)
        pub = m.group(1) if m else ''
        rows.append([title, pub, slug.rstrip('/'), sec])
    return {'v': datetime.date.today().isoformat(), 's': secs, 'm': rows}


def embed(doc):
    txt = io.open(MASTER, encoding='utf-8').read()
    b64 = base64.b64encode(gzip.compress(
        json.dumps(doc, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)).decode('ascii')
    marker = 'window.__URLMAP_B64="'
    if marker in txt:
        m = re.search(r'window\.__URLMAP_B64="[^"]+"', txt)
        txt = txt[:m.start()] + marker + b64 + '"' + txt[m.end():]
    else:
        anchor = 'window.__DATA_B64="'
        assert anchor in txt, '未找到 window.__DATA_B64 插入点'
        txt = txt.replace(anchor, 'window.__URLMAP_B64="' + b64 + '";\n  ' + anchor, 1)
    io.open(MASTER, 'w', encoding='utf-8').write(txt)
    return len(b64)


def main():
    offline = '--offline' in sys.argv
    json_only = '--json-only' in sys.argv
    if offline:
        doc = json.loads(io.open(OUT, encoding='utf-8').read())
    else:
        doc = build_map()
        io.open(OUT, 'w', encoding='utf-8').write(
            json.dumps(doc, ensure_ascii=False, separators=(',', ':')))
    n = 0 if json_only else embed(doc)
    print('URL 映射表：%d 条 | %d 分类 | 内嵌 base64 %d 字符 | 版本 %s' %
          (len(doc['m']), len(doc['s']), n, doc['v']))


if __name__ == '__main__':
    main()
