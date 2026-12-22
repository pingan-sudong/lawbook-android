# -*- coding: utf-8 -*-
"""抓取最高法/国务院官网未入库法规全文，生成 blocks 增量包"""
import io, re, json, html, urllib.request, gzip, base64

UA = {'User-Agent': 'Mozilla/5.0'}

def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'replace')

def clean_title(raw, source):
    t = html.unescape(raw).strip()
    if source == '最高人民法院':
        # 仅当整条是"XX发布《...》"包装时，取外层书名号内容
        m = re.match(r'^.*?(?:发布|出台|印发)《(.+)》$', t)
        if m:
            t = m.group(1).strip()
            t = t.replace('〈', '《').replace('〉', '》')
    return t

def extract_lines(page, source):
    if source == '最高人民法院':
        m = re.search(r'<div class="txt_txt"[^>]*>(.*)', page, re.S)
        if not m:
            m = re.search(r'<div class="content"[^>]*>(.*)', page, re.S)
        body = m.group(1) if m else page
        # 截断到正文结束的常见标记
        for stop in ['相关链接：', '责任编辑：', '相关文章', '分享到：']:
            i = body.find(stop)
            if i > 2000:
                body = body[:i]
    else:
        m = re.search(r'id="UCAP-CONTENT"[^>]*>(.*?)</div>\s*</div>', page, re.S)
        if not m:
            m = re.search(r'id="UCAP-CONTENT"[^>]*>(.*)', page, re.S)
        body = m.group(1) if m else page
        for stop in ['扫一扫在手机打开当前页', '相关链接', '责任编辑']:
            i = body.find(stop)
            if i > 2000:
                body = body[:i]
    body = re.sub(r'<script[^>]*>.*?</script>', '', body, flags=re.S)
    body = re.sub(r'<style[^>]*>.*?</style>', '', body, flags=re.S)
    body = re.sub(r'<br\s*/?>', '\n', body, flags=re.I)
    body = re.sub(r'</(p|div|h[1-6]|tr|li)>', '\n', body, flags=re.I)
    body = re.sub(r'<[^>]+>', '', body)
    body = html.unescape(body).replace('\u3000', ' ').replace('\xa0', ' ')
    lines = [re.sub(r'\s+', ' ', l).strip() for l in body.split('\n')]
    lines = [l for l in lines if l and len(l) > 1]
    return lines

def to_blocks(lines):
    blocks = []
    for l in lines:
        if l.startswith(('相关链接', '责任编辑', '扫一扫', '分享到')):
            break
        m = re.match(r'^(第[一二三四五六七八九十百零]+条)\s*(.*)$', l)
        if m:
            blocks.append({'t': 'h', 'x': m.group(1)})
            if m.group(2).strip():
                blocks.append({'t': 'p', 'x': m.group(2).strip()})
        elif re.match(r'^第[一二三四五六七八九十百]+章', l) or re.match(r'^第[一二三四五六七八九十百]+节', l):
            blocks.append({'t': 'h', 'x': l})
        elif l in ('最高人民法院', '国务院', '法释', '中华人民共和国国务院令') or \
             re.match(r'^法释〔\d{4}〕\d+号$', l) or \
             re.match(r'^中华人民共和国国务院令$', l) or \
             re.match(r'^第\s*\d+\s*号$', l) or \
             (len(l) < 80 and ('关于' in l and '解释' in l or '条例' in l) and l.startswith('《')):
            blocks.append({'t': 'h', 'x': l})
        else:
            blocks.append({'t': 'p', 'x': l})
    return blocks

def main():
    cand = json.load(open('/tmp/official_candidates.json', encoding='utf-8'))
    # 筛选：最高法全部司法解释 + 国务院行政法规(条例类，排除党内法规)
    picks = []
    for x in cand:
        if x['source'] == '最高人民法院':
            picks.append(x)
        elif x['source'] == '国务院' and '条例' in x['title'] and not x['title'].startswith('中共中央'):
            picks.append(x)
    print('待抓全文条目:', len(picks))
    out = []
    for x in picks:
        title = clean_title(x['title'], x['source'])
        try:
            page = get(x['url'])
            lines = extract_lines(page, x['source'])
            blocks = to_blocks(lines)
            charn = sum(len(b['x']) for b in blocks)
            if charn < 200:
                print('  [跳过-正文过短]', title[:40], charn)
                continue
            item = {
                'title': title,
                'date': x['date'],
                'source': x['source'],
                'category': '司法解释' if x['source'] == '最高人民法院' else '行政法规',
                'url': x['url'],
                'blocks': blocks,
            }
            out.append(item)
            print(f"  [OK] {x['date']} {title[:45]} | {len(blocks)}块 {charn}字")
        except Exception as e:
            print('  [失败]', title[:40], str(e)[:80])
    json.dump(out, io.open('/tmp/official_fulltext.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('成功抓取:', len(out), '部，总字数:', sum(len(b['x']) for it in out for b in it['blocks']))

if __name__ == '__main__':
    main()
