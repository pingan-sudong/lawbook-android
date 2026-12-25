#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 revision 差异生成逐条增量补丁 data/patch.json，供旧版秒级同步，避免每次全量拉 2.9MB。"""
import json, os, subprocess, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(REPO, 'web')


def _load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def _git(rel, commit):
    try:
        out = subprocess.check_output(
            ['git', '-C', REPO, 'show', '%s:%s' % (commit, rel)], text=True)
        return json.loads(out)
    except Exception:
        return None


def _prev_commit(cur_rev):
    try:
        commits = subprocess.check_output(
            ['git', '-C', REPO, 'log', '--format=%H', '-30'], text=True).split()
    except Exception:
        return None
    for c in commits[1:]:
        r = _git('web/data/revision.json', c)
        if r and r.get('revision') and r.get('revision') != cur_rev:
            return c, r.get('revision')
    return None


def main():
    rev = _load(os.path.join(WEB, 'data/revision.json'), {}) or {}
    cur_rev = rev.get('revision', '')
    if not cur_rev:
        print('[patch] 当前 revision.json 无效')
        return 1
    prev = _prev_commit(cur_rev)
    if not prev:
        print('[patch] 未找到上一版 revision，跳过')
        return 0
    prev_commit, from_rev = prev
    cur_c = _load(os.path.join(WEB, 'custom-delta.json'), {}) or {}
    prev_c = _git('web/custom-delta.json', prev_commit) or {}
    cur_r = _load(os.path.join(WEB, 'data/revision.json'), {}) or {}
    prev_r = _git('web/data/revision.json', prev_commit) or {}
    cur_l = _load(os.path.join(WEB, 'data/laws.json'), []) or []
    prev_l = _git('web/data/laws.json', prev_commit) or []

    pc = {x.get('key'): x for x in (prev_c.get('items') or []) if isinstance(x, dict)}
    cc = {x.get('key'): x for x in (cur_c.get('items') or []) if isinstance(x, dict)}
    upserts = {}
    for k, x in cc.items():
        if k not in pc or pc[k] != x:
            upserts[(k, x.get('title', ''))] = x
    deletes = [k for k in pc if k not in cc]

    pr = {(x.get('key'), x.get('title')): x for x in (prev_r.get('upserts') or []) if isinstance(x, dict)}
    cr = {(x.get('key'), x.get('title')): x for x in (cur_r.get('upserts') or []) if isinstance(x, dict)}
    for k, x in cr.items():
        if k not in pr or pr[k] != x:
            upserts[k] = x
    p_drops = set(json.dumps(d, sort_keys=True, ensure_ascii=False) for d in (prev_r.get('drops') or []))
    drops = [d for d in (cur_r.get('drops') or [])
             if json.dumps(d, sort_keys=True, ensure_ascii=False) not in p_drops]

    pl = set(json.dumps(x, sort_keys=True, ensure_ascii=False)
             for x in (prev_l if isinstance(prev_l, list) else []))
    law_rows = [x for x in (cur_l if isinstance(cur_l, list) else [])
                if json.dumps(x, sort_keys=True, ensure_ascii=False) not in pl]

    patch = {
        'schema': 1,
        'revision': cur_rev,
        'fromRevision': from_rev,
        'generatedFrom': prev_commit[:10],
        'upserts': list(upserts.values()),
        'drops': drops,
        'dedupe': cur_r.get('dedupe') or [],
        'lawRows': law_rows,
    }
    out = json.dumps(patch, ensure_ascii=False, indent=2) + '\n'
    for p in (os.path.join(WEB, 'data/patch.json'), os.path.join(REPO, 'data/patch.json')):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(out)
    print('[patch] %s <- %s | upserts %d | drops %d | lawRows %d | %d bytes' %
          (cur_rev, from_rev, len(patch['upserts']), len(drops), len(law_rows),
           len(out.encode('utf-8'))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
