# -*- coding: utf-8 -*-
"""抓取最高法/最高检/国务院官网最新法规，与现有数据源比对，输出未入库候选"""
import io, re, os, json, gzip, base64, urllib.request, html

UA = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.gov.cn/'}
INDEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web', 'index.html')

def get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'replace')

def norm(t):
    """标题规范化：去标点、书名号、空白，用于模糊比对"""
    t = html.unescape(t or '')
    t = re.sub(r'[《》〈〉\s\u3000（）()\[\]【】、，。；：·—\-"\'“”‘’]', '', t)
    return t

def core(t):
    """提取核心标题（去掉发布机关前缀）"""
    t = norm(t)
    for p in ['最高人民法院最高人民检察院关于', '最高人民法院关于', '最高人民检察院关于',
              '两高关于', '最高法关于', '最高人民法院发布', '最高法发布', '两高发布',
              '国务院关于', '国务院办公厅关于', '中共中央办公厅国务院办公厅关于']:
        if t.startswith(p):
            t = t[len(p):]
            break
    return t

def load_existing():
    s = io.open(INDEX, encoding='utf-8').read()
    b64 = re.search(r'window\.__DATA_B64="([^"]+)"', s).group(1)
    d = json.loads(gzip.decompress(base64.b64decode(b64)).decode())
    titles = [a[0] for a in d['laws']]
    return titles, d.get('updated', '')

def is_in_db(title, norm_set, core_set):
    n, c = norm(title), core(title)
    if n in norm_set or c in core_set:
        return True
    # 去掉"最高人民法院发布"等前缀后的《...》内层标题也要比对
    inner = re.search(r'关于(.+?)的(?:解释|规定|决定|批复|通知|意见|办法|条例)', n)
    if inner:
        k = inner.group(1)
        if len(k) >= 6 and any(k in x for x in core_set):
            return True
    return False

def court_list():
    out = []
    for pg in range(1, 6):
        u = 'https://www.court.gov.cn/fabu/gengduo/16.html' if pg == 1 else \
            'https://www.court.gov.cn/fabu/gengduo/16_%d.html' % pg
        try:
            s = get(u)
        except Exception as e:
            print('最高法页失败', u, e)
            continue
        for tag, date in re.findall(
            r'<li>\s*(<a[^>]+>.*?</a>)\s*<i class="date">([^<]+)</i>', s, re.S):
            tm = re.search(r'title="([^"]+)"', tag)
            hm = re.search(r'href="([^"]+)"', tag)
            if not hm:
                continue
            title = html.unescape(tm.group(1)).strip() if tm else html.unescape(re.sub(r'<[^>]+>', '', tag)).strip()
            href = hm.group(1)
            if href.startswith('/'):
                href = 'https://www.court.gov.cn' + href
            out.append({'source': '最高人民法院', 'title': title, 'date': date.strip(),
                        'url': href, 'category': '司法解释'})
    return out

def spp_list():
    out = []
    for u, cat in [('https://www.spp.gov.cn/spp/sfjs/index.shtml', '司法解释'),
                   ('https://www.spp.gov.cn/spp/fl/index.shtml', '法律')]:
        try:
            s = get(u)
        except Exception as e:
            print('最高检页失败', u, e)
            continue
        for href, txt in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', s, re.S):
            t = html.unescape(re.sub(r'<[^>]+>', ' ', txt)).strip()
            m = re.search(r'(20\d\d-\d\d-\d\d)', t)
            if not m:
                continue
            title = re.sub(r'\s*20\d\d-\d\d-\d\d.*$', '', t).strip()
            if len(title) < 8:
                continue
            if href.startswith('/'):
                href = 'https://www.spp.gov.cn' + href
            href = href.replace('https://www.spp.gov.cn//', 'https://www.spp.gov.cn/')
            out.append({'source': '最高人民检察院', 'title': title, 'date': m.group(1),
                        'url': href, 'category': cat})
    return out

def gov_list():
    s = get('https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json')
    rows = json.loads(s)
    out = []
    for r in rows:
        title = (r.get('TITLE') or '').strip()
        date = (r.get('DOCRELPUBTIME') or '').strip()[:10]
        url = (r.get('URL') or '').strip()
        if not title or not date or not url:
            continue
        if url.startswith('./'):
            url = 'https://www.gov.cn/zhengce/' + url[2:]
        out.append({'source': '国务院', 'title': title, 'date': date,
                    'url': url, 'category': '行政法规'})
    return out

def main():
    titles, updated = load_existing()
    print('现有数据源更新至:', updated, ' 法规数:', len(titles))
    norm_set = set(norm(t) for t in titles)
    core_set = set(core(t) for t in titles)

    all_items = court_list() + spp_list() + gov_list()
    print('三官网列表合计:', len(all_items))
    # 去重(按url+title)
    seen = set(); uniq = []
    for x in all_items:
        k = (x['title'], x['url'].split('#')[0])
        if k in seen: continue
        seen.add(k); uniq.append(x)

    # 只保留2026年，且未入库
    cand = [x for x in uniq if x['date'] >= '2026-01-01' and not is_in_db(x['title'], norm_set, core_set)]
    cand.sort(key=lambda x: x['date'], reverse=True)
    print('2026年未入库候选:', len(cand))
    for x in cand:
        print(' ', x['date'], '|', x['source'], '|', x['title'][:60])
    json.dump(cand, io.open('/tmp/official_candidates.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

if __name__ == '__main__':
    main()
