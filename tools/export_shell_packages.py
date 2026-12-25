#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把前端内嵌的数据包导出为后端真相源产物（前端只留代码与缓存）。"""
import base64, gzip, hashlib, json, os, re, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(REPO, 'web')
DATA = os.path.join(WEB, 'data')
SHELL_HTML = sys.argv[1] if len(sys.argv) > 1 else '/workspace/中国法律手册APP/index.html'


def dec(b64):
    return gzip.decompress(base64.b64decode(b64))


def grab_b64(html, name):
    m = re.search(re.escape(name) + r'="([^"]+)"', html)
    if not m:
        raise RuntimeError('未找到内嵌块 ' + name)
    return dec(m.group(1))


def write_bytes(rel, raw):
    p = os.path.join(WEB, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(raw)
    return {
        'path': rel,
        'size': len(raw),
        'md5': hashlib.md5(raw).hexdigest(),
    }


def main():
    html = open(SHELL_HTML, encoding='utf-8').read()
    init = html[html.index('window.__URLMAP_B64='):html.index('<!-- PDF 组件内联')]

    app_data = grab_b64(html, '__DATA_B64')
    ft = json.loads(grab_b64(html, '__FT_B64').decode('utf-8'))
    official = json.loads(grab_b64(html, '__OFFICIAL_B64').decode('utf-8'))
    np_pdf = json.loads(grab_b64(html, '__NPC_PDF_B64').decode('utf-8'))
    ft.update(official)
    ft.update(np_pdf)
    inlines = [json.loads(dec(m.group(1)).decode('utf-8'))
               for m in re.finditer(r'dec\("([^"]+)"\)', init)]
    delta_new = []
    for x in inlines:
        delta_new.extend(x if isinstance(x, list) else [])
    flk_delta_raw = grab_b64(html, '__APP_FLK_DELTA_B64') if '__APP_FLK_DELTA_B64' in html else None
    if flk_delta_raw is None:
        m = re.search(r'window\.APP_FLK_DELTA=(\{.*?\});\s*</script>', html, re.S)
        if not m:
            raise RuntimeError('未找到 APP_FLK_DELTA')
        flk_delta_raw = m.group(1).encode('utf-8')
    gbfont = grab_b64(html, '__GBFONT_B64')

    pkgs = []
    pkgs.append(write_bytes('data/app-data.json', app_data))
    pkgs.append(write_bytes('data/fulltext.json', json.dumps(ft, ensure_ascii=False, separators=(',', ':')).encode('utf-8')))
    pkgs.append(write_bytes('data/delta-new.json', json.dumps(delta_new, ensure_ascii=False, separators=(',', ':')).encode('utf-8')))
    pkgs.append(write_bytes('data/flk-delta.json', flk_delta_raw))
    pkgs.append(write_bytes('data/gbfont.ttf', gbfont))
    # 已有产物也纳入清单并校验 MD5
    for rel in ('custom-delta.json', 'data/url-map.json', 'data/laws.json',
                'data/revision.json', 'data/patch.json', 'data/sync.json'):
        p = os.path.join(WEB, rel)
        raw = open(p, 'rb').read()
        pkgs.append({'path': rel, 'size': len(raw), 'md5': hashlib.md5(raw).hexdigest()})

    manifest = {
        'schema': 1,
        'note': '后端数据真相源包清单：前端为空壳，仅按此清单下载并缓存',
        'packages': {p['path']: {'size': p['size'], 'md5': p['md5']} for p in pkgs},
    }
    out = json.dumps(manifest, ensure_ascii=False, indent=2) + '\n'
    with open(os.path.join(DATA, 'packages.json'), 'w', encoding='utf-8') as f:
        f.write(out)
    print('[shell-packages] 导出 %d 个后端包' % len(pkgs))
    for p in pkgs:
        print('  %-26s %9d B  md5=%s' % (p['path'], p['size'], p['md5'][:12]))


if __name__ == '__main__':
    main()
