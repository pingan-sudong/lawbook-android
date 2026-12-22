#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中国法律手册 · WebView 版每日增量更新

从国家法律法规数据库、中国人大网、最高人民法院、最高人民检察院、中国政府网
抓取最新法规公告，与 web/index.html 内置主库去重；发现新法规时抓取正文
（HTML 或 PDF 附件），合并进单文件网页，并输出 web/data/laws.json 与 web/delta.json。

无新增时退出码 0 且不改动任何文件，避免无意义提交。
"""
import os, re, io, sys, json, gzip, base64, html, datetime, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import crawl_official as co
import crawl_npc as cn
import fetch_official_fulltext as ff
import pdf_attachment as pa

INDEX = os.path.join(ROOT, 'web', 'index.html')
DATA_OUT = os.path.join(ROOT, 'web', 'data', 'laws.json')
DELTA_OUT = os.path.join(ROOT, 'web', 'delta.json')
STATE_OUT = os.path.join(ROOT, 'web', 'last_sync.json')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}


def clean_title(t):
    """去掉发布包装，取正式文件标题"""
    t = html.unescape(re.sub(r'\s+', ' ', t or '')).strip()
    for pat in (r'^.*?(?:发布|出台|印发|公布)《(.+)》$', r'^“两高”发布《(.+)》$'):
        m = re.match(pat, t)
        if m:
            t = m.group(1).replace('〈', '《').replace('〉', '》').strip()
            break
    return t.strip('《》 ')


def is_law_title(t):
    """仅保留正式法规/司法解释，排除新闻、批复、人事、草案、说明等噪声"""
    if not t or len(t) < 8 or len(t) > 120:
        return False
    if re.search(r'(草案|说明|汇报|审议结果|工作报告|答记者问|名单|任免|讲话|函|电报|贺信|讣告|公示|征求意见|发布会|部署|印发通知|通知部署)', t):
        return False
    if re.search(r'(关于《.+》的批复|关于.+的批复|职能配置|内设机构和人员编制|机构编制|选举工作|代表选举)', t):
        return False
    if re.search(r'(法|条例|规定|办法|解释|决定|细则|章程|通则|规程|主席令)$', t):
        return True
    return False


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


def fetch_json(url, timeout=25):
    return json.loads(fetch(url, timeout))


def load_index():
    s = io.open(INDEX, encoding='utf-8').read()
    d_b64 = re.search(r'window\.__DATA_B64="([^"]+)"', s).group(1)
    ft_b64 = re.search(r'window\.__FT_B64="([^"]+)"', s).group(1)
    data = json.loads(gzip.decompress(base64.b64decode(d_b64)).decode('utf-8'))
    full = json.loads(gzip.decompress(base64.b64decode(ft_b64)).decode('utf-8'))
    return s, data, full, d_b64, ft_b64


def collect_candidates():
    items = []
    def add(source, title, date, url, category):
        title = clean_title(title)
        if not is_law_title(title) or not date or not re.match(r'^20\d\d-\d\d-\d\d', date):
            return
        items.append({'source': source, 'title': title, 'date': date[:10], 'url': url, 'category': category})

    # 1. 最高法 / 最高检 / 国务院
    for fn in (co.court_list, co.spp_list, co.gov_list):
        try:
            for x in fn():
                add(x['source'], x['title'], x['date'], x['url'], x['category'])
        except Exception as e:
            print('[warn] 官网列表失败:', fn.__name__, e)

    # 2. 中国人大网「权威发布」与「法律」
    for col in ('c12435', 'c30834'):
        url = 'http://www.npc.gov.cn/npc/c2/' + col + '/index.html'
        try:
            page = fetch(url)
            for x in cn.parse_list(page, url):
                if cn.is_law(x['title']):
                    add('中国人大网', x['title'], x['date'], x['url'], '法律')
        except Exception as e:
            print('[warn] 人大列表失败:', col, e)

    # 3. 国家法律法规数据库「最新发布」精选
    try:
        agg = fetch_json('https://flk.npc.gov.cn/law-search/index/aggregateData')['data']
        for x in agg.get('xfsd', []):
            add('国家法律法规数据库', x.get('title', ''), x.get('gbrq', ''),
                'https://flk.npc.gov.cn/detail2.html?bbbs=' + urllib.parse.quote(x.get('bbbs', '')),
                x.get('flxz', '') or '法律')
    except Exception as e:
        print('[warn] flk 精选失败:', e)

    # 去重
    seen, out = set(), []
    for x in items:
        k = (co.norm(x['title']), x['date'])
        if k in seen:
            continue
        seen.add(k)
        out.append(x)
    out.sort(key=lambda x: x['date'], reverse=True)
    return out


def extract_fulltext(item):
    """优先官方 HTML 正文，其次官方公告页 PDF 附件；失败返回 None"""
    url = item['url']
    try:
        page = fetch(url, timeout=35)
    except Exception as e:
        print('  [warn] 页面拉取失败:', e)
        return None
    # PDF 直链
    if '.pdf' in url.lower():
        try:
            lines = pa.pdf_to_lines(pa.get_bytes(url))
            blocks = pa.lines_to_blocks(lines)
            if len(''.join(b['x'] for b in blocks)) > 500:
                return blocks
        except Exception as e:
            print('  [warn] PDF 解析失败:', e)
        return None
    # 公告页内 PDF 附件（全国人大、最高法常见）
    pdfs = pa.find_pdf_links(page, url)
    for pu in pdfs[:2]:
        try:
            lines = pa.pdf_to_lines(pa.get_bytes(pu))
            blocks = pa.lines_to_blocks(lines)
            if len(''.join(b['x'] for b in blocks)) > 500:
                return blocks
        except Exception as e:
            print('  [warn] 附件 PDF 解析失败:', e)
    # HTML 正文
    try:
        lines = ff.extract_lines(page, item['source'])
        blocks = ff.to_blocks(lines)
        text = ''.join(b['x'] for b in blocks)
        if len(text) > 500 and '第一条' in text:
            return blocks
    except Exception as e:
        print('  [warn] HTML 正文解析失败:', e)
    return None


def pack(obj):
    return base64.b64encode(gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)).decode('ascii')


def main():
    s, data, full, d_b64, ft_b64 = load_index()
    titles = [a[0] for a in data['laws']]
    state = json.loads(io.open(STATE_OUT, encoding='utf-8').read()) if os.path.exists(STATE_OUT) else {}
    last_date = state.get('lastDate', '2026-12-21')
    known = set(state.get('knownTitles', []))
    norm_set = set(co.norm(t) for t in titles) | set(co.norm(t) for t in known)
    core_set = set(co.core(t) for t in titles) | set(co.core(t) for t in known)
    keys = set(a[6] for a in data['laws'] if len(a) > 6)
    today = datetime.datetime.now().strftime('%Y-%m-%d')

    cands = collect_candidates()
    print('官方源法规候选:', len(cands), '| 主库:', len(titles), '| 基线:', last_date)
    new = [x for x in cands if x['date'] > last_date and not co.is_in_db(x['title'], norm_set, core_set)]
    # 按规范化标题去重（跨源同一法规只保留一条）
    seen, uniq = set(), []
    for x in new:
        k = co.norm(x['title'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    new = uniq
    print('新于基线且未入库:', len(new))

    added = []
    for x in new[:30]:
        print('  +', x['date'], x['source'], x['title'][:50])
        blocks = extract_fulltext(x)
        key = '增量/' + x['date'] + '/' + co.norm(x['title'])
        if key in keys:
            continue
        cat = x['category'] if x['category'] in ('法律', '行政法规', '司法解释', '部门规章', '地方性法规', '司法案例') else '法律'
        row = [x['title'], x['date'], x['date'], cat, 'current', 1, key, cat, cat]
        data['laws'].append(row)
        keys.add(key)
        norm_set.add(co.norm(x['title']))
        core_set.add(co.core(x['title']))
        if blocks:
            full[key] = {'title': x['title'], 'url': x['url'], 'blocks': blocks}
        added.append({'title': x['title'], 'date': x['date'], 'source': x['source'],
                      'category': cat, 'url': x['url'], 'key': key, 'hasFulltext': bool(blocks)})

    if not added:
        print('无新增法规，无需提交。')
        return

    data['updated'] = today
    data['total'] = len(data['laws'])
    s = s.replace(d_b64, pack(data), 1)
    s = s.replace(ft_b64, pack(full), 1)
    io.open(INDEX, 'w', encoding='utf-8').write(s)

    os.makedirs(os.path.dirname(DATA_OUT), exist_ok=True)
    io.open(DATA_OUT, 'w', encoding='utf-8').write(json.dumps(added, ensure_ascii=False, indent=2))
    io.open(DELTA_OUT, 'w', encoding='utf-8').write(json.dumps({
        'generated': today, 'count': len(added), 'items': added
    }, ensure_ascii=False, indent=2))
    state['lastDate'] = max([last_date] + [x['date'] for x in added])
    state['knownTitles'] = sorted(known | set(x['title'] for x in added))
    io.open(STATE_OUT, 'w', encoding='utf-8').write(json.dumps(state, ensure_ascii=False, indent=2))
    print('已并入', len(added), '部新法规，同步基线', state['lastDate'])


if __name__ == '__main__':
    main()
