#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务端抓取全国省级人大官网地方性法规（解决源站无 CORS 时网页版无法直连的问题）。

输出 web/custom-delta.json 与 web/custom-sources-status.json。
"""
import io, os, re, json, datetime, hashlib, concurrent.futures, urllib.request
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.join(ROOT, 'custom-sources.json')
OUT = os.path.join(ROOT, 'web', 'custom-delta.json')
STATUS_OUT = os.path.join(ROOT, 'web', 'custom-sources-status.json')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36',
      'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'zh-CN,zh;q=0.9'}

NOISE = re.compile(r'新闻发布会|直播|调研|座谈|出席|主持|考察|看望|慰问|解读|征求意见|目录|立法计划|工作报告|述职|专访|访谈|会议召开|图片|视频|选举任免|人事任免|任免名单|批准202\d年|预算调整方案|决算|会议决定召开|英文版|一图读懂|答记者问|实录|培训班|研讨会|论坛|工作座谈会|论证会|听证会')
LAW = re.compile(r'条例|规定|办法|决定|决议|解释|批复|法$')
BODY_CANDS = [
    '.detail_article_content .con', '.detail_article_content', '.TRS_Editor', '#UCAP-CONTENT',
    '.txt_txt', '.law-body', '.pages_content', '.article', '.content', '#content',
    '.zoom', '#Zoom', '.article-content', '.news_content', '.detail_content',
    '.con_txt', '.text', 'article', 'main'
]


def get(url, timeout=14):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(1200000)
    for enc in ('utf-8', 'gb18030', 'gbk'):
        try:
            return raw.decode(enc)
        except Exception:
            pass
    return raw.decode('utf-8', 'replace')


def is_law_title(t):
    t = (t or '').strip()
    return 8 <= len(t) <= 100 and not NOISE.search(t) and bool(LAW.search(t))


def _valid_date(y, a, b):
    """严格校验年月日是否真实存在，返回 YYYY-MM-DD 或空串。"""
    try:
        dt = datetime.date(int(y), int(a), int(b))
    except (ValueError, TypeError):
        return ''
    return dt.isoformat() if 2000 <= dt.year <= 2035 else ''


def norm_date(s):
    """日期校准：识别 YYYY-MM-DD / YYYY年M月D日，并纠正 YYYY-DD-MM 日月颠倒。"""
    if not s:
        return ''
    m = re.search(r'(20\d\d)\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})', s)
    if not m:
        return ''
    y, a, b = m.group(1), int(m.group(2)), int(m.group(3))
    return _valid_date(y, a, b) or _valid_date(y, b, a) or ''


def date_from_url(url):
    """从 URL 路径 / 文件名提取发布日期（用于 PDF 附件等无 HTML 日期的场景）。"""
    if not url:
        return ''
    p = urlparse(url)
    # viewer.html?file=/lnrd/.../2026-10/20/...pdf 时，file 参数才是真实路径
    from urllib.parse import parse_qs, unquote
    file_param = parse_qs(p.query).get('file', [''])[0]
    path = unquote(file_param) if file_param else p.path
    # /2026-10-20/ 或 /2026/10/20/ 或 /20261020/
    for rx in (r'/(20\d\d)-(\d{1,2})-(\d{1,2})(?=/|\D|$)',
               r'/(20\d\d)/(\d{1,2})/(\d{1,2})(?=/|\D|$)',
               r'/(20\d\d)(\d{2})(\d{2})(?=/|\D|$)',
               r'/(20\d\d)-(\d{1,2})/(\d{1,2})(?=/|\D|$)'):
        m = re.search(rx, path)
        if m:
            d = _valid_date(m.group(1), m.group(2), m.group(3))
            if d:
                return d
    # 文件名：P020261130...pdf 或 2026102017564195326.pdf
    fname = path.rsplit('/', 1)[-1]
    m = (re.search(r'P0(20\d\d)(\d{2})(\d{2})', fname)
         or re.search(r'(?:^|[^0-9])(20\d\d)(\d{2})(\d{2})\d{6,}', fname))
    if m:
        return _valid_date(m.group(1), m.group(2), m.group(3))
    return ''


def find_date(html, soup, url=''):
    """按可靠性优先级取发布日期并校准：
    1) 页面可见的「时间/发布时间/发布日期」标签（山东 meta 为年-日-月，可见时间才正确）
    2) meta PubDate / article:published_time（经合法性校验与日月互换纠正）
    3) URL 路径或 PDF 文件名中的日期
    4) 页面全文首个合法日期
    """
    text = re.sub(r'\s+', ' ', soup.get_text(' ', strip=True) if soup else html)
    vis = re.search(r'(?:发布时间|发布日期|发文日期|公布日期|时间)\s*[:：]\s*(20\d\d\s*[-年/.]\s*\d{1,2}\s*[-月/.]\s*\d{1,2})', text)
    d = norm_date(vis.group(1) if vis else '')
    if d:
        return d
    if soup is not None:
        m = (soup.find('meta', attrs={'name': re.compile('PubDate|publishdate', re.I)})
             or soup.find('meta', attrs={'property': 'article:published_time'}))
        d = norm_date(m.get('content') if m and m.get('content') else '')
        if d:
            return d
    d = date_from_url(url)
    if d:
        return d
    r = (re.search(r'20\d\d[-/.]\d{1,2}[-/.]\d{1,2}', html)
         or re.search(r'20\d\d[-年/.]\d{1,2}[-月/.]\d{1,2}', html))
    return norm_date(r.group(0) if r else '')


def clean_title(t, soup):
    t = re.sub(r'[\s_\-—|]+(湖南人大网|中国浙江人大|山东人大门户网站|天津人大|江苏人大|河南人大网|中国湖北人大|河北人大|山西人大|内蒙古人大|辽宁人大|吉林人大|黑龙江人大|上海人大|安徽人大|福建人大网|江西人大|广东人大网|广西人大|海南人大|重庆人大网|四川人大|贵州人大|云南人大网|西藏人大|陕西人大|甘肃人大|青海人大|宁夏人大|新疆人大|北京人大).*$', '', t or '').strip()
    t = re.sub(r'^[《]|》$', '', t).strip()
    if not t:
        h1 = soup.select_one('h1.detail_title') or soup.find('h1')
        if h1:
            t = h1.get_text(' ', strip=True)
    if not t:
        og = soup.find('meta', attrs={'property': 'og:title'})
        t = og.get('content') if og and og.get('content') else (soup.title.get_text(strip=True) if soup.title else '')
    return re.sub(r'\s+', ' ', t).strip()


def extract_body(html, url, link_title=''):
    soup = BeautifulSoup(html, 'html.parser')
    body = None
    for sel in BODY_CANDS:
        try:
            el = soup.select_one(sel)
            if el and len(re.sub(r'\s+', '', el.get_text())) > 220:
                body = el
                break
        except Exception:
            pass
    if not body:
        # 兜底：找包含最多 <p> 且正文长度足够的 div
        best, score = None, 0
        for el in soup.find_all(['div', 'section']):
            ps = el.find_all('p')
            n = len(re.sub(r'\s+', '', el.get_text()))
            if len(ps) >= 2 and n > 220:
                sc = len(ps) * 40 + min(n, 6000)
                if sc > score:
                    score, best = sc, el
        body = best
    if not body:
        return None
    title = clean_title('', soup)
    blocks = []
    for el in body.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li']):
        t = re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip()
        if len(t) < 2:
            continue
        if re.match(r'^(相关链接|责任编辑|扫一扫|分享到|版权所有|网站地图|打印本页|关闭窗口|上一篇|下一篇)', t):
            continue
        is_h = (el.name in ('h1', 'h2', 'h3', 'h4')
                or re.match(r'^第[一二三四五六七八九十百零]+条', t)
                or re.match(r'^第[一二三四五六七八九十百]+[章节]', t))
        blocks.append({'t': 'h' if is_h else 'p', 'x': t})
    chars = sum(len(b['x']) for b in blocks)
    if chars < 90 or len(blocks) < 1:
        return None
    if not is_law_title(title) and is_law_title(link_title):
        title = link_title
    return {'title': title, 'date': find_date(html, soup, url), 'blocks': blocks}


def extract_pdf(url, link_title=''):
    try:
        import fitz
        import urllib.request as ur
        req = ur.Request(url, headers=UA)
        raw = ur.urlopen(req, timeout=18).read()
        doc = fitz.open(stream=raw, filetype='pdf')
        blocks = []
        for page in doc:
            for line in page.get_text('text').splitlines():
                t = re.sub(r'\s+', ' ', line).strip()
                if len(t) >= 2:
                    is_h = bool(re.match(r'^第[一二三四五六七八九十百零]+条', t) or re.match(r'^第[一二三四五六七八九十百]+[章节]', t))
                    blocks.append({'t': 'h' if is_h else 'p', 'x': t})
        doc.close()
        chars = sum(len(b['x']) for b in blocks)
        if chars < 90:
            return None
        return {'title': link_title, 'date': date_from_url(url), 'blocks': blocks}
    except Exception:
        return None


def discover(html, base):
    soup = BeautifulSoup(html, 'html.parser')
    u0 = urlparse(base)
    out, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = a['href'].strip()
        if re.match(r'^(javascript|mailto|tel|#)', href, re.I):
            continue
        u = urljoin(base, href).split('#')[0]
        p = urlparse(u)
        if p.hostname != u0.hostname or p.path in ('/', '/index.html', '/index.shtml', '/index.htm'):
            continue
        if re.search(r'/(index|list|lists|channel|columns?|category)(_\d+)?\.(html?|shtml|jsp|php|aspx?)$', p.path, re.I):
            continue
        t = re.sub(r'\s+', ' ', a.get_text(' ', strip=True)).strip()
        if not is_law_title(t):
            continue
        if u in seen:
            continue
        seen.add(u)
        out.append({'title': t, 'url': u})
    # 浙江人大等站点把列表数据内联为 JS 对象 text:"...", url:"..."
    u0 = urlparse(base)
    for t, ru in re.findall(r'text:\s*"([^"]+)"[\s\S]{0,140}?url:\s*"([^"]+)"', html):
        t = re.sub(r'\s+', ' ', t).strip()
        if not is_law_title(t):
            continue
        u = urljoin(base, ru).split('#')[0]
        if urlparse(u).hostname != u0.hostname or u in seen:
            continue
        seen.add(u)
        out.append({'title': t, 'url': u})
    return out


def fetch_one(src):
    name, level, mx = src['name'], src.get('level', '地方性法规'), int(src.get('max', 8))
    urls = src.get('urls') or ([src['url']] if src.get('url') else [])
    links, seen, errs = [], set(), []
    for u in urls:
        try:
            links.extend(discover(get(u), u))
        except Exception as e:
            errs.append(f'{u}: {str(e)[:50]}')
    # 去重并按站点来源优先排序
    dedup, found = [], set()
    for l in links:
        if l['url'] not in found:
            found.add(l['url'])
            dedup.append(l)
    items = []
    for l in dedup[:mx * 3]:
        if len(items) >= mx:
            break
        h = hashlib.md5(l['url'].encode()).hexdigest()[:12]
        try:
            pdfu = None
            if re.search(r'\.pdf($|\?)', l['url'], re.I):
                pdfu = l['url']
            elif 'viewer.html' in l['url'] and 'file=' in l['url']:
                from urllib.parse import unquote, parse_qs
                pdfu = urljoin(l['url'], unquote(parse_qs(urlparse(l['url']).query).get('file', [''])[0]))
            if pdfu:
                d = extract_pdf(pdfu, l['title'])
            else:
                d = extract_body(get(l['url']), l['url'], l['title'])
            if not d or not is_law_title(d['title']):
                continue
            items.append({
                'title': d['title'], 'date': d['date'] or '', 'source': name, 'url': l['url'],
                'level': level, 'key': 'CUSTOM/' + re.sub(r'\W+', '', name) + '/' + h,
                'blocks': d['blocks']
            })
        except Exception as e:
            errs.append(f'{l["title"][:20]}: {str(e)[:40]}')
    return name, items, len(dedup), errs


def main():
    conf = json.loads(io.open(CONF, encoding='utf-8').read())
    sources = conf.get('sources', [])
    all_items, status = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for name, items, nlinks, errs in ex.map(fetch_one, sources):
            all_items.extend(items)
            status.append({'name': name, 'links': nlinks, 'ok': len(items), 'errors': errs[:3]})
            print(f'{name:10s} | 候选 {nlinks:3d} | 入库 {len(items):2d}' + (f' | 异常 {errs[0][:60]}' if errs and not items else ''))
    # 与上次结果累积合并（站点临时 502 时不丢失已入库法规）
    prev = []
    if os.path.exists(OUT):
        try:
            prev = json.loads(io.open(OUT, encoding='utf-8').read()).get('items', [])
        except Exception:
            prev = []
    # 校准历史累积数据中的非法/缺失日期（如山东 meta 年-日-月错位、PDF 附件空日期）
    fixed = 0
    for x in prev:
        old = x.get('date') or ''
        new = norm_date(old) or date_from_url(x.get('url', ''))
        if new != old:
            x['date'] = new
            fixed += 1
    if fixed:
        print(f'校准历史日期: {fixed} 条')
    merged = {x['key']: x for x in prev}
    for x in all_items:
        merged[x['key']] = x
    # 按标题去重
    seen, uniq = set(), []
    for x in sorted(merged.values(), key=lambda a: (a.get('date') or '', a.get('title') or ''), reverse=True):
        k = re.sub(r'\s+', '', x['title'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    out = {'generated': datetime.datetime.now().strftime('%Y-%m-%d'), 'count': len(uniq), 'items': uniq}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False))
    io.open(STATUS_OUT, 'w', encoding='utf-8').write(json.dumps(status, ensure_ascii=False, indent=2))
    ok_sites = sum(1 for s in status if s['ok'] > 0)
    print(f'完成：{ok_sites}/{len(sources)} 站成功，共 {len(uniq)} 部地方性法规，{os.path.getsize(OUT)} bytes')


if __name__ == '__main__':
    main()
