#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务端抓取全国省级人大官网地方性法规（解决源站无 CORS 时网页版无法直连的问题）。

输出 web/custom-delta.json 与 web/custom-sources-status.json。
"""
import io, sys, os, re, html, json, datetime, hashlib, concurrent.futures, urllib.request
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.join(ROOT, 'custom-sources.json')
OUT = os.path.join(ROOT, 'web', 'custom-delta.json')
STATUS_OUT = os.path.join(ROOT, 'web', 'custom-sources-status.json')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36',
      'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'zh-CN,zh;q=0.9'}

NOISE = re.compile(r'新闻发布会|直播|调研|座谈|出席|主持|考察|看望|慰问|解读|征求意见|目录|立法计划|工作报告|述职|专访|访谈|会议召开|图片|视频|选举任免|人事任免|任免名单|批准202\d年|预算调整方案|决算|会议决定召开|英文版|一图读懂|答记者问|实录|培训班|研讨会|论坛|工作座谈会|论证会|听证会|'
                   r'草案|审议稿|修改稿|一审稿|二审稿|三审稿|的说明|一线观察|综述|侧记|述评|托起|护航|通过一批|主任会议|沟通会|调度会|专题会|新闻|时政|日报|晚报|晨报|来源[:：]|全文$|决议决定$|'
                   r'代理省长|代理市长|代理县长|辞职|罢免|人事|辞去.{0,20}职务|'
                   r'^地方立法$|^立法工作$|^法律法规$')
LAW = re.compile(r'条例|规定|办法|决定|决议|解释|批复|法$')

# 纯新闻句式：命中时不允许当作法规正文条目，只尝试从书名号内抽取正式法规名
NEWS_PAT = re.compile(r'签署命令|签署国务院令|印发|公布|发布|表决通过|审议通过|出台|施行|正式实施|正式施行|将于|即将|全文|'
                      r'托起|护航|观察|综述|侧记|述评|解读|说明|召开|举行|听取|提请|通过一批|'
                      r'主任会议|沟通会|座谈会|新闻发布会|答记者问|一图读懂|决定任命|辞职|罢免|'
                      r'草案|审议稿|修改稿|一审稿|二审稿|三审稿')
# 尾部站点/栏目/来源分段特征（福建人大「_ 时政新闻 _ 福建省人大常委会门户网站」、河南「-河南人大网」等）
TAIL_SEG = re.compile(r'(人大|门户|新闻|日报|晚报|晨报|政府网|来源|时政|党的建设|党建|^网$|^全文$|^\d{4}年.*通过$)')
BOOK = re.compile(r'《([^《》]{4,120})》')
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
    if '...' in t or '…' in t:      # 列表页被截断的标题，不是正式法规名
        return False
    return 8 <= len(t) <= 100 and not NOISE.search(t) and bool(LAW.search(t))


def _strip_tail_segments(t):
    """逐段剥离尾部的站点名、栏目名、来源后缀，如「_ 时政新闻 _ 福建省人大常委会门户网站」。"""
    parts = re.split(r'\s*[_\-—–|｜·]\s*', t)
    while len(parts) > 1 and TAIL_SEG.search(parts[-1]):
        parts.pop()
    return ' '.join(x for x in parts if x).strip()


def _is_short_law_name(t):
    """书名号内抽取的正式法规名：允许「军队卫生条例」这类 4-7 字短名。"""
    t = (t or '').strip()
    return 4 <= len(t) <= 100 and not NOISE.search(t) and bool(LAW.search(t))


def clean_law_title(raw):
    """把新闻/列表标题清洗为正式法规名称；无法判定为正式法规时返回空串。

    示例：
      「中央军委主席习近平签署命令 发布《军队卫生条例》 _ 时政新闻 _ 福建省人大常委会门户网站」
        -> 「军队卫生条例」
      「《河南省移动源污染防治条例》全文-河南人大网」 -> 「河南省移动源污染防治条例」
    """
    t = re.sub(r'\s+', ' ', html.unescape(raw or '')).strip()
    if not t or '...' in t or '…' in t:
        return ''
    # 列表页把发布日期直接拼在标题尾部（如「海南自由贸易港中医药发展促进条例 2026-10-12」）
    t = re.sub(r'\s*20\d\d\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?\s*$', '', t).strip()
    t = _strip_tail_segments(t)
    t = re.sub(r'[\s_\-—–|｜]*[（(]?\s*(?:20\d\d\s*年[^）)]{0,60}?(?:通过|公布|施行))\s*[）)]?\s*$', '', t).strip()
    t = re.sub(r'(?:全文|全文刊登|全文发布)\s*$', '', t).strip()

    # 新闻句式：纯新闻（观察/解读/护航等）直接丢弃；其余尝试从书名号抽出正式法规名
    if NEWS_PAT.search(t):
        if re.search(r'观察|综述|侧记|述评|解读|托起|护航|的说明|草案|审议稿|修改稿|建议', t):
            return ''
        bs = BOOK.findall(t)
        if bs:
            cand = max(bs, key=len).strip()
            if _is_short_law_name(cand) and not NEWS_PAT.search(cand):
                return cand
        return ''
    # 整条仅由书名号包裹时去掉外层书名号
    m = re.fullmatch(r'[《〈]\s*([^《》〈〉]{4,120})\s*[》〉]', t)
    if m:
        t = m.group(1).strip()
    return t if (is_law_title(t) or _is_short_law_name(t)) else ''


def title_key(t):
    """跨源标题归一化 key：忽略书名号、括号、标点与空白差异，用于去重。"""
    t = clean_law_title(t) or (t or '')
    return re.sub(r'[《》〈〉<>()（）\s\-—–·、，,。.:：;；"\'“”‘’\[\]【】]', '', t)


# ===== 内容性质判定与发布机关校验 =====
ARTICLE_CLAUSE = re.compile(r'^第[一二三四五六七八九十百零\d]+条', re.M)
CHAPTER_HEAD = re.compile(r'^第[一二三四五六七八九十百零]+章', re.M)


def _flat(text):
    """折叠中文之间的空白，适配「第 二 十 七 条」「20 20 年」这类排版空格。"""
    return re.sub(r'[ \t\u3000]+', '', text or '')
NEWS_BODY = re.compile(r'新华社[^。]{0,25}电|记者从[^。]{0,30}获悉|新闻发布会|日前签署|标志着|供图|'
                       r'一是.{0,60}二是|据了解|本报讯|记者了解到|全媒体记者', re.M)
DECISION_BODY = re.compile(r'决定对.{0,80}作如下修改|现予公布|会议通过|批准.{0,80}条例|废止.{0,80}条例|'
                           r'决定任命|决定免去|关于修改.{0,80}的决定')
NEWS_URL = re.compile(r'/(xwzx|xw|news|szxw|szxwfb|yaowen|shixiang|zx)/', re.I)

# 严格发布机关识别（按立法法/规章制定程序：不同效力层级由不同机关发布）
ISSUER_RULES = [
    ('中央军委', '军事法规', re.compile(r'中央军委主席签署命令|中央军委令|中央军事委员会(?:主席)?令')),
    ('国务院', '行政法规', re.compile(r'国务院总理.{0,12}签署国务院令|国务院令第?\s*\d+\s*号')),
    ('省级人大常委会', '地方性法规', re.compile(r'(?:[\u4e00-\u9fa5]{2,8}(?:省|自治区)|北京市|天津市|上海市|重庆市)人民代表大会常务委员会')),
    ('设区市人大常委会', '地方性法规', re.compile(r'(?:[\u4e00-\u9fa5]{2,10}(?:市|自治州|盟|地区))人民代表大会常务委员会')),
    ('省级人民政府', '地方政府规章', re.compile(r'(?:[\u4e00-\u9fa5]{2,8}(?:省|自治区)|北京市|天津市|上海市|重庆市)人民政府令第?\s*\d+\s*号')),
    ('设区市人民政府', '地方政府规章', re.compile(r'[\u4e00-\u9fa5]{2,10}(?:市|自治州)人民政府令第?\s*\d+\s*号')),
    ('国务院部委', '部门规章', re.compile(r'[\u4e00-\u9fa5]{2,12}(?:部|委员会|总局|署)令第?\s*\d+\s*号')),
    ('中共中央', '党内法规', re.compile(r'中共中央印发')),
]
CENTRAL_ISSUERS = {'中央军委', '国务院', '国务院部委', '中共中央'}
LOCAL_LEGISLATURE = {'省级人大常委会', '设区市人大常委会'}

# 非规范性文件（人事任免、会议程序、预算/规划/选举事项）与新闻标题特征
JUNK_TITLE = re.compile(r'辞去|辞职|罢免|任免|任命|免去|代理.{0,12}职务|换届选举|选举时间|代表名额|组成人员名额|'
                        r'预算.{0,15}(执行|调整)|国民经济和社会发展|五年规划纲要|专门委员会|会议.{0,6}召开|'
                        r'主席团|秘书长|议案|表决稿|工作报告|名单|地方政府债券|收支预算|财政预算|审计报告|'
                        r'计划执行情况|^决议决定|^决定决议$|^任免决定$|^省人大常委会决议$|^中共.{0,10}省委|'
                        r'[（(]表决稿[)）]|决议决定\s*\S{2,10}人民代表大会常务委员会')
NEWS_TITLE = re.compile(r'[：:]\s*.{0,30}(法治|立法|护航|守护|筑牢|激活|赋能|绘就|守住|规范|改善)|'
                        r'获通过|要立法|怎么治|码住|新版|正式实施|正式施行|明年|一线|观察|综述|侧记|解读|'
                        r'患“癌”|擦亮|答卷|新篇|之变|聚焦|点赞|盘点|回眸|亮点')
PDF_CHROME = re.compile(r'Thumbnails Document Outline|Current Outline Item|Highlight All')


def quality_gate(title, blocks, kind, url=''):
    """收录质量闸门：只留法规全文与法规性决定，剔除新闻稿、PDF 阅读器界面、人事/程序类文件。"""
    text = _flat('\n'.join(b.get('x', '') for b in (blocks or [])))
    if PDF_CHROME.search(text):
        return False, 'PDF 阅读器界面文本，正文解析失败'
    if JUNK_TITLE.search(title or ''):
        return False, '人事任免/会议程序/预算规划类文件，非法规'
    if NEWS_TITLE.search(title or ''):
        return False, '新闻标题句式'
    if kind == 'law_fulltext':
        if not re.search(r'(条例|规定|办法|细则|规则|决定|决议|解释|批复|通则|准则)(（.*）|\(.*\))?$', (title or '').strip()):
            return False, '标题非法规命名'
        n = len(ARTICLE_CLAUSE.findall(text))
        if n < 2:
            return False, f'条文数仅 {n} 条，不足以构成法规全文'
        return True, ''
    if kind == 'law_decision':
        if re.search(r'修改|废止|批准', title or ''):
            return True, ''
        # 其他重大事项决定/决议仅保留含实质规范内容的
        if len(text) >= 400 and re.search(r'决定|决议', title or ''):
            return True, ''
        return False, '决定/决议内容过于简单，非规范性文件'
    return False, '无法确认是法规全文或法规性决定'


def purge_invalid_docs(items, mentions=None):
    """【错误识别清理】批量复核已有/历史条目，删除新闻通稿、栏目页、人事程序件、PDF 界面文本等非法律法规。

    返回 (保留条目, 剔除条目)。每次更新都会对上一版数据执行，确保旧版里误收的新闻被自动清空；
    也可用 `python3 tools/custom_sources.py --purge-only` 单独清洗现有数据包。
    """
    kept, removed = [], []
    for x in items or []:
        title = clean_law_title(x.get('title') or '') or (x.get('title') or '').strip()
        blocks = x.get('blocks') or []
        url = x.get('url', '')
        if not title:
            removed.append({'title': x.get('title', ''), 'reason': '标题无法识别为法规名称'})
            continue
        kind, why, mentioned = classify_doc(title, title, blocks, url)
        if kind in ('news', 'unknown'):
            ok, reason = False, why
        else:
            ok, reason = quality_gate(title, blocks, kind, url)
            if ok:
                iok, inote = verify_issuer(title, blocks, x.get('level', '地方性法规'), x.get('source', ''), kind)
                if not iok:
                    ok, reason = False, inote
                else:
                    x['issuerNote'] = inote
        if ok:
            x['title'] = title
            kept.append(x)
        else:
            removed.append({'title': title, 'reason': reason})
            if mentions is not None:
                mentions.append({'name': mentioned or title, 'title': title,
                                 'source': x.get('source', ''), 'url': url,
                                 'date': x.get('date', ''), 'reason': reason})
    return kept, removed


def classify_doc(title, raw_title, blocks, url=''):
    """判定页面内容性质：法规全文 / 法规性决定 / 新闻通稿 / 不确定。

    返回 (kind, reason, mentioned)：
      - kind: 'law_fulltext' | 'law_decision' | 'news' | 'unknown'
      - mentioned: 从新闻标题/正文抽出的法规正式名称（供后续检索核实与元典兜底）
    """
    text = _flat('\n'.join(b['x'] for b in (blocks or [])))
    clauses = len(ARTICLE_CLAUSE.findall(text)) + len(CHAPTER_HEAD.findall(text))
    if clauses >= 2:
        return 'law_fulltext', f'正文含 {clauses} 处条文/章标题', ''
    if NEWS_BODY.search(text) and clauses < 2:
        m = _extract_mentioned(title, raw_title, text)
        return 'news', '正文为新华社/发布会/记者报道，无法规条文', m
    head = ((blocks or [{}])[0].get('x', '') if blocks else '')[:80]
    if NEWS_PAT.search(raw_title or '') or NEWS_PAT.search(head) or NEWS_TITLE.search(head) or NEWS_URL.search(url or ''):
        m = _extract_mentioned(title, raw_title, text)
        return 'news', '标题或栏目为新闻发布句式，正文无条文', m
    if DECISION_BODY.search(text) and len(text) >= 200 and re.search(r'决定|决议|批准|修改|废止', title or ''):
        return 'law_decision', '决定/决议正文（含通过或公布依据）', ''
    return 'unknown', '正文无条文且无明确发布依据', ''


def _extract_mentioned(title, raw_title, text):
    """从新闻标题/正文抽出的法规正式名称（书名号内、符合法规命名）。"""
    cands = BOOK.findall(raw_title or '') + BOOK.findall(title or '') + BOOK.findall((text or '')[:500])
    for c in cands:
        c = c.strip()
        if _is_short_law_name(c) and not NEWS_PAT.search(c):
            return c
    return clean_law_title(title or '')


def detect_issuer(title, blocks):
    """从标题与正文前若干段识别发布机关与效力层级，返回 (机关, 层级, 依据)。"""
    head = (title or '') + '\n' + '\n'.join(b['x'] for b in (blocks or [])[:10])
    for issuer, level, pat in ISSUER_RULES:
        m = pat.search(head)
        if m:
            return issuer, level, m.group(0)[:60]
    return '', '', ''


def verify_issuer(title, blocks, level='地方性法规', source='', kind='law_fulltext'):
    """按发布机关规则校验条目是否可归入本库。

    校验不通过返回 (False, 原因)；无法确认机关但属法规全文/决定时返回 (True, 提示)。
    """
    issuer, real_level, evidence = detect_issuer(title, blocks)
    if issuer in CENTRAL_ISSUERS:
        # 中央军委/国务院/部委发布的文件，不得作为省级人大地方性法规入库
        if '人大' in (source or '') or (level or '') == '地方性法规':
            return False, f'发布机关为{issuer}（{real_level}），非地方人大地方性法规；依据「{evidence}」'
        return True, f'发布机关{issuer}（{real_level}）'
    if issuer in LOCAL_LEGISLATURE:
        if (level or '') == '军事法规' or '国防部' in (source or ''):
            return False, f'发布机关为{issuer}，与军事法规来源冲突'
        return True, f'发布机关{issuer}（{real_level}）'
    if issuer:
        if (level or '') == '地方性法规' and '规章' in real_level:
            return False, f'发布机关为{issuer}（{real_level}），属规章非地方性法规'
        return True, f'发布机关{issuer}（{real_level}）'
    # 未显式写出机关：若有条文且标题行政区划与来源无冲突，允许但标注待核
    if kind in ('law_fulltext', 'law_decision'):
        return True, '正文未显式标注发布机关（按法规全文保留，建议人工复核）'
    return False, '无法确认发布机关且非法规正文'


# ===== 效力核验：施行日期 / 效力状态 / 废止关系 =====
# 公告与附则中的标准表述：「自2026年12月20日起施行」「自公布之日起施行」
EFF_PAT = re.compile(r'自\s*(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日起(?:施行|实施)')
EFF_PAT2 = re.compile(r'自\s*(20\d{2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*日起?(?:施行|实施)')
EFF_SELF = re.compile(r'自(?:公布|发布|印发)之日起(?:施行|实施)')
PUB_PAT = re.compile(r'于?\s*(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日(?:通过|批准|修订|修正)')
DATE_LINE = re.compile(r'^\s*(20\d{2})年(\d{1,2})月(\d{1,2})日\s*$')
# 废止关系：「……《上海市出租汽车管理条例》同时废止」/「废止《某条例》」
REPEAL_PAT = re.compile(r'《([^《》]{4,80})》[^。；\n]{0,40}?(?:同时|一并|予以|即行)?废止')
REPEAL_PAT2 = re.compile(r'废止《([^《》]{4,80})》')


def pub_from_notice(blocks):
    """从人大常委会公告/政府令中提取真正的公布日期（通过或签署日期）。"""
    for b in (blocks or [])[:6]:
        t = b.get('x', '')
        if '公布' in t or '令' in t[:20]:
            m = PUB_PAT.search(t)
            if m:
                d = _valid_date(m.group(1), m.group(2), m.group(3))
                if d:
                    return d
    for b in (blocks or [])[:6]:
        m = DATE_LINE.match(b.get('x', ''))
        if m:
            d = _valid_date(m.group(1), m.group(2), m.group(3))
            if d:
                return d
    return ''


def extract_effective(blocks, pub=''):
    """提取施行日期：优先看公告及附则末尾条文，再全文兜底。"""
    blocks = blocks or []
    for b in (blocks[:6] + blocks[-3:]):
        t = b.get('x', '')
        m = EFF_PAT.search(t) or EFF_PAT2.search(t)
        if m:
            d = _valid_date(m.group(1), m.group(2), m.group(3))
            if d:
                return d
        if EFF_SELF.search(t):
            return pub or ''
    text = _flat('\n'.join(b.get('x', '') for b in blocks))
    m = EFF_PAT.search(text) or EFF_PAT2.search(text)
    if m:
        d = _valid_date(m.group(1), m.group(2), m.group(3))
        if d:
            return d
    if EFF_SELF.search(text):
        return pub or ''
    return ''


def repeal_targets(blocks, self_title=''):
    """抽取本法规明确废止的旧法规名称（排除自身与「本条例」类指代）。"""
    text = _flat('\n'.join(b.get('x', '') for b in (blocks or [])))
    out = []
    for pat in (REPEAL_PAT, REPEAL_PAT2):
        for name in pat.findall(text):
            name = name.strip()
            if not name or name.startswith('本条') or name == (self_title or ''):
                continue
            if not _is_short_law_name(name):
                continue
            if name not in out:
                out.append(name)
    return out


def law_status(effective, pub, today):
    """按施行日期判定效力：未到施行日为尚未生效，否则现行有效。"""
    if effective and today and effective > today:
        return 'pending'
    return 'current'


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
    t = re.sub(r'\s+', ' ', t or '').strip()
    if not t and soup is not None:
        h1 = soup.select_one('h1.detail_title') or soup.find('h1')
        if h1:
            t = h1.get_text(' ', strip=True)
    if not t and soup is not None:
        og = soup.find('meta', attrs={'property': 'og:title'})
        t = og.get('content') if og and og.get('content') else (soup.title.get_text(strip=True) if soup.title else '')
    return clean_law_title(t)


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
        raw_t = re.sub(r'\s+', ' ', a.get_text(' ', strip=True)).strip()
        t = clean_law_title(raw_t)
        if not t:
            continue
        if u in seen:
            continue
        seen.add(u)
        out.append({'title': t, 'raw_title': raw_t, 'url': u})
    # 浙江人大等站点把列表数据内联为 JS 对象 text:"...", url:"..."
    u0 = urlparse(base)
    for raw_t, ru in re.findall(r'text:\s*"([^"]+)"[\s\S]{0,140}?url:\s*"([^"]+)"', html):
        t = clean_law_title(raw_t)
        if not t:
            continue
        u = urljoin(base, ru).split('#')[0]
        if urlparse(u).hostname != u0.hostname or u in seen:
            continue
        seen.add(u)
        out.append({'title': t, 'raw_title': raw_t, 'url': u})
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
    # 按 URL 与规范化标题双重去重（同站不同栏目重复挂同一法规时只抓一次）
    dedup, found, tseen = [], set(), set()
    for l in links:
        tk = title_key(l['title'])
        if l['url'] not in found and tk and tk not in tseen:
            found.add(l['url'])
            tseen.add(tk)
            dedup.append(l)
    items, mentions = [], []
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
            if not d:
                continue
            title = clean_law_title(d['title']) or clean_law_title(l['title'])
            if not title:
                continue
            kind, why, mentioned = classify_doc(title, l.get('raw_title') or l['title'], d['blocks'], l['url'])
            if kind == 'unknown':
                body_len = sum(len(b['x']) for b in d['blocks'])
                if body_len >= 800 and not NEWS_PAT.search(l.get('raw_title') or ''):
                    kind, why = 'law_fulltext', '长正文且无新闻特征（按法规正文保留）'
                else:
                    mentions.append({'name': mentioned or title, 'title': title, 'source': name,
                                     'url': l['url'], 'date': d['date'] or '', 'reason': why})
                    continue
            if kind == 'news':
                mentions.append({'name': mentioned or title, 'title': title, 'source': name,
                                 'url': l['url'], 'date': d['date'] or '', 'reason': why})
                continue
            qok, qwhy = quality_gate(title, d['blocks'], kind, l['url'])
            if not qok:
                mentions.append({'name': mentioned or title, 'title': title, 'source': name,
                                 'url': l['url'], 'date': d['date'] or '', 'reason': qwhy})
                continue
            ok, issuer_note = verify_issuer(title, d['blocks'], level, name, kind)
            if not ok:
                mentions.append({'name': mentioned or title, 'title': title, 'source': name,
                                 'url': l['url'], 'date': d['date'] or '', 'reason': issuer_note})
                continue
            d['title'] = title
            detected_issuer, real_level, _ = detect_issuer(title, d['blocks'])
            pub = pub_from_notice(d['blocks']) or d['date'] or ''
            eff = extract_effective(d['blocks'], pub)
            items.append({
                'title': title, 'date': pub, 'from': eff, 'status': law_status(eff, pub, ''),
                'source': name, 'url': l['url'],
                'level': real_level or level, 'key': 'CUSTOM/' + re.sub(r'\W+', '', name) + '/' + h,
                'blocks': d['blocks'], 'issuer': detected_issuer, 'issuerNote': issuer_note
            })
        except Exception as e:
            errs.append(f'{l["title"][:20]}: {str(e)[:40]}')
    return name, items, len(dedup), errs, mentions


def purge_only():
    """只清洗现有 custom-delta.json，不联网抓取。"""
    if not os.path.exists(OUT):
        print('无 custom-delta.json')
        return
    d = json.loads(io.open(OUT, encoding='utf-8').read())
    mentions = []
    kept, removed = purge_invalid_docs(d.get('items', []), mentions)
    d['items'], d['count'] = kept, len(kept)
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    print(f'已清空 {len(removed)} 条错误识别条目，保留 {len(kept)} 条')
    for r in removed[:20]:
        print('  -', r['title'][:60], '|', r['reason'][:40])


def main():
    if '--purge-only' in sys.argv:
        return purge_only()
    conf = json.loads(io.open(CONF, encoding='utf-8').read())
    sources = conf.get('sources', [])
    all_items, status, all_mentions = [], [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for name, items, nlinks, errs, mentions in ex.map(fetch_one, sources):
            all_items.extend(items)
            all_mentions.extend(mentions)
            status.append({'name': name, 'links': nlinks, 'ok': len(items), 'errors': errs[:3]})
            print(f'{name:10s} | 候选 {nlinks:3d} | 入库 {len(items):2d}' + (f' | 异常 {errs[0][:60]}' if errs and not items else ''))
    # 与上次结果累积合并（站点临时 502 时不丢失已入库法规）
    prev = []
    if os.path.exists(OUT):
        try:
            prev = json.loads(io.open(OUT, encoding='utf-8').read()).get('items', [])
        except Exception:
            prev = []
    # 校准历史累积数据中的非法/缺失日期与脏标题（如新闻标题、来源后缀、截断标题）
    fixed, cleaned = 0, 0
    for x in prev:
        old = x.get('date') or ''
        new = norm_date(old) or date_from_url(x.get('url', ''))
        if new != old:
            x['date'] = new
            fixed += 1
        t0 = x.get('title') or ''
        t1 = clean_law_title(t0)
        if t1 and t1 != t0:
            x['title'] = t1
            cleaned += 1
    if fixed:
        print(f'校准历史日期: {fixed} 条')
    if cleaned:
        print(f'清洗历史标题: {cleaned} 条')
    # 【自动清空旧版误收】历史条目逐条复核，删除新闻通稿/栏目页/人事程序件/PDF 界面文本
    kept_prev, dropped_prev = purge_invalid_docs(prev, all_mentions)
    if dropped_prev:
        print(f'清空旧版错误识别条目：{len(dropped_prev)} 条（新闻通稿/非法规/发布机关不符）')
    merged = {x['key']: x for x in kept_prev}
    for x in all_items:
        merged[x['key']] = x
    # 按规范化标题跨源去重（同标题不同站点/不同栏目只保留一条；全文优先于新闻/残缺页）
    def _score(x):
        text = '\n'.join(b.get('x', '') for b in (x.get('blocks') or []))
        n = len(ARTICLE_CLAUSE.findall(text))
        return (1 if n >= 2 else 0, n, x.get('date') or '')
    seen, uniq = set(), []
    for x in sorted(merged.values(), key=_score, reverse=True):
        k = title_key(x['title'])
        if not k or k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    # 写盘前再统一过一遍清理闸门，确保任何来源的新闻/错收条目都不会进入新版数据包
    uniq, dropped_final = purge_invalid_docs(uniq, all_mentions)
    if dropped_final:
        print(f'写盘前复核：再清空 {len(dropped_final)} 条非法规条目')
    # 效力核验：公布日期（公告口径）、施行日期、未生效状态，以及条文明确废止旧法的关系
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    for x in uniq:
        pub = pub_from_notice(x.get('blocks') or []) or x.get('date') or ''
        x['date'] = pub
        x['from'] = extract_effective(x.get('blocks') or [], pub) or x.get('from') or ''
        x['status'] = law_status(x.get('from') or '', pub, today)
    by_key = {title_key(x['title']): x for x in uniq}
    repeals = []
    for x in uniq:
        for name in repeal_targets(x.get('blocks') or [], x['title']):
            k = title_key(name)
            tgt = by_key.get(k)
            if tgt is not None and tgt is not x:
                if (x.get('from') or x.get('date') or '') >= (tgt.get('from') or tgt.get('date') or ''):
                    tgt['status'] = 'repealed'
                    tgt['repealedBy'] = x['title']
                    tgt['repealDate'] = x.get('from') or x.get('date') or ''
            else:
                repeals.append({'title': name, 'by': x['title'],
                                'date': x.get('from') or x.get('date') or ''})
    # 去重后的废止清单（同一旧法被多部新法引用时保留最新一条）
    rseen, rlist = {}, []
    for r in repeals:
        k = title_key(r['title'])
        if k not in rseen or (r.get('date') or '') > (rseen[k].get('date') or ''):
            rseen[k] = r
    rlist = list(rseen.values())
    if rlist:
        print(f'效力核验：发现 {len(rlist)} 部被新法明文废止的旧法')
    out = {'generated': today, 'count': len(uniq), 'repeals': rlist, 'items': uniq}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False))
    io.open(STATUS_OUT, 'w', encoding='utf-8').write(json.dumps(status, ensure_ascii=False, indent=2))
    # 新闻中提及但正文未收录全文的法规名：供后续本地检索 / 官方源检索 / 元典限量兜底
    MENTIONS = os.path.join(ROOT, 'web', 'news-mentions.json')
    prev_m = []
    if os.path.exists(MENTIONS):
        try:
            prev_m = json.loads(io.open(MENTIONS, encoding='utf-8').read()).get('items', [])
        except Exception:
            prev_m = []
    mseen, mentions = set(), []
    for m in prev_m + all_mentions:
        k = title_key(m.get('name') or '') + '|' + (m.get('url') or '')
        if k in mseen or not (m.get('name') or '').strip():
            continue
        mseen.add(k)
        mentions.append(m)
    io.open(MENTIONS, 'w', encoding='utf-8').write(
        json.dumps({'generated': today, 'count': len(mentions), 'items': mentions}, ensure_ascii=False))
    ok_sites = sum(1 for s in status if s['ok'] > 0)
    print(f'完成：{ok_sites}/{len(sources)} 站成功，共 {len(uniq)} 部地方性法规，{os.path.getsize(OUT)} bytes')


if __name__ == '__main__':
    main()
