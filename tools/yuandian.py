#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""元典开放平台（open.chineselaw.com）免费配额增量补缺与核验。

设计约束（元典仅作官方源之后的最后兜底，严禁高频调用）：
- 不内置 API Key：仅从环境变量 YUANDIAN_API_KEY 或 web/yuandian.key 读取（后者已 .gitignore）。
- 严格串行 + 3 秒间隔，单次最多 3 部详情、积分预算 ≤ 25 分，超时 15 秒且失败不重试。
- 熔断：429 直接冷却 3 天；连续 2 次失败（超时/5xx/网络异常）冷却 7 天；冷却期内零请求。
- 只补本地主库及省级人大库「官方源确实未覆盖」的法规，避免重复消耗积分。

用法：
  python3 tools/yuandian.py check   # 只列候选，不取详情（5 积分）
  python3 tools/yuandian.py fill    # 补缺并写 web/yuandian-delta.json
  python3 tools/yuandian.py reset   # 手动清除熔断冷却
"""
import io, os, re, sys, json, time, html, gzip, base64, datetime, urllib.request, urllib.error, socket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'web', 'index.html')
CUSTOM_OUT = os.path.join(ROOT, 'web', 'custom-delta.json')
OUT = os.path.join(ROOT, 'web', 'yuandian-delta.json')
KEY_FILE = os.path.join(ROOT, 'web', 'yuandian.key')
CIRCUIT_FILE = os.path.join(ROOT, 'web', 'yuandian-circuit.json')
API = 'https://open.chineselaw.com/open/'

DAYS = 3            # 回看天数
MAX_DETAIL = 3      # 每次最多取详情部数（收紧，避免压垮元典）
MAX_POINTS = 25     # 单次运行积分上限（1 次检索 5 分 + 最多 3 次详情 15 分）
INTERVAL = 3.0      # 串行请求间隔（秒）
TIMEOUT = 15        # 单次请求超时（秒）
COOLDOWN_429 = 3    # 触发限流后冷却天数
COOLDOWN_FAIL = 7   # 连续失败后冷却天数

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import crawl_official as co
except Exception:
    co = None
try:
    import custom_sources as cs
except Exception:
    cs = None


def load_key():
    k = os.environ.get('YUANDIAN_API_KEY', '').strip()
    if not k and os.path.exists(KEY_FILE):
        k = io.open(KEY_FILE, encoding='utf-8').read().strip()
    return k


def load_circuit():
    if os.path.exists(CIRCUIT_FILE):
        try:
            return json.loads(io.open(CIRCUIT_FILE, encoding='utf-8').read())
        except Exception:
            pass
    return {'fails': 0, 'cooldown_until': '', 'reason': '', 'last_error': ''}


def save_circuit(c):
    try:
        io.open(CIRCUIT_FILE, 'w', encoding='utf-8').write(json.dumps(c, ensure_ascii=False))
    except Exception:
        pass


def circuit_blocked(c):
    until = c.get('cooldown_until') or ''
    if not until:
        return ''
    try:
        if datetime.date.today() < datetime.date.fromisoformat(until):
            return until
    except ValueError:
        pass
    return ''


def record_success():
    save_circuit({'fails': 0, 'cooldown_until': '', 'reason': '', 'last_error': ''})


def record_failure(msg, rate_limited=False):
    c = load_circuit()
    c['fails'] = int(c.get('fails') or 0) + 1
    c['last_error'] = str(msg)[:200]
    days = COOLDOWN_429 if rate_limited else (COOLDOWN_FAIL if c['fails'] >= 2 else 0)
    if days:
        c['cooldown_until'] = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
        c['reason'] = '触发限流' if rate_limited else '连续失败'
    save_circuit(c)
    print(f'  元典熔断保护：连续失败 {c["fails"]} 次' + (f'，冷却至 {c["cooldown_until"]}' if days else '，本次跳过后续请求'))
    return c


class RateLimited(RuntimeError):
    pass


def call(route, body, key, points):
    global MAX_POINTS
    if points > MAX_POINTS:
        print(f'  积分预算已用完（上限 {MAX_POINTS}），跳过 {route}')
        return None
    req = urllib.request.Request(
        API + route,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        headers={'X-API-Key': key, 'Content-Type': 'application/json; charset=utf-8',
                 'Accept': 'application/json',
                 'User-Agent': 'Mozilla/5.0 ChinaLawManual/1.0'},
        method='POST')
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            d = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        msg = e.read().decode('utf-8', 'replace')[:200]
        if e.code in (401, 403):
            raise RuntimeError(f'API Key 无效或无权限（HTTP {e.code}）：{msg}')
        if e.code == 429:
            raise RateLimited(f'触发限流（HTTP 429）：{msg}')
        raise RuntimeError(f'HTTP {e.code}: {msg}')
    except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
        raise RuntimeError(f'连接超时或网络异常：{str(e)[:120]}')
    except Exception as e:
        raise RuntimeError(f'请求异常：{str(e)[:120]}')
    MAX_POINTS -= points
    time.sleep(INTERVAL)
    if d.get('code') not in (200, None) or str(d.get('status', '')).lower() == 'fail':
        print(f'  {route} 业务失败:', d.get('message') or d)
        return None
    return d.get('data')


def local_titles():
    """收集主库、内联官方增量与省级库已有标题，避免重复消耗积分。"""
    titles, ft_keys = set(), set()
    s = io.open(INDEX, encoding='utf-8').read()
    m = re.search(r'window\.__DATA_B64="([^"]+)"', s)
    if m:
        d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
        titles.update(a[0] for a in d.get('laws', []) if isinstance(a, list) and a)
    m = re.search(r'window\.__FT_B64="([^"]+)"', s)
    if m:
        ft_keys.update(json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8')).keys())
    # 网页内已并入的官方/人大/PDF/司法解释等增量包，同样要计入去重
    for m in re.finditer(r'window\.__[A-Z0-9_]*B64="([^"]+)"', s):
        try:
            d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
            if isinstance(d, dict):
                for v in d.values():
                    if isinstance(v, dict) and v.get('title'):
                        titles.add(v['title'])
                    elif isinstance(v, list):
                        for x in v:
                            if isinstance(x, list) and x and isinstance(x[0], str):
                                titles.add(x[0])
                            elif isinstance(x, dict) and x.get('title'):
                                titles.add(x['title'])
            elif isinstance(d, list):
                for x in d:
                    if isinstance(x, list) and x and isinstance(x[0], str):
                        titles.add(x[0])
                    elif isinstance(x, dict) and x.get('title'):
                        titles.add(x['title'])
        except Exception:
            pass
    for p in (CUSTOM_OUT, OUT):
        if os.path.exists(p):
            try:
                for x in json.loads(io.open(p, encoding='utf-8').read()).get('items', []):
                    titles.add(x.get('title', ''))
                    ft_keys.add(x.get('key', ''))
            except Exception:
                pass
    return titles, ft_keys


def is_law_candidate(title):
    """只保留法规、司法解释、条例、规定、办法、决定、批复等规范文件，剔除公告通报类噪声。"""
    t = (title or '').strip()
    if len(t) < 6:
        return False
    if re.search(r'(发行公告|反倾销|期终复审|征集|通报|工作方案|公示|名单|中标|人事|任免|新闻发布会|解读|答记者问|公开征求意见|会议|调研|座谈|报告|裁定书?$)', t):
        return False
    if re.search(r'公告(\[|$|第)|^关于.+公告', t):
        return False
    return bool(re.search(r'(条例|规定|办法|解释|决定|决议|批复|法$|_rule|细则|章程|通则|指导意见)', t))


def norm(t):
    return re.sub(r'[\s《》()（）\[\]【】、，,。.:：\-—_]+', '', t or '')


def core(t):
    t = norm(t)
    for p in ('中华人民共和国', '河南省', '山东省', '湖南省', '北京市', '上海市', '广东省', '浙江省', '江苏省'):
        t = t.replace(p, '')
    return t


def in_local(title, norm_set, core_set):
    n, c = norm(title), core(title)
    return (n in norm_set) or (len(c) >= 6 and c in core_set)


def content_to_blocks(content):
    """把元典 content（HTML 或纯文本）转成 [{t:'h'|'p', x:'...'}]。"""
    if not content:
        return []
    if '<' in content and '>' in content:
        content = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', content, flags=re.S | re.I)
        content = re.sub(r'</(p|div|h[1-6]|li|br)\s*>', '\n', content, flags=re.I)
        content = re.sub(r'<br\s*/?>', '\n', content, flags=re.I)
        content = re.sub(r'<[^>]+>', '', content)
        content = html.unescape(content)
    blocks = []
    for line in content.replace('\r', '\n').split('\n'):
        t = re.sub(r'\s+', ' ', line).strip()
        if len(t) < 2:
            continue
        is_h = bool(re.match(r'^第[一二三四五六七八九十百零\d]+条', t)
                    or re.match(r'^第[一二三四五六七八九十百]+[章节]', t))
        blocks.append({'t': 'h' if is_h else 'p', 'x': t})
    # 元典返回正文同样走统一去噪，剔除网页署名、栏目与注释残余
    return cs.clean_blocks(blocks) if cs else blocks


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'fill'
    if mode == 'reset':
        record_success()
        print('已清除元典熔断冷却。')
        return 0
    key = load_key()
    if not key:
        print('未找到元典 API Key。请二选一：')
        print('  1) 设置环境变量 YUANDIAN_API_KEY')
        print('  2) 将 Key 写入 web/yuandian.key（已加入 .gitignore，不会上传）')
        print('  领取地址：https://open.chineselaw.com 登录后个人中心生成，每月免费 3,500 积分')
        return 2
    circuit = load_circuit()
    until = circuit_blocked(circuit)
    if until:
        reason = f'熔断冷却中（至 {until}，上次：{circuit.get("reason") or circuit.get("last_error", "")[:80]}），本次不请求元典'
        print(' ', reason)
        write_status({'date': datetime.date.today().isoformat(), 'candidates': 0, 'filtered': 0,
                      'keyConfigured': True, 'added': 0, 'pointsLeft': MAX_POINTS,
                      'skippedReason': reason, 'circuit': circuit})
        return 0
    today = datetime.date.today()
    start = (today - datetime.timedelta(days=DAYS)).isoformat()
    end = today.isoformat()
    print(f'元典兜底检查：{start} ~ {end} | 积分预算 {MAX_POINTS} | 最多 {MAX_DETAIL} 部')
    try:
        data = call('rh_fg_search', {'fbrq_start': start, 'fbrq_end': end, 'top_k': 50}, key, 5)
    except RateLimited as e:
        c = record_failure(str(e), rate_limited=True)
        write_status({'date': today.isoformat(), 'candidates': 0, 'filtered': 0,
                      'keyConfigured': True, 'added': 0, 'pointsLeft': MAX_POINTS,
                      'skippedReason': str(e), 'circuit': c})
        return 1
    except RuntimeError as e:
        c = record_failure(str(e))
        write_status({'date': today.isoformat(), 'candidates': 0, 'filtered': 0,
                      'keyConfigured': True, 'added': 0, 'pointsLeft': MAX_POINTS,
                      'skippedReason': str(e), 'circuit': c})
        return 1
    if data is None:
        return 1
    record_success()
    cands = data if isinstance(data, list) else (data.get('list') or data.get('records') or [])
    print(f'元典返回候选 {len(cands)} 部')
    titles, ft_keys = local_titles()
    ns = set(norm(t) for t in titles)
    cs = set(core(t) for t in titles)
    new = [x for x in cands if isinstance(x, dict) and x.get('fgmc')
           and is_law_candidate(x['fgmc']) and not in_local(x['fgmc'], ns, cs)]
    print(f'过滤后本地未收录法规 {len(new)} 部')
    for x in new[:20]:
        print('  +', x.get('fbrq', ''), x.get('sxx', ''), x['fgmc'][:55])
    status = {'date': today.isoformat(), 'candidates': len(cands), 'filtered': len(new),
              'keyConfigured': True, 'added': 0, 'pointsLeft': MAX_POINTS,
              'circuit': load_circuit()}
    write_status(status)
    if mode == 'check' or not new:
        return 0

    prev = []
    if os.path.exists(OUT):
        try:
            prev = json.loads(io.open(OUT, encoding='utf-8').read()).get('items', [])
        except Exception:
            pass
    merged = {x['key']: x for x in prev}
    added = 0
    for x in new[:MAX_DETAIL]:
        try:
            d = call('rh_fg_detail', {'id': x.get('id')} if x.get('id') else {'fgmc': x['fgmc']}, key, 5)
        except RateLimited as e:
            c = record_failure(str(e), rate_limited=True)
            status['skippedReason'] = str(e)
            status['circuit'] = c
            print('  详情请求限流，立即停止本次补缺:', e)
            break
        except RuntimeError as e:
            c = record_failure(str(e))
            status['skippedReason'] = str(e)
            status['circuit'] = c
            print('  详情请求失败，立即停止本次补缺:', e)
            break
        if not isinstance(d, dict):
            continue
        blocks = content_to_blocks(d.get('content'))
        if len(blocks) < 2:
            print('  跳过（无正文）:', x['fgmc'][:45])
            continue
        ydid = str(d.get('id') or x.get('id') or norm(x['fgmc']))
        k = 'YUANDIAN/' + ydid
        level = d.get('effect_first') or x.get('effect_first') or '法律'
        if level in ('法律', '行政法规', '司法解释', '部门规章', '地方性法规', '司法案例'):
            cat = level
        elif re.search(r'(两高|司法解释|法释)', level or ''):
            cat = '司法解释'
        elif re.search(r'(规章|部门)', level or ''):
            cat = '部门规章'
        elif re.search(r'(地方)', level or ''):
            cat = '地方性法规'
        elif re.search(r'(行政)', level or ''):
            cat = '行政法规'
        else:
            cat = '法律'
        item = {
            'title': d.get('fgmc') or x['fgmc'],
            'date': norm_date(d.get('fbrq') or x.get('fbrq') or ''),
            'source': '元典开放平台',
            'level': cat,
            'url': 'https://www.pkulaw.com' + (d.get('url') or '') if (d.get('url') or '').startswith('/') else (d.get('url') or ''),
            'key': k,
            'blocks': blocks,
            'sxx': d.get('sxx') or x.get('sxx') or '',
            'fbbm': d.get('fbbm') or x.get('fbbm') or '',
            'ssrq': d.get('ssrq') or x.get('ssrq') or '',
        }
        merged[k] = item
        added += 1
        print(f'  已补全文 {item["date"]} {item["title"][:50]}（{len(blocks)} 块）')
    out = {'generated': today.isoformat(), 'count': len(merged), 'items': sorted(merged.values(), key=lambda a: a.get('date', ''), reverse=True)}
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False))
    status['added'] = added
    status['pointsLeft'] = MAX_POINTS
    status['circuit'] = load_circuit()
    write_status(status)
    merge_into_custom(out['items'])
    print(f'完成：本次补入 {added} 部，累计 {len(merged)} 部，剩余积分预算 {MAX_POINTS}')
    return 0


def write_status(status):
    """记录运行状态（不含 Key）并写入数据包，供网页设置页显示。"""
    try:
        io.open(os.path.join(ROOT, 'web', 'yuandian-status.json'), 'w', encoding='utf-8').write(
            json.dumps(status, ensure_ascii=False))
        if os.path.exists(CUSTOM_OUT):
            cd = json.loads(io.open(CUSTOM_OUT, encoding='utf-8').read())
            cd['ydStatus'] = status
            io.open(CUSTOM_OUT, 'w', encoding='utf-8').write(json.dumps(cd, ensure_ascii=False))
    except Exception as e:
        print('写入元典状态跳过:', e)


def merge_into_custom(yd_items):
    """元典补入的法规同步并入 custom-delta.json，随每日内嵌包一起进入网页/APK。"""
    if not yd_items or not os.path.exists(CUSTOM_OUT):
        return
    try:
        cd = json.loads(io.open(CUSTOM_OUT, encoding='utf-8').read())
        merged = {x['key']: x for x in cd.get('items', [])}
        seen = set(norm(x.get('title', '')) for x in merged.values())
        for x in yd_items:
            n = norm(x.get('title', ''))
            if n and n not in seen:
                merged[x['key']] = x
                seen.add(n)
        items = sorted(merged.values(), key=lambda a: (a.get('date') or '', a.get('title') or ''), reverse=True)
        cd['items'] = items
        cd['count'] = len(items)
        io.open(CUSTOM_OUT, 'w', encoding='utf-8').write(json.dumps(cd, ensure_ascii=False))
        print(f'已并入省级法规包：共 {len(items)} 部')
    except Exception as e:
        print('并入省级法规包失败:', e)


def norm_date(s):
    m = re.search(r'(20\d\d)\D+(\d{1,2})\D+(\d{1,2})', s or '')
    if not m:
        return ''
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        try:
            return datetime.date(int(m.group(1)), int(m.group(3)), int(m.group(2))).isoformat()
        except ValueError:
            return ''


if __name__ == '__main__':
    sys.exit(main())
