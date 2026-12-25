#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中国法律手册 · WebView 版每日增量更新

从国家法律法规数据库、中国人大网、最高人民法院、最高人民检察院、中国政府网
抓取最新法规公告，与 web/index.html 内置主库去重；发现新法规时抓取正文
（HTML 或 PDF 附件），合并进单文件网页，并输出 web/data/laws.json 与 web/delta.json。

无新增时退出码 0 且不改动任何文件，避免无意义提交。
"""
import os, re, io, sys, json, gzip, base64, html, datetime, email.message, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import crawl_official as co
import crawl_npc as cn
import fetch_official_fulltext as ff
import pdf_attachment as pa
import custom_sources as cs
import embed_custom as ec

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
    # 司法解释常见「……解释（一）/（二）/（三）」命名，先去掉序号再判体裁
    t2 = re.sub(r'[（(][一二三四五六七八九十]+[）)]$', '', t).strip()
    if re.search(r'(法|条例|规定|办法|解释|决定|细则|章程|通则|规程|主席令)$', t2):
        return True
    return False


def beijing_today():
    """按北京时间（UTC+8）计算日期，与办公布日、状态刷新口径一致"""
    tz = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz).strftime('%Y-%m-%d')


def atomic_write(path, content, binary=False):
    """按 Python 官方文件规范：显式 UTF-8、with 关闭、同目录临时文件 + fsync + os.replace 原子替换"""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = path + '.tmp'
    if binary:
        with io.open(tmp, 'wb') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
    else:
        with io.open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, path)


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        m = email.message.Message()
        m['content-type'] = r.headers.get('Content-Type', '')
        enc = m.get_content_charset() or 'utf-8'
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            # 绝不静默 replace 成 U+FFFD 造成乱码入库；无法解码直接抛错
            return raw.decode('utf-8')


def fetch_json(url, timeout=25):
    """按 RFC 8259 把字节流直接交给 json.loads 解码，避免中途转码失真"""
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def load_index():
    s = io.open(INDEX, encoding='utf-8').read()
    d_b64 = re.search(r'window\.__DATA_B64="([^"]+)"', s).group(1)
    ft_b64 = re.search(r'window\.__FT_B64="([^"]+)"', s).group(1)
    data = json.loads(gzip.decompress(base64.b64decode(d_b64)).decode('utf-8'))
    full = json.loads(gzip.decompress(base64.b64decode(ft_b64)).decode('utf-8'))
    return s, data, full, d_b64, ft_b64


def collect_candidates():
    """返回 (候选列表, 成功响应的官方源数量)"""
    items, ok = [], 0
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
            ok += 1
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
            ok += 1
        except Exception as e:
            print('[warn] 人大列表失败:', col, e)

    # 3. 国家法律法规数据库「最新发布」精选
    try:
        agg = fetch_json('https://flk.npc.gov.cn/law-search/index/aggregateData')['data']
        for x in agg.get('xfsd', []):
            add('国家法律法规数据库', x.get('title', ''), x.get('gbrq', ''),
                'https://flk.npc.gov.cn/detail2.html?bbbs=' + urllib.parse.quote(x.get('bbbs', '')),
                x.get('flxz', '') or '法律')
        ok += 1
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
    return out, ok


def trim_official_preamble(blocks):
    """最高法/国务院等页面常把新闻稿与正式文本放同一页，从文号所在段落起截取正式文本。"""
    if not blocks:
        return blocks
    for i, b in enumerate(blocks):
        t = (b.get('x') or '').strip()
        if re.match(r'^(法释〔|中华人民共和国主席令|中华人民共和国国务院令|国务院令第)', t):
            j = i
            while j > 0 and re.match(r'^(最高人民法院|最高人民检察院|国务院|20\d\d年\d+月\d+日)$',
                                     (blocks[j - 1].get('x') or '').strip()):
                j -= 1
            return blocks[j:]
    return blocks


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
                return trim_official_preamble(blocks)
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
                return trim_official_preamble(blocks)
        except Exception as e:
            print('  [warn] 附件 PDF 解析失败:', e)
    # HTML 正文
    try:
        lines = ff.extract_lines(page, item['source'])
        blocks = ff.to_blocks(lines)
        text = ''.join(b['x'] for b in blocks)
        if len(text) > 500 and '第一条' in text:
            return trim_official_preamble(blocks)
    except Exception as e:
        print('  [warn] HTML 正文解析失败:', e)
    return None


def pack(obj):
    return base64.b64encode(gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)).decode('ascii')


def write_gap_info(info):
    """把官方源覆盖情况写进内嵌数据包，供 App 侧判断是否需要用本机 Key 自动兜底。"""
    try:
        p = os.path.join(ROOT, 'web', 'custom-delta.json')
        if os.path.exists(p):
            cd = json.loads(io.open(p, encoding='utf-8').read())
            cd['gapInfo'] = info
            atomic_write(p, json.dumps(cd, ensure_ascii=False))
    except Exception as e:
        print('[warn] 写入 gapInfo 失败:', e)


def main():
    """执行顺序：31省人大/自定义源 → 官方源 → 仅缺口时用元典兜底 → 统一内嵌。
    元典排在最后且严格限量；任何阶段异常相互隔离，绝不影响官方源结果。
    """
    argv = sys.argv[1:]
    no_yuandian = ('--no-yuandian' in argv) or os.environ.get('YUANDIAN_DISABLED') == '1'
    force_yuandian = '--force-yuandian' in argv
    skip_custom = '--skip-custom' in argv
    today = beijing_today()

    # 阶段 1：31 个省级人大官网 + 用户自定义源（官方渠道）
    if not skip_custom:
        try:
            cs.main()
            print('[阶段1] 31省人大/自定义源完成')
        except Exception as e:
            print('[阶段1] 31省人大/自定义源失败，继续官方源：', e)

    # 阶段 2：最高法 / 最高检 / 国务院 / 全国人大 / 国家法律法规数据库
    s, data, full, d_b64, ft_b64 = load_index()
    titles = [a[0] for a in data['laws']]
    state = json.loads(io.open(STATE_OUT, encoding='utf-8').read()) if os.path.exists(STATE_OUT) else {}
    last_date = state.get('lastDate', '2026-12-21')
    known = set(state.get('knownTitles', []))
    norm_set = set(co.norm(t) for t in titles) | set(co.norm(t) for t in known)
    core_set = set(co.core(t) for t in titles) | set(co.core(t) for t in known)
    keys = set(a[6] for a in data['laws'] if len(a) > 6)

    cands, official_ok = collect_candidates()
    print('[阶段2] 官方源候选:', len(cands), '| 成功源:', official_ok, '| 主库:', len(titles), '| 基线:', last_date)
    # 用 >= 基线：同一天发布的多部法规不会因基线已推进到当天而被漏掉（标题去重兜底）
    new = [x for x in cands if x['date'] >= last_date and not co.is_in_db(x['title'], norm_set, core_set)]
    # 按规范化标题去重（跨源同一法规只保留一条）
    seen, uniq = set(), []
    for x in new:
        k = co.norm(x['title'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    new = uniq
    print('        新于基线且未入库:', len(new))

    added, gaps = [], []
    for x in new[:30]:
        key = '增量/' + x['date'] + '/' + co.norm(x['title'])
        if key in keys:
            continue
        print('  +', x['date'], x['source'], x['title'][:50])
        blocks = extract_fulltext(x)
        if not blocks:
            gaps.append({'title': x['title'], 'date': x['date'], 'source': x['source'], 'url': x['url']})
            print('    [缺口] 官方源正文未取到:', x['title'][:45])
            continue
        cat = x['category'] if x['category'] in ('法律', '行政法规', '司法解释', '部门规章', '地方性法规', '司法案例') else '法律'
        # 施行日期与效力按正文判定，不能用公布日期冒充施行日期
        eff = cs.extract_effective(blocks, x['date']) or x['date']
        st = cs.law_status(eff, x['date'], today)
        row = [x['title'], x['date'], eff, cat, st, 1, key, cat, cat]
        data['laws'].append(row)
        keys.add(key)
        norm_set.add(co.norm(x['title']))
        core_set.add(co.core(x['title']))
        full[key] = {'title': x['title'], 'url': x['url'], 'blocks': blocks}
        added.append({'title': x['title'], 'date': x['date'], 'source': x['source'],
                      'category': cat, 'url': x['url'], 'key': key, 'hasFulltext': True,
                      'from': eff, 'status': st})

    if added:
        data['updated'] = today
        data['total'] = len(data['laws'])
        s = s.replace(d_b64, pack(data), 1)
        s = s.replace(ft_b64, pack(full), 1)
        atomic_write(INDEX, s)

        os.makedirs(os.path.dirname(DATA_OUT), exist_ok=True)
        atomic_write(DATA_OUT, json.dumps(added, ensure_ascii=False, indent=2))
        atomic_write(DELTA_OUT, json.dumps({
            'generated': today, 'count': len(added), 'items': added
        }, ensure_ascii=False, indent=2))
        state['lastDate'] = max([last_date] + [x['date'] for x in added])
        state['knownTitles'] = sorted(known | set(x['title'] for x in added))
        atomic_write(STATE_OUT, json.dumps(state, ensure_ascii=False, indent=2))
        print('        已并入', len(added), '部新法规，同步基线', state['lastDate'])
    else:
        print('        官方源无新增法规。')

    # 阶段 3：元典仅作最后兜底——只有官方源确有缺口或全部不可用时才调用
    need_fill = force_yuandian or (official_ok == 0) or (len(gaps) > 0)
    yd_ran, yd_added = False, 0
    if no_yuandian:
        print('[阶段3] 已禁用元典（--no-yuandian）')
    elif not need_fill:
        print(f'[阶段3] 官方源覆盖正常（成功源 {official_ok}，正文缺口 0），跳过元典，零积分消耗')
    else:
        import yuandian
        has_key = bool(os.environ.get('YUANDIAN_API_KEY') or os.path.exists(yuandian.KEY_FILE))
        if not has_key:
            print('[阶段3] 官方源存在缺口但未配置元典 Key，跳过')
        else:
            try:
                print(f'[阶段3] 官方源缺口 {len(gaps)} 条 / 成功源 {official_ok}，启动元典限量兜底')
                rc = yuandian.main('fill')
                yd_ran = True
                st = yuandian.load_circuit()
                yd_added = (json.loads(io.open(yuandian.OUT, encoding='utf-8').read()).get('count', 0)
                            if os.path.exists(yuandian.OUT) else 0)
                print('[阶段3] 元典兜底结束，返回码', rc, '| 熔断状态', st.get('cooldown_until') or '正常')
            except Exception as e:
                print('[阶段3] 元典兜底失败（不影响官方源结果）：', e)

    gap_info = {
        'date': today,
        'officialOk': official_ok,
        'gaps': len(gaps),
        'gapTitles': [g['title'] for g in gaps[:10]],
        'yuandianRan': yd_ran,
        'yuandianAdded': yd_added,
        'needLocalFill': bool((official_ok == 0) or (len(gaps) > 0)),
    }
    write_gap_info(gap_info)
    state['gapInfo'] = gap_info
    atomic_write(STATE_OUT, json.dumps(state, ensure_ascii=False, indent=2))

    # 阶段 3.5：核实新闻中提及的法规（本地/官方包检索 → 元典限量兜底，仅真实条文才入库）
    try:
        import resolve_mentions
        resolve_mentions.main(dry=bool(no_yuandian or yd_ran))
    except Exception as e:
        print('[阶段3.5] 新闻提及法规核实失败（不影响官方源结果）：', e)

    # 阶段 4：统一内嵌省级地方性法规包（含元典兜底补入部分）
    try:
        ec.main()
    except Exception as e:
        print('[阶段4] 内嵌法规包失败：', e)

    # 阶段 4.5：生成在线数据修订层与同步摘要（旧版 App 靠它覆盖/删除本地旧数据）
    try:
        import build_revision
        rev = build_revision.build()
        try:
            import hashlib
            _cp = os.path.join(ROOT, 'web', 'custom-delta.json')
            _cbytes = io.open(_cp, 'rb').read()
            custom_hash = hashlib.md5(_cbytes).hexdigest()[:10]
            _cpack = json.loads(_cbytes.decode('utf-8'))
            _citems = _cpack.get('items', []) or []
            # 数据包指纹：优先取带元典核验标记的条目（旧版内嵌包没有），
            # 使旧版 fetchCustomDeltaFresh 的单一标题校验能挡住旧缓存包、放行新包
            _verified = [x for x in _citems if x.get('yuandianVerified')]
            custom_latest = (
                _verified[0] if _verified else max(_citems, key=lambda x: x.get('date') or '')
            ).get('title', '') if _citems else ''
            custom_count = len(_citems)
        except Exception:
            custom_hash, custom_latest, custom_count = '', '', 0
        sync_meta = {
            'lastDate': state.get('lastDate', ''),
            'gapInfo': gap_info,
            'customHash': custom_hash,
            'customLatest': custom_latest,
            'customCount': custom_count,
            'revision': rev.get('revision', ''),
            'upserts': len(rev.get('upserts', [])),
            'drops': len(rev.get('drops', [])),
            'dedupe': len(rev.get('dedupe', [])),
        }
        os.makedirs(os.path.join(ROOT, 'web', 'data'), exist_ok=True)
        atomic_write(os.path.join(ROOT, 'web', 'data', 'sync.json'),
            json.dumps(sync_meta, ensure_ascii=False, indent=2) + '\n')
        print('[阶段4.5] 数据修订层', rev.get('revision'), '| upserts', len(rev.get('upserts', [])))
    except Exception as e:
        print('[阶段4.5] 生成数据修订层失败（不影响官方源结果）：', e)

    # 阶段 5：发布 GitHub Pages 站点根目录副本（Pages source 仅支持 / 或 /docs）
    try:
        for rel in ('index.html', 'custom-delta.json', 'data/laws.json', 'data/revision.json',
                    'data/sync.json', 'custom-sources-status.json',
                    'version.json', 'news-mentions.json', 'mention-resolved.json', 'quality-report.json'):
            src = os.path.join(ROOT, 'web', rel)
            dst = os.path.join(ROOT, rel)
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with io.open(src, 'rb') as _sf:
                    atomic_write(dst, _sf.read(), True)
        print('[阶段5] 已同步 GitHub Pages 根目录副本')
    except Exception as e:
        print('[阶段5] 同步 Pages 根目录失败：', e)
    print('[完成] 官方源优先 → 元典兜底 → 统一内嵌 → Pages 发布，执行完毕')


if __name__ == '__main__':
    main()
