#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自定义数据源「站点结构探测」工具。

硬性流程（添加任何自定义源之前必须执行）：
  1. 探测：python3 tools/probe_site.py --source "<源名称>" 或 --list <列表页URL> / --url <详情页URL>
     抓取真实页面结构，输出正文容器候选、列表链接正则、尾部截断正则与试提取结果。
  2. 写规则：把探测报告推荐的规则登记到 site-rules.json（按域名 + 路径正则独立配置）。
  3. 试提取：运行 python3 tools/probe_site.py --verify <详情页URL> 校验首条/末条/条文数/无新闻夹杂。
  4. 入库：只有规则登记且校验通过后，才把源加入 custom-sources.json 参与每日抓取。

未登记 site-rules.json 规则的站点，custom_sources.py 会直接拒绝提取（不回退通用模板）。
"""
import argparse
import io
import json
import os
import re
import sys
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_sources as cs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBE_DIR = os.path.join(ROOT, 'tools', 'site-probes')
RULES_PATH = os.path.join(ROOT, 'site-rules.json')

NOISE_HINT = re.compile(
    r'新闻|解读|答记者问|相关链接|责任编辑|分享到|扫一扫|打印本页|上一篇|下一篇|'
    r'当前位置|网站地图|版权所有|友情链接|主办单位|一图读懂|征求意见|直播|视频|图片'
)
TAIL_MARK = re.compile(
    r'^(?:相关解读|政策解读|法规解读|解读[：:]|附[：:]|附件[：:]|'
    r'.*答记者问|.*负责人就《.+》|.*发布《.+》|相关链接|延伸阅读)'
)


def clean_text(el):
    return re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip()


def stable_selector(el, soup):
    """生成能唯一定位该元素的 CSS 选择器（优先 #id，其次 tag.class1.class2，再父级路径）。"""
    if el.get('id'):
        sel = '%s#%s' % (el.name, el['id'])
        try:
            hit = soup.select_one(sel)
            if hit is el:
                return sel
        except Exception:
            pass
    classes = [c for c in (el.get('class') or []) if re.match(r'^[A-Za-z_][\w\-]*$', c)]
    if classes:
        sel = el.name + ''.join('.' + c for c in classes[:3])
        try:
            hit = soup.select_one(sel)
            if hit is el:
                return sel
        except Exception:
            pass
    # 逐级向上拼接路径，避开动态 class
    parts = []
    cur = el
    for _ in range(5):
        if cur is None or cur.name in ('[document]', 'html', 'body'):
            break
        if cur.get('id'):
            parts.insert(0, '%s#%s' % (cur.name, cur['id']))
            break
        cs_ = [c for c in (cur.get('class') or []) if re.match(r'^[A-Za-z_][\w\-]*$', c)]
        idx = cur.parent and sum(1 for s in cur.parent.find_all(cur.name, recursive=False) if s is cur)
        seg = cur.name + ('.' + cs_[0] if cs_ else '')
        if idx and idx > 1:
            seg += ':nth-of-type(%d)' % idx
        parts.insert(0, seg)
        cur = cur.parent
    sel = ' > '.join(parts)
    try:
        hit = soup.select_one(sel)
        if hit is el:
            return sel
    except Exception:
        pass
    return ''


def analyze_containers(html):
    """遍历 DOM，按条文密度、正文长度、噪声命中给所有候选容器打分。"""
    soup = BeautifulSoup(html, 'html.parser')
    cands = []
    for el in soup.find_all(['div', 'section', 'article', 'main', 'td']):
        txt = clean_text(el)
        n = len(re.sub(r'\s+', '', txt))
        if n < 160:
            continue
        lines = [re.sub(r'\s+', ' ', x.get_text(' ', strip=True)).strip()
                 for x in el.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li'])]
        lines = [x for x in lines if len(x) >= 2]
        arts = sum(1 for x in lines if cs.ART_RE.match(x))
        chaps = sum(1 for x in lines if cs.CHAP_RE.match(x))
        # 噪声只按首尾若干段统计：正文里出现「新闻/解读」等合法词不应误伤，
        # 真正的新闻头、侧栏、分享条集中在容器首尾。
        edge = ' '.join(lines[:3] + lines[-3:])
        noise = len(NOISE_HINT.findall(edge))
        chrome = len(re.findall(r'来源[:：]|时间[:：]|\[收藏\]|\[打印\]|打印本页|返回顶部|当前位置', edge))
        sel = stable_selector(el, soup)
        if not sel:
            continue
        # 精确容器加分：#id 或语义化正文 class；首尾噪声/网页外壳强惩罚
        semantic = bool(re.search(r'#\w+|endtext|article|zhengwen|zw|content|text|wenben|news-detail', sel, re.I))
        score = arts * 100 + chaps * 20 + min(n, 12000) / 80.0 - noise * 280 - chrome * 220 + (60 if semantic else 0)
        if arts < 2:
            continue
        cands.append({
            'selector': sel,
            'tag': el.name,
            'id': el.get('id') or '',
            'classes': ' '.join(el.get('class') or []),
            'textLen': n,
            'articles': arts,
            'chapters': chaps,
            'noiseHits': noise + chrome,
            'score': round(score, 1),
            'paragraphs': len(lines),
            'firstLines': [x[:160] for x in lines[:3]],
            'lastLines': [x[:160] for x in lines[-3:]],
        })
    # 去掉被更高分容器完全包含的冗余父容器（保留更精确的正文容器）
    # 只合并文本几乎完全一致的等价容器；近似容器全部保留，便于人工比对选最干净的正文节点
    cands.sort(key=lambda x: (-x['score'], x['noiseHits'], x['textLen']))
    kept = []
    for c in cands:
        if any(c['selector'] != k['selector'] and abs(c['textLen'] - k['textLen']) <= max(20, k['textLen'] * 0.005)
               and c['articles'] == k['articles'] for k in kept):
            continue
        kept.append(c)
        if len(kept) >= 8:
            break
    return soup, kept


def analyze_excludes(soup, body):
    """从正文容器内部检测明显的侧栏/分享/相关新闻元素，生成安全的排除选择器。"""
    out = []
    for el in body.find_all(['div', 'section', 'aside', 'ul']):
        txt = clean_text(el)
        if len(txt) > 600:
            continue
        if re.search(r'分享|扫一扫|责任编辑|相关(新闻|链接|解读)|上一篇|下一篇|版权所有', txt):
            sel = stable_selector(el, soup)
            short = sel.split(' > ')[-1]
            # 只接受带 #id 或 .class 的选择器，且在正文容器内命中不超过 3 个，避免误删正文
            if not re.search(r'[#.]', short) or short in out or len(short) >= 90:
                continue
            try:
                if len(body.select(short)) > 3:
                    continue
            except Exception:
                continue
            out.append(short)
    return out[:6]


def analyze_tail(blocks):
    """检测正文之后是否附解读/答记者问，生成尾部截断正则。"""
    first_art = next((i for i, b in enumerate(blocks) if cs.ART_RE.match(b['x'].strip())), -1)
    if first_art < 0:
        return None, False
    for i in range(first_art + 1, len(blocks)):
        t = blocks[i]['x'].strip()
        if TAIL_MARK.match(t) and len(t) <= 80:
            m = re.match(r'^(相关解读|政策解读|法规解读|解读|附|附件|相关链接|延伸阅读)', t)
            if m:
                return '^(?:%s)[：:]' % re.escape(m.group(1)), False
            return '^(?:附[：:]|附件[：:]|.*答记者问|.*负责人就《)', False
    # 末条施行条款之后再出现长段文字，多为解读
    last_eff = [i for i in range(first_art, len(blocks)) if cs.FINAL_ART.search(blocks[i]['x'])]
    if last_eff and len(blocks) - last_eff[-1] > 6:
        return None, True
    return None, False


def analyze_list(html, base):
    """分析列表页链接结构，给出该站链接路径正则与命中情况。"""
    soup = BeautifulSoup(html, 'html.parser')
    u0 = urlparse(base)
    paths, samples, law_links = [], [], []
    for a in soup.find_all('a', href=True):
        href = a['href'].strip()
        if re.match(r'^(javascript|mailto|tel|#)', href, re.I):
            continue
        u = urljoin(base, href).split('#')[0]
        p = urlparse(u)
        if p.hostname != u0.hostname:
            continue
        raw_t = re.sub(r'\s+', ' ', a.get_text(' ', strip=True)).strip()
        paths.append(p.path)
        norm = re.sub(r'/\d{4,}/', '/YYYY/', p.path)
        norm = re.sub(r'/\d+(?=[._/])', '/N', norm)
        norm = re.sub(r'[A-Za-z0-9]{16,}', 'HASH', norm)
        if cs.is_law_title(raw_t) or cs.clean_law_title(raw_t):
            law_links.append({'title': cs.clean_law_title(raw_t), 'url': u, 'pathPattern': norm})
            if len(samples) < 5:
                samples.append({'rawTitle': raw_t, 'title': cs.clean_law_title(raw_t), 'url': u})
    # 统计最常见的目录前缀，作为列表链接正则
    prefixes = {}
    for p in paths:
        parts = [x for x in p.split('/') if x]
        key = '/' + '/'.join(parts[:2]) + '/' if len(parts) >= 2 else '/'
        prefixes[key] = prefixes.get(key, 0) + 1
    top = sorted(prefixes.items(), key=lambda x: -x[1])[:5]
    # 推断正文详情页路径正则
    link_re = ''
    if law_links:
        ext = re.search(r'\.(pdf|html?|shtml|jsp|aspx?|json)($|\?)', law_links[0]['url'], re.I)
        if ext:
            link_re = r'\.' + ext.group(1).lower() + r'($|\?)'
    return {
        'totalLinks': len(paths),
        'lawLikeLinks': len(law_links),
        'topPathPrefixes': [{'prefix': k, 'count': v} for k, v in top],
        'suggestedListLinkRe': link_re,
        'samples': samples,
    }


def probe_detail(url, html=None):
    """探测单个详情页，返回结构分析与推荐规则。"""
    p = urlparse(url)
    host = (p.hostname or '').lower()
    is_pdf = bool(re.search(r'\.pdf($|\?)', url, re.I)) or 'viewer.html' in url
    is_json = url.lower().endswith('.json') or '/jpaas-publish-server/' in url
    rep = {
        'host': host, 'path': p.path, 'url': url,
        'pageType': 'pdf' if is_pdf else ('json' if is_json else 'html'),
        'containers': [], 'rule': None, 'verify': None,
    }
    if is_pdf:
        rep['rule'] = {'host': host, 'pathRe': r'\.pdf($|\?)', 'type': 'pdf',
                       'selectors': [], 'excludes': [], 'tailCut': None, 'finalArticleCut': False}
        rep['verify'] = {'ok': True,
                         'note': 'PDF 附件型站点，由 extract_pdf 直接取文字层；请确认 PDF 为文字版而非扫描图片'}
        return rep
    if is_json:
        rep['rule'] = {'host': host, 'pathRe': '', 'type': 'json',
                       'selectors': [], 'excludes': [], 'tailCut': None, 'finalArticleCut': False}
        rep['verify'] = {'note': 'JSON 接口型站点，需在 custom_sources.py 中按接口字段定制解析'}
        return rep
    html = html if html is not None else cs.get(url)
    soup, cands = analyze_containers(html)
    rep['containers'] = cands
    rep['title'] = cs.clean_title('', soup)
    rep['date'] = cs.find_date(html, soup, url)
    if not cands:
        rep['verify'] = {'ok': False, 'reason': '未找到含 >=2 条「第X条」的正文容器，请检查页面是否动态渲染或需定制解析'}
        return rep
    best = cands[0]
    body = soup.select_one(best['selector'])
    excludes = analyze_excludes(soup, body)
    for sel in excludes:
        try:
            for bad in body.select(sel):
                bad.decompose()
        except Exception:
            pass
    blocks = []
    for el in body.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li']):
        t = clean_text(el)
        if len(t) < 2:
            continue
        is_h = (el.name in ('h1', 'h2', 'h3', 'h4') or cs.ART_RE.match(t) or cs.CHAP_RE.match(t))
        blocks.append({'t': 'h' if is_h else 'p', 'x': t})
    tail_cut, final_cut = analyze_tail(blocks)
    trimmed = cs.trim_body_blocks(blocks,
                                  re.compile(tail_cut) if tail_cut else None,
                                  final_cut)
    arts = sum(1 for b in trimmed if cs.ART_RE.match(b['x'].strip()))
    chars = sum(len(b['x']) for b in trimmed)
    rep['rule'] = {
        'host': host, 'pathRe': '', 'type': 'html',
        'selectors': [c['selector'] for c in cands[:3]],
        'excludes': excludes,
        'tailCut': tail_cut,
        'finalArticleCut': final_cut,
    }
    # 用推荐规则试提取，确认条文数与前后无新闻夹杂
    verify = {
        'ok': arts >= 3 and chars >= 400,
        'articles': arts, 'chars': chars, 'blocks': len(trimmed),
        'firstLine': trimmed[0]['x'][:90] if trimmed else '',
        'lastLine': trimmed[-1]['x'][:90] if trimmed else '',
        'tailCut': tail_cut, 'finalArticleCut': final_cut,
    }
    if verify['ok']:
        qok, qwhy = cs.quality_gate(rep['title'] or '', trimmed, 'law_fulltext', url,
                                    date=rep['date'] or '', level='地方性法规', source='probe')
        verify['qualityGate'] = bool(qok)
        verify['qualityReason'] = qwhy
    else:
        verify['reason'] = '条文数不足或正文过短，不能作为法规全文入库'
    rep['verify'] = verify
    return rep


def run_probe(args):
    detail_urls, list_urls = [], []
    if args.source:
        conf = json.loads(io.open(os.path.join(ROOT, 'custom-sources.json'), encoding='utf-8').read())
        src = next((s for s in conf.get('sources', []) if s['name'] == args.source), None)
        if not src:
            raise SystemExit('custom-sources.json 中未找到源：%s' % args.source)
        list_urls = src.get('urls') or ([src['url']] if src.get('url') else [])
        print('源：%s | 层级：%s | 列表页：%s' % (src['name'], src.get('level', ''), ', '.join(list_urls)))
        # 优先用该源已确认入库的法规详情页做结构探测，避免列表页第一条是新闻通稿
        delta_path = os.path.join(ROOT, 'web', 'custom-delta.json')
        if os.path.exists(delta_path):
            src_host = (urlparse(list_urls[0]).hostname or '') if list_urls else ''
            items = json.loads(io.open(delta_path, encoding='utf-8').read()).get('items', [])
            known = [x['url'] for x in items
                     if x.get('source') == args.source and x.get('url')
                     and (not src_host or urlparse(x['url']).hostname == src_host)]
            if known:
                detail_urls.append(known[0])
    for u in args.list or []:
        list_urls.append(u)
    for u in args.url or []:
        detail_urls.append(u)

    list_info = []
    for lu in list_urls:
        try:
            html = cs.get(lu)
            li = analyze_list(html, lu)
            if li['lawLikeLinks']:
                li['listUrl'] = lu
                list_info.append(li)
                if not detail_urls and li['samples']:
                    detail_urls.append(li['samples'][0]['url'])
        except Exception as e:
            print('列表页抓取失败 %s: %s' % (lu, str(e)[:80]))

    reports = []
    for du in detail_urls[:3]:
        try:
            reports.append(probe_detail(du))
        except Exception as e:
            print('详情页探测失败 %s: %s' % (du, str(e)[:80]))

    host = (urlparse((detail_urls or list_urls or ['unknown'])[0]).hostname or 'unknown').lower()
    report = {
        'host': host, 'generated': cs.datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
        'listUrls': list_urls, 'detailUrls': detail_urls,
        'listStructure': list_info, 'details': reports,
        'recommendedRule': reports[0]['rule'] if reports else None,
    }
    # 列表页链接正则仅在详情页类型一致时补进推荐规则（PDF 型站点列表页多为 .htm 新闻入口，不能据此过滤 PDF）
    if report['recommendedRule'] and list_info and list_info[0].get('suggestedListLinkRe'):
        lre = list_info[0]['suggestedListLinkRe']
        rtype = report['recommendedRule'].get('type')
        if rtype == 'pdf':
            report['recommendedRule']['listLinkRe'] = r'\.(pdf|htm|html)($|\?)'
        elif rtype == 'html':
            report['recommendedRule']['listLinkRe'] = lre
    out = args.out or os.path.join(PROBE_DIR, host + '.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, 'w', encoding='utf-8').write(json.dumps(report, ensure_ascii=False, indent=2))

    print('\n=== 站点结构探测报告：%s ===' % host)
    for li in list_info:
        print('列表页：%s | 链接 %d，疑似法规 %d，路径前缀 %s' % (
            li.get('listUrl', ''), li['totalLinks'], li['lawLikeLinks'],
            ', '.join('%s(%d)' % (p['prefix'], p['count']) for p in li['topPathPrefixes'][:3])))
        for s in li['samples'][:3]:
            print('  样例：%s -> %s' % (s['title'][:48], s['url']))
    for d in reports:
        print('\n详情页：%s | 类型 %s | 标题 %s' % (d['url'], d['pageType'], d.get('title', '')[:60]))
        for c in d['containers'][:6]:
            print('  容器 %-42s 条文 %3d 字 %6d 噪声 %2d 得分 %7.1f' % (
                c['selector'][:42], c['articles'], c['textLen'], c['noiseHits'], c['score']))
            if c['firstLines']:
                print('      首段：%s' % c['firstLines'][0][:80])
            if c['lastLines']:
                print('      末段：%s' % c['lastLines'][-1][:80])
        if d.get('verify'):
            v = d['verify']
            print('  试提取：%s | 条文 %s | 字数 %s | 尾部截断 %s | 末条截断 %s' % (
                '通过' if v.get('ok') else '未通过', v.get('articles'), v.get('chars'),
                v.get('tailCut'), v.get('finalArticleCut')))
            if v.get('firstLine'):
                print('    首段：%s' % v['firstLine'])
            if v.get('lastLine'):
                print('    末段：%s' % v['lastLine'])
    print('\n推荐规则（登记到 site-rules.json 的 rules 数组）：')
    print(json.dumps(report['recommendedRule'], ensure_ascii=False, indent=2))
    print('\n报告已保存：%s' % out)
    return report


def verify_rule(url, rule):
    """用已登记的规则验证详情页提取结果。"""
    d = probe_detail(url)
    sel = (rule.get('selectors') or [])
    body_sel = None
    html = cs.get(url)
    soup = BeautifulSoup(html, 'html.parser')
    for s in sel:
        try:
            el = soup.select_one(s)
            if el and len(re.sub(r'\s+', '', el.get_text())) > 220:
                body_sel = s
                break
        except Exception:
            pass
    print('规则命中容器：%s' % body_sel)
    print('探测推荐容器：%s' % ((d['containers'] or [{}])[0].get('selector', '无')))
    print('试提取：%s' % json.dumps(d.get('verify'), ensure_ascii=False))
    return bool(body_sel and d.get('verify', {}).get('ok'))


def main():
    ap = argparse.ArgumentParser(description='自定义数据源站点结构探测与规则校验')
    ap.add_argument('--source', help='custom-sources.json 中的源名称')
    ap.add_argument('--list', action='append', help='列表页 URL，可多次')
    ap.add_argument('--url', action='append', help='详情页 URL，可多次')
    ap.add_argument('--verify', help='用 site-rules.json 中已登记规则校验某个详情页 URL')
    ap.add_argument('--out', help='报告输出路径')
    args = ap.parse_args()
    if args.verify:
        rules = json.loads(io.open(RULES_PATH, encoding='utf-8').read())['rules']
        host = (urlparse(args.verify).hostname or '').lower()
        rule = next((r for r in rules if host == r['host'] or host.endswith('.' + r['host'])), None)
        if not rule:
            raise SystemExit('site-rules.json 未登记该站规则：%s（请先运行探测）' % host)
        ok = verify_rule(args.verify, rule)
        raise SystemExit(0 if ok else 1)
    if not (args.source or args.list or args.url):
        ap.error('请提供 --source / --list / --url 之一')
    run_probe(args)


if __name__ == '__main__':
    main()
