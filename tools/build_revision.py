#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成在线数据修订层 web/data/revision.json（旧版 App 也能通过同步修正数据）。

原则：数据与程序分离。以后发现清洗规则/数据有误，只改服务端数据（本文件 + custom-delta.json
+ data/laws.json），已安装的新版 App 同步即可「连上最新数据库、去掉旧数据」，不需要重新发版。

内容：
  1. base：custom-delta.json（省级法规包）与 data/laws.json（官方新增）的元信息 upsert，
     用于覆盖旧版内嵌的同 key 条目（施行日期/效力状态/标题等）；
  2. 人工修订：web/revision-extra.json（可选）里的 drops / upserts / dedupe 原样并入，
     用于紧急剔除错误条目（如旧版误收的新闻、重复条目）。

revision 由内容哈希生成：内容不变则文件不变，避免每日无意义提交。
"""
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
OUT_WEB = os.path.join(WEB, 'data', 'revision.json')
OUT_ROOT = os.path.join(ROOT, 'data', 'revision.json')
EXTRA = os.path.join(WEB, 'revision-extra.json')


def _load(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        return json.loads(io.open(path, encoding='utf-8').read())
    except Exception:
        return default


def _embedded_keys():
    """读取 web/index.html 内联的 __CUSTOM_DELTA_B64，返回已随 App 内嵌的条目 key。"""
    import base64, gzip, re
    keys = set()
    try:
        s = io.open(os.path.join(WEB, 'index.html'), encoding='utf-8', errors='ignore').read()
        m = re.search(r'window\.__CUSTOM_DELTA_B64="([^"]+)"', s)
        if m:
            d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
            for it in d.get('items', []) or []:
                if it.get('key'):
                    keys.add(it['key'])
    except Exception:
        pass
    return keys


def _upsert_from_custom(item, with_blocks=False):
    u = {
        'title': item.get('title', ''),
        'date': item.get('date') or item.get('pub') or '',
        'from': item.get('from') or item.get('effective') or '',
        'status': item.get('status') or 'current',
        'key': item.get('key', ''),
        'level': item.get('level') or '地方性法规',
        'category': item.get('level') or '地方性法规',
        'source': item.get('source') or '',
        'url': item.get('url') or '',
    }
    # 未随 App 内嵌的新增法规：把全文段落一并下发，确保旧版同步后直接离线阅读全文，
    # 不会因 custom-delta.json 被 CDN 缓存命中旧版而退化成「跳转官网」。
    if with_blocks and item.get('blocks'):
        u['blocks'] = item['blocks']
    return u


def _upsert_from_add(item):
    return {
        'title': item.get('title', ''),
        'date': item.get('date') or '',
        'from': item.get('from') or item.get('effective') or '',
        'status': item.get('status') or 'current',
        'key': item.get('key', ''),
        'level': item.get('category') or item.get('level') or '法律',
        'category': item.get('category') or '法律',
        'source': item.get('source') or '',
        'url': item.get('url') or '',
    }


def build():
    upserts, seen = [], set()

    def push(u):
        if not u.get('title') or not u.get('key'):
            return
        k = u['key'] + '|' + u['title']
        if k in seen:
            return
        seen.add(k)
        upserts.append(u)

    # 官方新增条目（权威修订，优先）
    add = _load(os.path.join(WEB, 'data', 'laws.json'), []) or []
    for it in add:
        if isinstance(it, dict):
            push(_upsert_from_add(it))

    # 省级/部委法规包：已内嵌条目仅元信息（全文由 custom-delta.json 下发）；
    # 未内嵌的新增条目附带全文段落，保证旧版同步即可离线阅读。
    embedded = _embedded_keys()
    cpack = _load(os.path.join(WEB, 'custom-delta.json'), {}) or {}
    for it in cpack.get('items', []) or []:
        if isinstance(it, dict):
            push(_upsert_from_custom(it, with_blocks=(it.get('key') not in embedded)))

    drops, dedupe = [], []
    extra = _load(EXTRA, {}) or {}
    for d in extra.get('drops', []) or []:
        drops.append(d)
    for g in extra.get('dedupe', []) or []:
        dedupe.append(g)
    for u in extra.get('upserts', []) or []:
        # 人工 upsert 优先于自动生成；同 key+标题时覆盖自动条目，避免重复下发
        if isinstance(u, dict) and u.get('title') and u.get('key'):
            k = u['key'] + '|' + u['title']
            if k in seen:
                for idx, old in enumerate(upserts):
                    if old.get('key') + '|' + old.get('title') == k:
                        upserts[idx] = u
                        break
            else:
                seen.add(k)
                upserts.insert(0, u)

    body = {
        'schema': 1,
        'schemaNote': '在线数据修订层：drops 删除旧条目，upserts 覆盖同 key 字段，dedupe 按标题+公布日去重',
        'today': None,  # 下方填充
        'upserts': upserts,
        'drops': drops,
        'dedupe': dedupe,
    }
    import datetime
    body['today'] = datetime.date.today().isoformat()
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True)
    digest = hashlib.md5(raw.encode('utf-8')).hexdigest()[:10]
    # 数据包更新机制：revision 必须按字典序严格递增，旧版 App 用字符串比较选最新包。
    # 旧格式如 2026-12-25-92-fulltext，字母 Z 的 ASCII 大于任何数字，保证新包永远胜出。
    seq_path = os.path.join(WEB, 'revision-seq.json')
    seq = _load(seq_path, {'seq': 99}) or {'seq': 99}
    n = int(seq.get('seq', 99)) + 1
    io.open(seq_path, 'w', encoding='utf-8').write(
        json.dumps({'seq': n, 'note': '单调递增序号，供旧版按 revision 字典序判定最新数据包'},
                   ensure_ascii=False, indent=2) + '\n')
    body['revision'] = '%s-Z%04d-%s' % (body['today'], n, digest)
    out = json.dumps(body, ensure_ascii=False, indent=2) + '\n'
    for p in (OUT_WEB, OUT_ROOT):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        old = io.open(p, encoding='utf-8').read() if os.path.exists(p) else ''
        if old != out:
            io.open(p, 'w', encoding='utf-8').write(out)
    return body


def main():
    b = build()
    print('[revision] %s | upserts %d | drops %d | dedupe %d' %
          (b['revision'], len(b['upserts']), len(b['drops']), len(b['dedupe'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
