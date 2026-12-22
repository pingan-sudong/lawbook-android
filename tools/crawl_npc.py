# -*- coding: utf-8 -*-
"""全国人大默认数据源：中国人大网「权威发布」直采（HTML 全文 + PDF 附件），与主库去重"""
import sys, io, re, os, json, html, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from pdf_attachment import find_pdf_links, pdf_to_lines, lines_to_blocks, get_bytes

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
BASE = 'http://www.npc.gov.cn/npc/c2/c12435/'
LIST = BASE + 'index.html'

def get_text(url):
    return get_bytes(url).decode('utf-8', 'replace')

def parse_list(page_html, base_url):
    out = []
    for m in re.finditer(r'<li>\s*<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>\s*<span>(20\d\d-\d\d-\d\d)</span>', page_html, re.S | re.I):
        href = html.unescape(m.group(1))
        title = re.sub(r'<[^>]+>', '', html.unescape(m.group(2))).strip()
        date = m.group(3)
        url = urllib.parse.urljoin(base_url, href)
        out.append({'title': title, 'date': date, 'url': url})
    return out

def is_law(title):
    """只要正式法律/决定/解释/修改决定/主席令，排除草案说明、审议报告、工作报告等"""
    if re.search(r'(草案|修改情况的汇报|审议结果的报告|修改意见的报告|说明|报告|建议|名单|任免|讲话|答记者问|意见|协定|条约)$', title):
        return False
    if re.match(r'^中华人民共和国主席令', title):
        return True
    if title.startswith('中华人民共和国'):
        return True
    if re.match(r'^全国人民代表大会(常务委员会)?关于', title) and re.search(r'(决定|解释|修改|批准)$', title):
        return True
    if re.match(r'^.{2,40}法$', title) and '草案' not in title:
        return True
    return False

def category_of(title):
    if title.startswith('中华人民共和国主席令'):
        return '法律'
    return '法律'

def extract_html_blocks(page):
    m = re.search(r'id=["\']Zoom["\'][^>]*>(.*)', page, re.S | re.I)
    body = m.group(1) if m else page
    # 截断到正文之后
    for stop in ['相关链接', '责任编辑', '扫一扫在手机打开当前页']:
        i = body.find(stop)
        if i > 1000:
            body = body[:i]
    body = re.sub(r'<script[^>]*>.*?</script>', '', body, flags=re.S | re.I)
    body = re.sub(r'<style[^>]*>.*?</style>', '', body, flags=re.S | re.I)
    body = re.sub(r'<br\s*/?>', '\n', body, flags=re.I)
    body = re.sub(r'</(p|div|h[1-6]|tr|li)>', '\n', body, flags=re.I)
    body = re.sub(r'<[^>]+>', '', body)
    body = html.unescape(body).replace('\u3000', ' ').replace('\xa0', ' ')
    lines = [re.sub(r'\s+', ' ', l).strip() for l in body.split('\n')]
    lines = [l for l in lines if l and len(l) > 1]
    blocks = []
    for l in lines:
        m2 = re.match(r'^(第[一二三四五六七八九十百零]+条)\s*(.*)$', l)
        if m2:
            blocks.append({'t': 'h', 'x': m2.group(1)})
            if m2.group(2).strip():
                blocks.append({'t': 'p', 'x': m2.group(2).strip()})
        elif re.match(r'^第[一二三四五六七八九十百零]+[章节]', l) or l in ('目录', '公告'):
            blocks.append({'t': 'h', 'x': l})
        else:
            blocks.append({'t': 'p', 'x': l})
    return blocks

def load_existing_titles():
    s = io.open('/workspace/中国法律手册APP/index.html', encoding='utf-8').read()
    m = re.search(r'window\.__DATA_B64="([^"]+)"', s)
    import gzip, base64
    d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
    return set(x[0] for x in d['laws'])

def main(pages=3):
    existing = load_existing_titles()
    items = []
    for p in range(pages):
        u = LIST if p == 0 else BASE + 'index_%d.html' % p
        try:
            ph = get_text(u)
        except Exception as e:
            print('列表抓取失败', u, str(e)[:60]); continue
        items.extend(parse_list(ph, u))
    # 去重 URL
    seen, cand = set(), []
    for x in items:
        if x['url'] not in seen and is_law(x['title']):
            seen.add(x['url']); cand.append(x)
    print('列表法律类候选:', len(cand), '已入库标题:', len(existing))
    out = []
    for x in cand:
        title = x['title']
        if title in existing:
            continue
        try:
            page = get_text(x['url'])
            blocks = extract_html_blocks(page)
            pdf_url = ''
            if sum(len(b['x']) for b in blocks) < 200:
                links = find_pdf_links(page, x['url'])
                if links:
                    pdf_url = links[0]
                    blocks = lines_to_blocks(pdf_to_lines(get_bytes(pdf_url)))
            chars = sum(len(b['x']) for b in blocks)
            if chars < 200:
                print('  [跳过-正文过短]', title[:45], chars); continue
            out.append({
                'title': title, 'date': x['date'], 'source': '全国人民代表大会常务委员会',
                'category': category_of(title), 'url': x['url'], 'pdfUrl': pdf_url,
                'blocks': blocks, 'chars': chars,
            })
            print('  [OK]', x['date'], title[:45], '|', len(blocks), '块', chars, '字', 'PDF' if pdf_url else '')
        except Exception as e:
            print('  [失败]', title[:40], str(e)[:70])
    io.open('/tmp/npc_fulltext.json', 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False))
    print('未入库新法抓到:', len(out), '部 -> /tmp/npc_fulltext.json')

if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
