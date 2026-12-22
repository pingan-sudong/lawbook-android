# -*- coding: utf-8 -*-
"""通用：从官方公告页自动发现 PDF 附件 -> 下载 -> 清洗 -> 生成 APP blocks 全文包

用法：
  python3 pdf_attachment.py <公告页URL或PDF直链> <标题> <日期> <来源> <分类> <输出json>
"""
import sys, io, re, os, json, html, urllib.request, urllib.parse
import pymupdf

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}

def get_bytes(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()

def find_pdf_links(page_html, base_url):
    """从公告页中发现 PDF 附件链接（含相对路径、转义、JS 拼接）"""
    out, seen = [], set()
    # <a href="...pdf">
    for m in re.finditer(r'href\s*=\s*["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', page_html, re.I):
        u = urllib.parse.urljoin(base_url, html.unescape(m.group(1)))
        if u not in seen:
            seen.add(u); out.append(u)
    # 裸 URL / JS 字符串中的 pdf
    for m in re.finditer(r'https?://[^\s"\'<>\\)]+\.pdf(?:\?[^\s"\'<>\\)]*)?', page_html, re.I):
        u = html.unescape(m.group(0))
        if u not in seen:
            seen.add(u); out.append(u)
    # 相对路径出现在 JS / 附件脚本中
    for m in re.finditer(r'["\']([^"\']*?/[^"\']*?\.pdf(?:\?[^"\']*)?)["\']', page_html, re.I):
        u = urllib.parse.urljoin(base_url, html.unescape(m.group(1)))
        if u not in seen:
            seen.add(u); out.append(u)
    return out

FW_NUM = str.maketrans('０１２３４５６７８９', '0123456789')

def norm_text(s):
    s = s.replace('«', '《').replace('»', '》')
    s = s.replace('〈', '《').replace('〉', '》')
    s = s.translate(FW_NUM)
    s = s.replace('‐', '-').replace('‑', '-').replace('–', '-').replace('—', '-')
    s = s.replace('　', ' ').replace('\xa0', ' ')
    # PDF 常见字体映射问题：中文语境下的半角标点还原为中文标点
    s = re.sub(r'(?<=[\u4e00-\u9fff])\.(?=\s|$|\d)', '。', s)
    s = re.sub(r'(?<=[\u4e00-\u9fff]),', '，', s)
    s = re.sub(r'(?<=[\u4e00-\u9fff]);', '；', s)
    s = re.sub(r'(?<=[\u4e00-\u9fff]):', '：', s)
    s = re.sub(r'(?<=[\u4e00-\u9fff])\((?=[\u4e00-\u9fff一二三四五六七八九十])', '（', s)
    s = re.sub(r'(?<=[\u4e00-\u9fff])\)(?=\s|[（(]|$)', '）', s)
    # 去掉汉字之间的排版空格（如 "总　则"、"公　　告"）
    s = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', s)
    s = re.sub(r'[ \t]+', ' ', s)
    return s.strip()

def pdf_to_lines(pdf_bytes):
    """提取 PDF 文本，剔除页码行，返回干净行列表"""
    doc = pymupdf.open(stream=pdf_bytes, filetype='pdf')
    raw = []
    for page in doc:
        txt = page.get_text('text')
        for line in txt.split('\n'):
            line = norm_text(line)
            if not line:
                continue
            # 页码行：如 "- 1 -"、"— 1 —"、"- 12 -"
            if re.fullmatch(r'[-—–]\s*\d+\s*[-—–]', line):
                continue
            if re.fullmatch(r'\d{1,3}', line):
                continue
            raw.append(line)
    return raw

HEAD_RE = re.compile(r'^(第[一二三四五六七八九十百零]+[章节编]|第[一二三四五六七八九十百零]+条)')
ITEM_RE = re.compile(r'^[（(][一二三四五六七八九十百零\d]+[)）]')
TITLE_RE = re.compile(r'^(中华人民共和国.+?法|.{2,40}条例|.{2,40}规定|.{2,40}办法|.{2,40}解释)$')

def lines_to_blocks(lines):
    """把 PDF 中的排版断行合并为语义段落，并识别条/章/节标题"""
    merged, prev_head = [], False
    for ln in lines:
        is_head = bool(HEAD_RE.match(ln)) or bool(ITEM_RE.match(ln)) or \
                  ln in ('目录', '公告') or \
                  (len(ln) < 45 and TITLE_RE.match(ln) and '《' not in ln and '关于' not in ln)
        prev = merged[-1] if merged else ''
        prev_end = prev and re.search(r'[。；：]$', prev)
        if is_head or prev_end or prev_head or not merged:
            merged.append(ln)
        else:
            merged[-1] = merged[-1] + ln
        prev_head = is_head
    # 过长段落按句号再切分，避免单块过大
    split = []
    for s in merged:
        if len(s) > 1200:
            parts = re.split(r'(?<=。)', s)
            buf = ''
            for p in parts:
                if len(buf) + len(p) > 900 and buf:
                    split.append(buf); buf = p
                else:
                    buf += p
            if buf: split.append(buf)
        else:
            split.append(s)
    blocks = []
    for s in split:
        s = re.sub(r'\s+', ' ', s).strip()
        if len(s) < 2:
            continue
        m = HEAD_RE.match(s)
        if m:
            head = m.group(1)
            rest = s[m.end():].strip()
            if re.match(r'^第[一二三四五六七八九十百零]+[章节]', head):
                blocks.append({'t': 'h', 'x': s})
            else:
                blocks.append({'t': 'h', 'x': head})
                if rest:
                    blocks.append({'t': 'p', 'x': rest})
        elif s in ('目录', '公告'):
            blocks.append({'t': 'h', 'x': s})
        else:
            blocks.append({'t': 'p', 'x': s})
    return blocks

def run(url, title, date, source, category, out_path):
    if url.lower().split('?')[0].endswith('.pdf'):
        pdf_url = url
        page_url = ''
    else:
        page = get_bytes(url).decode('utf-8', 'replace')
        links = find_pdf_links(page, url)
        if not links:
            raise RuntimeError('页面中未发现 PDF 附件链接')
        pdf_url = links[0]
        page_url = url
        print('发现 PDF 附件:', pdf_url)
    data = get_bytes(pdf_url)
    lines = pdf_to_lines(data)
    blocks = lines_to_blocks(lines)
    chars = sum(len(b['x']) for b in blocks)
    item = {
        'title': title, 'date': date, 'source': source, 'category': category,
        'url': page_url or pdf_url, 'pdfUrl': pdf_url, 'blocks': blocks,
        'chars': chars, 'pages': len(pymupdf.open(stream=data, filetype='pdf'))
    }
    io.open(out_path, 'w', encoding='utf-8').write(json.dumps([item], ensure_ascii=False))
    print('解析完成: %d 块 / %d 字 / %d 页 -> %s' % (len(blocks), chars, item['pages'], out_path))
    print('前 5 块:', json.dumps(blocks[:5], ensure_ascii=False))
    return item

if __name__ == '__main__':
    run(*sys.argv[1:7])
