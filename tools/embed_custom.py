#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把服务端抓取的全国省级人大法规包内嵌进单文件网页版，确保离线与单文件分享可用。"""
import io, os, re, gzip, base64, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'web', 'index.html')
DELTA = os.path.join(ROOT, 'web', 'custom-delta.json')
PAT = re.compile(r'window\.__CUSTOM_DELTA_B64="[^"]*";')


def main():
    if not os.path.exists(DELTA):
        print('无 custom-delta.json，跳过内嵌')
        return
    raw = io.open(DELTA, 'rb').read()
    b64 = base64.b64encode(gzip.compress(raw, compresslevel=9)).decode('ascii')
    s = io.open(INDEX, encoding='utf-8').read()
    tag = 'window.__CUSTOM_DELTA_B64="' + b64 + '";'
    if PAT.search(s):
        s = PAT.sub(lambda m: tag, s, count=1)
    else:
        anchor = 'window.APP_DATA=JSON.parse(dec(window.__DATA_B64));'
        assert anchor in s, 'anchor missing'
        s = s.replace(anchor, tag + '\n  ' + anchor, 1)
    io.open(INDEX, 'w', encoding='utf-8').write(s)
    d = json.loads(raw.decode('utf-8'))
    print(f'已内嵌 {d.get("count", 0)} 部省级地方性法规，gzip+base64 {len(b64)//1024} KB，index.html {len(s)//1024} KB')


if __name__ == '__main__':
    main()
