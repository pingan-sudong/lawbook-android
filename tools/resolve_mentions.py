#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核实新闻中提到的法规：本地/官方包检索 → 元典限量兜底。

设计原则（与每日任务「官方源优先、元典最后兜底」一致）：
1. 本地主库、全文包、官方增量包、省级人大包先检索；命中即结束，不消耗元典积分。
2. 仍未命中时才调用元典 rh_fg_search / rh_fg_detail，严格限量（默认最多 3 个名称、
   积分 ≤ 25、串行 3 秒、超时 15 秒、429/连续失败自动熔断冷却）。
3. 只有正文含 ≥2 条法规条文且发布机关不冲突，才认定为「法规全文」并并入省级/兜底包；
   元典若也只返回新华社通稿，如实标注「全文未公开」，绝不把新闻当法规全文入库。

用法：
  python3 tools/resolve_mentions.py            # 核实并输出 web/mention-resolved.json
  python3 tools/resolve_mentions.py --dry-run  # 只做本地/官方检索，不调用元典
"""
import io, os, re, sys, json, gzip, base64, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
INDEX = os.path.join(WEB, 'index.html')
MENTIONS = os.path.join(WEB, 'news-mentions.json')
OUT = os.path.join(WEB, 'mention-resolved.json')
DELTA = os.path.join(WEB, 'custom-delta.json')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_sources as cs
import yuandian as yd

MAX_NAMES = 3          # 每天最多向元典核实几个法规名
ARTICLE_CLAUSE = re.compile(r'^第[一二三四五六七八九十百零\d]+条', re.M)
CHAPTER_HEAD = re.compile(r'^第[一二三四五六七八九十百零]+章', re.M)


def load_local_index():
    """汇总本地所有已入库法规标题（主库 + 全文包 + 官方增量 + 省级包 + 元典包）。"""
    titles = set()
    if os.path.exists(INDEX):
        s = io.open(INDEX, encoding='utf-8').read()
        for m in re.finditer(r'window\.__[A-Z0-9_]*B64="([^"]+)"', s):
            try:
                d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
            except Exception:
                continue
            if isinstance(d, dict):
                for k, v in d.items():
                    if isinstance(v, dict) and v.get('title'):
                        titles.add(v['title'])
                    elif isinstance(v, list):
                        for x in v:
                            if isinstance(x, list) and x and isinstance(x[0], str) and len(x[0]) >= 4:
                                titles.add(x[0])
                            elif isinstance(x, dict) and x.get('title'):
                                titles.add(x['title'])
            elif isinstance(d, list):
                for x in d:
                    if isinstance(x, list) and x and isinstance(x[0], str) and len(x[0]) >= 4:
                        titles.add(x[0])
                    elif isinstance(x, dict) and x.get('title'):
                        titles.add(x['title'])
    for name in ('custom-delta.json', 'yuandian-delta.json', 'flk_delta.json',
                 'data/laws.json', 'delta.json', 'official-delta.json'):
        p = os.path.join(WEB, name)
        if not os.path.exists(p):
            continue
        try:
            d = json.loads(io.open(p, encoding='utf-8').read())
        except Exception:
            continue
        seq = d.get('items', d) if isinstance(d, dict) else d
        if isinstance(seq, list):
            for x in seq:
                if isinstance(x, list) and x and isinstance(x[0], str):
                    titles.add(x[0])
                elif isinstance(x, dict) and x.get('title'):
                    titles.add(x['title'])
    return {cs.title_key(t): t for t in titles if t}


def has_article_text(content):
    """正文必须含真实法规条文，才承认是法规全文。"""
    t = content or ''
    return len(ARTICLE_CLAUSE.findall(t)) + len(CHAPTER_HEAD.findall(t)) >= 2


def issuer_consistent(name, fbbm, real_level):
    """校验元典返回的发布机关与法规名称是否冲突。"""
    if not fbbm:
        return True, '元典未返回发布机关'
    if fbbm in ('中央军委', '国务院', '中共中央') and re.search(r'^(?:[^\s《》]{2,8}(?:省|市|自治区|自治州))', name):
        return False, f'标题为地方性法规但发布机关为{fbbm}（{real_level}），存在错配'
    return True, f'发布机关：{fbbm}（{real_level or "层级未标注"}）'


def collect_candidates():
    items = []
    if os.path.exists(MENTIONS):
        try:
            items = json.loads(io.open(MENTIONS, encoding='utf-8').read()).get('items', [])
        except Exception:
            items = []
    # 合并 data quality 报告中「未能确认发布文号、需元典核验」的条目
    QREP = os.path.join(WEB, 'quality-report.json')
    if os.path.exists(QREP):
        try:
            rep = json.loads(io.open(QREP, encoding='utf-8').read())
            for m in rep.get('needsYuandian', []):
                m = dict(m)
                m['kind'] = m.get('kind') or 'verify'
                items.append(m)
        except Exception:
            pass
    # 已核验完成（非 pending/error）的名称不再重复消耗元典配额
    done = set()
    if os.path.exists(OUT):
        try:
            for r in json.loads(io.open(OUT, encoding='utf-8').read()).get('items', []):
                if r.get('status') not in ('pending', 'error'):
                    done.add(cs.title_key(r.get('name') or ''))
        except Exception:
            pass
    seen, out = set(), []
    for m in sorted(items, key=lambda x: (0 if x.get('kind') == 'verify' else 1,
                                          x.get('date') or '', x.get('source') or '')):
        name = (m.get('name') or '').strip()
        k = cs.title_key(name)
        # 只核验真正的法规名：决定/决议/意见/通知/规划等文件一律不进元典队列
        if cs.title_form(name) != 'regulation':
            continue
        if not k or k in seen or k in done:
            continue
        seen.add(k)
        out.append(m)
    return out


def merge_into_delta(doc):
    """把核实通过的法规全文并入 custom-delta.json（按标题去重）。"""
    if not os.path.exists(DELTA):
        return 0
    d = json.loads(io.open(DELTA, encoding='utf-8').read())
    items = d.get('items', [])
    k = cs.title_key(doc['title'])
    if any(cs.title_key(x.get('title', '')) == k for x in items):
        return 0
    items.insert(0, doc)
    items.sort(key=lambda a: (a.get('date') or '', a.get('title') or ''), reverse=True)
    d['items'] = items
    d['count'] = len(items)
    io.open(DELTA, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    return 1


def main(dry=None):
    if dry is None:
        dry = '--dry-run' in sys.argv
    cands = collect_candidates()
    local = load_local_index()
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    results = []
    stats = {'local_hit': 0, 'yuandian_fulltext': 0, 'no_public_fulltext': 0,
             'not_regulation': 0, 'yuandian_skipped': 0, 'error': 0, 'added': 0}
    yd_queries = 0
    blocked = yd.circuit_blocked(yd.load_circuit()) if not dry else ''

    for m in cands:
        name = (m.get('name') or '').strip()
        k = cs.title_key(name)
        if k in local:
            stats['local_hit'] += 1
            results.append({'name': name, 'status': 'local_hit', 'matched': local[k],
                            'source': m.get('source', ''), 'url': m.get('url', ''),
                            'reason': '本地主库/官方增量包已有正式全文'})
            continue
        if dry:
            results.append({'name': name, 'status': 'pending', 'source': m.get('source', ''),
                            'url': m.get('url', ''), 'reason': '本地与官方包未收录，待元典兜底'})
            continue
        if blocked or yd_queries >= MAX_NAMES or yd.MAX_POINTS < 15:
            stats['yuandian_skipped'] += 1
            results.append({'name': name, 'status': 'pending', 'source': m.get('source', ''),
                            'url': m.get('url', ''), 'reason': blocked or '今日元典限量已达上限'})
            continue
        key = yd.load_key()
        if not key:
            stats['yuandian_skipped'] += 1
            results.append({'name': name, 'status': 'pending', 'source': m.get('source', ''),
                            'url': m.get('url', ''), 'reason': '未配置元典 API Key'})
            continue
        yd_queries += 1
        try:
            data = yd.call('rh_fg_search', {'fgmc': name, 'top_k': 5}, key, 5)
            cands_yd = data if isinstance(data, list) else (data or {}).get('list', [])
            # 优先选名称与查询最贴合的候选
            exact = [x for x in cands_yd if cs.title_key(x.get('fgmc') or '') == k
                     or name in (x.get('fgmc') or '')]
            picked = (exact or cands_yd)[:1]
            if not picked:
                st = 'not_regulation' if m.get('kind') == 'verify' else 'no_public_fulltext'
                results.append({'name': name, 'status': st, 'kind': m.get('kind', 'mention'),
                                'source': m.get('source', ''), 'url': m.get('url', ''),
                                'reason': '元典未检索到对应法规，不能确认为法规' if st == 'not_regulation'
                                          else '元典未检索到对应法规'})
                stats[st] += 1
                continue
            c = picked[0]
            if not has_article_text(c.get('content') or ''):
                d = yd.call('rh_fg_detail', {'id': c['id']} if c.get('id') else {'fgmc': name}, key, 5)
                if isinstance(d, dict) and has_article_text(d.get('content') or ''):
                    c = d
            fbbm = c.get('fbbm') or ''
            xl = c.get('xljb_2') or c.get('effect_second') or c.get('effect_first') or ''
            ok_issuer, issuer_note = issuer_consistent(name, fbbm, xl)
            content = c.get('content') or ''
            if has_article_text(content) and ok_issuer:
                raw_title = c.get('fgmc') or name
                title = cs.clean_law_title(raw_title) or name
                blocks = []
                for line in content.splitlines():
                    t = re.sub(r'\s+', ' ', line).strip()
                    if len(t) < 2:
                        continue
                    is_h = bool(re.match(r'^第[一二三四五六七八九十百零]+条', t)
                                or re.match(r'^第[一二三四五六七八九十百零]+[章节]', t))
                    blocks.append({'t': 'h' if is_h else 'p', 'x': t})
                blocks = cs.clean_blocks(blocks)
                doc = {'title': title, 'date': c.get('fbrq') or m.get('date') or '',
                       'source': '元典兜底核验', 'url': c.get('url') or m.get('url') or '',
                       'level': xl or '待核', 'key': 'MENTION/' + str(c.get('id') or k),
                       'blocks': blocks, 'issuer': fbbm, 'issuerNote': issuer_note}
                added = merge_into_delta(doc)
                stats['added'] += added
                stats['yuandian_fulltext'] += 1
                results.append({'name': name, 'status': 'yuandian_fulltext', 'matched': title,
                                'issuer': fbbm, 'level': xl, 'added': added,
                                'source': m.get('source', ''), 'url': c.get('url') or m.get('url', ''),
                                'reason': issuer_note})
            else:
                stats['no_public_fulltext'] += 1
                results.append({'name': name, 'status': 'no_public_fulltext',
                                'issuer': fbbm, 'level': xl, 'source': m.get('source', ''),
                                'url': c.get('url') or m.get('url', ''),
                                'reason': ('仅通稿/无条文，全文尚未公开' if not has_article_text(content)
                                           else issuer_note)})
            yd.record_success()
        except yd.RateLimited as e:
            yd.record_failure(str(e), rate_limited=True)
            stats['error'] += 1
            blocked = yd.circuit_blocked(yd.load_circuit())
            results.append({'name': name, 'status': 'pending', 'source': m.get('source', ''),
                            'url': m.get('url', ''), 'reason': f'元典限流，已熔断：{str(e)[:90]}'})
        except Exception as e:
            yd.record_failure(str(e))
            stats['error'] += 1
            results.append({'name': name, 'status': 'pending', 'source': m.get('source', ''),
                            'url': m.get('url', ''), 'reason': f'元典核验失败：{str(e)[:90]}'})

    out = {'generated': today, 'mode': 'dry-run' if dry else 'live', 'stats': stats, 'items': results}
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, indent=2))
    print('核实完成:', json.dumps(stats, ensure_ascii=False))
    for r in results[:20]:
        print(' ', r['status'], '|', r['name'][:36], '|', str(r.get('issuer') or '')[:12],
              '|', r['reason'][:70])
    return 0


if __name__ == '__main__':
    sys.exit(main())
