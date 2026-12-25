#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务端抓取全国省级人大及部委官网法规（解决源站无 CORS 时网页版无法直连的问题）。

输出 web/custom-delta.json 与 web/custom-sources-status.json。

【硬性流程】新增任何自定义数据源前，必须先执行：
  python3 tools/probe_site.py --source "<源名称>" 或 --list <列表页URL> / --url <详情页URL>
获取该站真实页面结构，按站点结构写选择器/正则规则并登记到 site-rules.json，
再用 probe_site.py --verify <详情页URL> 校验通过后，才允许加入 custom-sources.json。
本程序对未登记站点结构规则的 URL 一律拒绝提取（不回退通用模板），避免新闻稿/侧栏混入法条。
"""
import io, sys, os, re, html, json, datetime, hashlib, concurrent.futures, urllib.request
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.join(ROOT, 'custom-sources.json')
SITE_RULES_PATH = os.path.join(ROOT, 'site-rules.json')
OUT = os.path.join(ROOT, 'web', 'custom-delta.json')
STATUS_OUT = os.path.join(ROOT, 'web', 'custom-sources-status.json')
MENTIONS_PATH = os.path.join(ROOT, 'web', 'news-mentions.json')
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

# ===== 按数据源网站结构分别提取正文 =====
# 各官网 HTML 结构差异极大，不能用一套通用选择器 + 打分兜底：
# 例如湖北人大外层 .content 含「当前位置」和侧栏新闻，真正正文在 #endtext；
# 上海人大正文在 .article-nr，住建部在 .gz-page-content，等等。
# 每项：(域名后缀, 路径正则或'', 正文容器选择器按优先级, 容器内需排除的选择器, 尾部截断正则, 截到末条施行条款)
SITE_BODY_RULES = [
    ('hppc.gov.cn',    '', ['#endtext', '.con_details'],                ['.sidebar', '.sideBox', '.footWrap', '.share'], None, False),
    ('shrd.gov.cn',    '', ['.article-nr'],                             [], None, False),
    ('hbrd.gov.cn',    '', ['.m_ct_txt'],                               [], None, False),
    ('jsrd.gov.cn',    '', ['#mainText.articalCont', '.TRS_Editor', '.zwzt'], [], None, False),
    ('gdpc.gov.cn',    '', ['.article_con'],                            [], None, False),
    ('xizangrd.gov.cn','', ['.context'],                                [], None, False),
    ('henanrd.gov.cn', '', ['.list_fl_detail .content', '.content'],    ['.list_fr_top'], None, False),
    ('gzrd.gov.cn',    '', ['.view', '.trs_editor_view'],               [], None, False),
    ('bjrd.gov.cn',    '', ['#zhengwen', '.zhengwen'],                  [], None, False),
    ('hljrd.gov.cn',   '', ['.renda_con'],                              [], None, False),
    ('hainanpc.gov.cn','', ['.news-detail-desc'],                       [], None, True),
    ('hnrd.gov.cn',    '', ['section.detail_article_content', '.detail_article_content'], ['.aside_wrap'], None, False),
    ('mohurd.gov.cn',  '', ['.gz-page-content', '.editor-content'],     ['.gz-page-header'], None, False),
    ('mee.gov.cn',     '', ['.gz_content', '.gz_content_txt'],          [], None, False),
    ('gjbmj.gov.cn',   '', ['.wenben', '.rule_detail'],                 [], None, False),
    ('spb.gov.cn',     '', ['.detail-news'],                            [], re.compile(r'^(?:相关解读|附件)[：:]'), False),
]
# 金融监管总局全文走静态 JSON，但末尾常附「附：发布消息 / 答记者问」，按站点截断
SITE_JSON_TAIL_CUT = {
    'nfra.gov.cn': re.compile(r'^(?:附[：:]|附件[：:]|\d+\.\s*国家金融监督管理总局|国家金融监督管理总局.*(?:发布《|答记者问))'),
}


# 已登记的站点规则（site-rules.json 优先，内置规则兜底）。
# 每条规则都来自 probe_site.py 对该站真实页面结构的探测结果，禁止跨站套用统一模板。
UNREGISTERED_HOSTS = set()
SITE_POLICIES = []


def _load_site_policies():
    """合并 site-rules.json 与内置规则；site-rules.json 中登记的规则优先。"""
    pols, keys = [], set()
    if os.path.exists(SITE_RULES_PATH):
        try:
            data = json.loads(io.open(SITE_RULES_PATH, encoding='utf-8').read())
            for r in data.get('rules', []):
                host = (r.get('host') or '').lower().strip()
                if not host:
                    continue
                tc = r.get('tailCut')
                pol = {
                    'host': host,
                    'pathRe': r.get('pathRe') or '',
                    'type': r.get('type') or 'html',
                    'selectors': r.get('selectors') or [],
                    'excludes': r.get('excludes') or [],
                    'tailCut': re.compile(tc) if tc else None,
                    'finalArticleCut': bool(r.get('finalArticleCut')),
                    'listLinkRe': r.get('listLinkRe') or '',
                }
                k = (host, pol['pathRe'], pol['type'])
                if k not in keys:
                    keys.add(k)
                    pols.append(pol)
        except Exception as e:
            print('警告：site-rules.json 读取失败：%s' % e)
    for suffix, path_re, sels, excludes, tail_cut, final_cut in SITE_BODY_RULES:
        k = (suffix, path_re, 'html')
        if k not in keys:
            keys.add(k)
            pols.append({'host': suffix, 'pathRe': path_re, 'type': 'html',
                         'selectors': sels, 'excludes': excludes,
                         'tailCut': tail_cut, 'finalArticleCut': final_cut,
                         'listLinkRe': ''})
    for suffix, tail_cut in SITE_JSON_TAIL_CUT.items():
        k = (suffix, '/cn/static/data/', 'json')
        if k not in keys:
            keys.add(k)
            pols.append({'host': suffix, 'pathRe': '/cn/static/data/', 'type': 'json',
                         'selectors': [], 'excludes': [], 'tailCut': tail_cut,
                         'finalArticleCut': False, 'listLinkRe': ''})
    SITE_POLICIES[:] = pols


_load_site_policies()


def site_extract_policy(url):
    """按 URL 返回该站已登记的提取规则 dict；未登记返回 None。"""
    p = urlparse(url)
    host = (p.hostname or '').lower()
    for pol in SITE_POLICIES:
        if host == pol['host'] or host.endswith('.' + pol['host']):
            if not pol['pathRe'] or re.search(pol['pathRe'], p.path, re.I):
                return pol
    return None


def site_body_rule(url):
    """按 URL 匹配站点正文规则，返回 (selectors, excludes, tail_cut, final_article_cut) 或 None。"""
    pol = site_extract_policy(url)
    if not pol:
        return None
    return pol['selectors'], pol['excludes'], pol['tailCut'], pol['finalArticleCut']


def get(url, timeout=14):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(1200000)
    # 住建部等部委官网的规章库列表由 jpaas 动态接口渲染，返回 {"data":{"html":"..."}}
    if 'jpaas-publish-server/front/page/build/unit' in url or raw.lstrip()[:1] == b'{':
        try:
            j = json.loads(raw.decode('utf-8'))
            h = (j.get('data') or {}).get('html') or j.get('html') or ''
            if h:
                return h
        except Exception:
            pass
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
    ('国务院部委', '部门规章', re.compile(r'[\u4e00-\u9fa5]{2,14}(?:(?:部|委员会|总局|总署|署|局|行)(?:[、,，\s]*[\u4e00-\u9fa5]{2,14}(?:部|委员会|总局|总署|署|局|行))*)令\s*(?:[〔\[（(]?\s*20\d\d\s*[〕\]）)年]?\s*)?第?\s*[一二三四五六七八九十百零\d]+\s*号')),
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


# ===== 体裁区分：法规 vs 决定/决议 vs 意见/通知/规划等文件 =====
# 国家层面：法律→主席令；行政法规→国务院令；军事法规→中央军委令；部门规章→部委令；行政法规解释→国务院/部委公告。
# 地方层面：地方性法规→省/设区市人大常委会公告（第X号）；地方政府规章→省/设区市人民政府令（第X号）。
# 决定/决议、意见、通知、规划、方案、报告、批复等不属于法规全文，一律不进入法规库。
DECISION_TITLE = re.compile(r'(?:关于.{0,120}的)?(?:决定|决议)(?:（.*）|\(.*\))?$')
OPINION_TITLE = re.compile(r'(?:意见|指导意见|实施意见|若干意见)(?:（.*）|\(.*\))?$')
NOTICE_TITLE = re.compile(r'(?:通知|通报|公告|通告|批复|函|复函|答复)(?:（.*）|\(.*\))?$')
PLAN_TITLE = re.compile(r'(?:规划|计划|方案|纲要|要点|清单|目录|指引|指南|标准|工作规则|议事规则|会议规则)(?:（.*）|\(.*\))?$')
REPORT_TITLE = re.compile(r'(?:报告|说明|汇报|总结|审议意见|审查意见|建议)(?:（.*）|\(.*\))?$')
PARTY_TITLE = re.compile(r'^中国共产党|^中共中央|^中央党内法规')
REG_TITLE = re.compile(r'(?:条例|规定|办法|细则|规则|准则|守则|章程|解释|法)(?:（.*）|\(.*\))?$')
FORM_LABELS = {'decision': '决定/决议', 'opinion': '意见', 'notice': '通知/公告/批复等文件',
               'plan': '规划/方案/工作规则等文件', 'report': '报告/说明', 'party': '党内法规',
               'other': '其他非法规文件', 'regulation': '法规'}

DOCNO_RULES = [
    ('主席令', re.compile(r'中华人民共和国主席令|主席令\s*[〔\[（(]?\s*第?\s*[一二三四五六七八九十百零\d]+')),
    ('国务院令', re.compile(r'国务院令\s*[〔\[（(]?\s*第?\s*[一二三四五六七八九十百零\d]+')),
    ('中央军委令', re.compile(r'(?:中央军事委员会|中央军委)(?:主席)?令')),
    ('部委令', re.compile(r'[\u4e00-\u9fa5]{2,14}(?:(?:部|总局|总署|署|委员会|局|行)(?:[、,，\s]*[\u4e00-\u9fa5]{2,14}(?:部|总局|总署|署|委员会|局|行))*)令\s*(?:[〔\[（(]?\s*20\d\d\s*[〕\]）)年]?\s*)?第?\s*[一二三四五六七八九十百零\d]+')),
    ('地方人大常委会公告', re.compile(r'(?:人民代表大会常务委员会|人大常委会)公告|公告\s*[（(〔\[]?\s*第?\s*[一二三四五六七八九十百零\d]+\s*号')),
    ('地方政府令', re.compile(r'[\u4e00-\u9fa5]{2,12}(?:省|自治区|市|自治州|县)?人民政府令')),
]


def title_form(title):
    """仅按标题体裁判定文件性质，返回 regulation/decision/opinion/notice/plan/report/party/other。"""
    t = (title or '').strip()
    if not t:
        return 'other'
    if PARTY_TITLE.search(t):
        return 'party'
    # 新闻/栏目/新媒体标题不是法规名（“码住”“要立法”“法律法规丨”等）
    if (NEWS_TITLE.search(t) or '丨' in t or '｜' in t
            or re.search(r'码住|要立法|新规定|一图|速看|收藏|重磅|最新|解读|观察|盘点|点赞|划重点', t)):
        return 'other'
    if DECISION_TITLE.search(t):
        return 'decision'
    if OPINION_TITLE.search(t):
        return 'opinion'
    if NOTICE_TITLE.search(t):
        return 'notice'
    if PLAN_TITLE.search(t):
        return 'plan'
    if REPORT_TITLE.search(t):
        return 'report'
    if REG_TITLE.search(t):
        return 'regulation'
    return 'other'


def detect_promulgation(title, blocks):
    """识别公布形式/文号：主席令、国务院令、中央军委令、部委令、地方人大常委会公告、地方政府令。"""
    head = _flat((title or '') + '\n' + '\n'.join(b.get('x', '') for b in (blocks or [])[:12]))[:4000]
    for form, pat in DOCNO_RULES:
        m = pat.search(head)
        if m:
            return form, m.group(0)[:50]
    if re.search(r'人民代表大会常务委员会|人大常委会', head):
        return '人大常委会（正文未带公告号）', ''
    if re.search(r'(?:省|自治区|自治州|市|县)人民政府', head):
        return '人民政府（正文未带政府令号）', ''
    return '未见发布文号', ''


def _promulgation_ok(form, level, source):
    """发布形式与效力层级是否匹配（地方性法规须人大常委会公告/人大来源）。"""
    level = level or ''
    src = source or ''
    if form in ('主席令',) and ('地方' in level or '人大' in src):
        return False, '主席令属法律，与地方性法规来源冲突'
    if form == '国务院令' and ('地方性法规' in level and '人大' in src):
        return False, '国务院令属行政法规，非地方性法规'
    if form == '中央军委令' and '军事法规' not in level:
        return False, '中央军委令属军事法规，与当前层级不符'
    if form == '未见发布文号':
        # 官网人大/政府/部委来源且正文完整时可放宽，但标注待核
        if (any(k in src for k in ('人大', '国防部', '政府', '司法部', '国务院', '部', '委', '局', '署', '行'))
                or '军委' in src or '规章' in level):
            return True, '来源为官方网站，但正文未见公告/令文号，待核'
        return False, '无发布机关与文号，无法确认法规效力'
    return True, ''


def fresh_floor(today=None):
    """新增规范围：默认当年 1 月 1 日（可用环境变量 LAW_MIN_DATE=YYYY-MM-DD 覆盖）。"""
    fixed = (os.environ.get('LAW_MIN_DATE') or '').strip()
    if re.fullmatch(r'20\d\d-\d\d-\d\d', fixed):
        return fixed
    y = (today or datetime.date.today().isoformat())[:4]
    try:
        y = int(y)
    except Exception:
        y = datetime.date.today().year
    return f'{y}-01-01'


def is_within_window(date, today=None):
    """公布日期须落在新增窗口内（否则视为旧法/旧文件，不算新法规）。"""
    d = (date or '').strip()
    if not re.fullmatch(r'20\d\d-\d\d-\d\d', d):
        return False
    return d >= fresh_floor(today)


_MAIN_TITLES = None


def load_main_titles():
    """读取内置主库（index.html 的 __DATA_B64）标题集合，用于判断是否开源库中已有。"""
    global _MAIN_TITLES
    if _MAIN_TITLES is not None:
        return _MAIN_TITLES
    titles = set()
    try:
        p = os.path.join(ROOT, 'web', 'index.html')
        html_s = io.open(p, encoding='utf-8', errors='ignore').read()
        m = re.search(r'window\.__DATA_B64="([^"]+)"', html_s)
        if m:
            import base64, gzip
            d = json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8'))
            laws = d.get('laws') if isinstance(d, dict) else d
            for x in laws or []:
                if isinstance(x, list) and x and isinstance(x[0], str):
                    titles.add(x[0])
                elif isinstance(x, dict) and (x.get('name') or x.get('title')):
                    titles.add(x.get('name') or x.get('title'))
    except Exception:
        pass
    _MAIN_TITLES = {title_key(t) for t in titles if t}
    return _MAIN_TITLES


def in_main_db(title):
    k = title_key(title)
    if not k:
        return False
    mt = load_main_titles()
    if not mt:
        return False
    if k in mt:
        return True
    core = re.sub(r'^(?:[\u4e00-\u9fa5]{2,10}(?:省|自治区|市|自治州))', '', k)
    return bool(core and core in mt)


def judge_doc(title, blocks, date='', level='', source='', today=None):
    """统一裁决：返回 (是否可入法规库, 原因/说明, 元信息)。

    规则（按顺序）：
      1. 标题体裁必须是法规（条例/规定/办法/细则/规则/解释/法等），决定/决议/意见/通知/规划/报告一律剔除；
      2. 正文须含 ≥2 处「第×条/第×章」；
      3. 公布日期必须落在新增窗口（默认本年度）内，否则是旧法/旧文件；
      4. 公布形式须符合层级（人大公告/政府令/部委令/国务院令/中央军委令/主席令）。
    """
    form = title_form(title)
    if form != 'regulation':
        return False, f'非法规体裁：{FORM_LABELS.get(form, form)}', {'code': 'non_regulation', 'form': form}
    if JUNK_TITLE.search(title or ''):
        return False, '人事任免/会议程序/预算规划类文件，非法规', {'code': 'junk'}
    if NEWS_TITLE.search(title or ''):
        return False, '新闻标题句式', {'code': 'news_title'}
    text = _flat('\n'.join(b.get('x', '') for b in (blocks or [])))
    n = len(ARTICLE_CLAUSE.findall(text))
    if n < 2:
        return False, f'条文数仅 {n} 条，不构成法规全文', {'code': 'short_text'}
    if not date:
        return False, '缺少公布日期，无法判定是否新增法规', {'code': 'no_date'}
    if not is_within_window(date, today):
        return False, f'公布日期 {date} 早于 {fresh_floor(today)}，不属新增法规（历史/旧法）', {'code': 'stale', 'date': date}
    prom, ev = detect_promulgation(title, blocks)
    okp, pnote = _promulgation_ok(prom, level, source)
    if not okp:
        return False, f'{pnote}（检出：{prom}{"·" + ev if ev else ""}）', {'code': 'promulgation', 'prom': prom}
    note = pnote
    if prom == '未见发布文号':
        note = '来源为官网，正文未见公告/令文号（待元典核验）'
    return True, note, {'code': 'ok', 'prom': prom, 'docNo': ev, 'inMain': in_main_db(title), 'date': date}


def quality_gate(title, blocks, kind, url='', date='', level='地方性法规', source='', today=None):
    """收录质量闸门：只收法规全文；决定/决议/意见/通知/规划与旧日期文件一律剔除。"""
    if kind in ('news', 'unknown'):
        return False, '新闻通稿或无法确认正文性质，非法规'
    if kind in ('law_decision', 'non_regulation'):
        return False, f'非法规体裁：{FORM_LABELS.get(title_form(title), "决定/决议")}'
    ok, why, info = judge_doc(title, blocks, date=date, level=level, source=source, today=today)
    return ok, why


def purge_invalid_docs(items, mentions=None, today=None):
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
        info = {}
        if kind in ('news', 'unknown'):
            ok, reason, info = False, why, {'code': 'news'}
        elif kind == 'non_regulation':
            ok, reason, info = False, why, {'code': 'non_regulation'}
        else:
            date = x.get('date') or pub_from_notice(blocks) or ''
            ok, reason, info = judge_doc(title, blocks, date=date, level=x.get('level', '地方性法规'),
                                         source=x.get('source', ''), today=today)
            if ok:
                iok, inote = verify_issuer(title, blocks, x.get('level', '地方性法规'), x.get('source', ''), kind)
                if not iok:
                    ok, reason, info = False, inote, {'code': 'issuer'}
                else:
                    x['issuerNote'] = inote
                    x['promulgation'] = info.get('prom', '')
                    x['inMain'] = info.get('inMain')
        if ok:
            x['title'] = title
            kept.append(x)
        else:
            removed.append({'title': title, 'reason': reason, 'code': info.get('code', 'other'),
                            'date': x.get('date', ''), 'source': x.get('source', '')})
            # 只有新闻/无法确认性质的条目才转元典核验；决定/旧日期等清晰类型不浪费配额
            if mentions is not None and info.get('code') in ('news', 'news_title', 'no_date'):
                mentions.append({'name': mentioned or title, 'title': title,
                                 'source': x.get('source', ''), 'url': url,
                                 'date': x.get('date', ''), 'reason': reason, 'kind': 'verify'})
    return kept, removed


def classify_doc(title, raw_title, blocks, url=''):
    """判定页面内容性质：法规全文 / 法规性决定 / 新闻通稿 / 不确定。

    返回 (kind, reason, mentioned)：
      - kind: 'law_fulltext' | 'law_decision' | 'news' | 'unknown'
      - mentioned: 从新闻标题/正文抽出的法规正式名称（供后续检索核实与元典兜底）
    """
    form = title_form(title)
    if form in ('decision', 'opinion', 'notice', 'plan', 'report', 'party'):
        return 'non_regulation', f'非法规体裁：{FORM_LABELS.get(form, form)}', ''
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
PUB_PAT = re.compile(r'于?\s*(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日(?:通过|批准|修订|修正|公布|发布)')
DATE_LINE = re.compile(r'^\s*(20\d{2})年(\d{1,2})月(\d{1,2})日\s*$')
# 废止关系：「……《上海市出租汽车管理条例》同时废止」/「废止《某条例》」
REPEAL_PAT = re.compile(r'《([^《》]{4,80})》[^。；\n]{0,40}?(?:同时|一并|予以|即行)?废止')
REPEAL_PAT2 = re.compile(r'废止《([^《》]{4,80})》')


PUB_DECREE = re.compile(r'(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日[^。；\n]{0,120}?令\s*(?:[〔\[（(]?\s*20\d\d\s*[〕\]）)年]?\s*)?第?\s*[一二三四五六七八九十百零\d]+\s*号\s*(?:公布|发布)')


def pub_from_notice(blocks):
    """从人大常委会公告/政府令中提取真正的公布日期（通过或签署日期）。"""
    for b in (blocks or [])[:6]:
        m = PUB_DECREE.search(b.get('x', ''))
        if m:
            d = _valid_date(m.group(1), m.group(2), m.group(3))
            if d:
                return d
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


# ===== 正文文字筛选：剔除导航、网页栏目、新闻链接、解读与署名行 =====
NAV_START = re.compile(r'^(当前位置|所在位置|您当前的位置|首页\s*[>＞»]|通知公告\s*[>＞»])')
META_LINE = re.compile(r'^(来源|编\s*辑|责\s*编|主\s*编|审\s*核|校\s*对|初\s*审|复\s*审|终\s*审|责任编辑|发布时间|发布日期|作者|供稿)[\s:：]')
SECTION_NOISE = re.compile(r'^(图片新闻|人大要闻|专题报道|人大工作|最新动态|工作动态|通知公告|媒体聚焦|相关新闻|相关文章|相关链接|相关法规|相关文件|延伸阅读|友情链接|网站地图|主办单位|版权所有|相关解读|政策解读|法规解读|要闻|新闻中心|权威发布|数说人大|代表行动|理论学习)')
COMMENT_ART = re.compile(r'^\s*(?:-->|<!--|/\*|\*/|</?[a-z]+[^>]*>|\}\s*$)', re.I)
ART_RE = re.compile(r'^第\s*[一二三四五六七八九十百零〇\d]+\s*条')
CHAP_RE = re.compile(r'^第\s*[一二三四五六七八九十百零〇\d]+\s*[章节]')
ITEM_RE = re.compile(r'^[（(]\s*[一二三四五六七八九十百零〇\d]+\s*[)）]')
DUP_SUMMARY = re.compile(r'第\s*[一二三四五六七八九十百零〇\d]+\s*条')
URL_LINE = re.compile(r'^https?://\S+$')

def is_drop_line(t):
    s = t.strip()
    if not s: return True
    if NAV_START.match(s) or URL_LINE.match(s) or re.match(r'^_{5,}$', s): return True
    if META_LINE.match(s) and len(s) <= 40: return True
    return False

def is_cut_marker(t):
    s = t.strip()
    if ART_RE.match(s) or CHAP_RE.match(s) or ITEM_RE.match(s): return False
    if len(s) <= 24 and SECTION_NOISE.match(s): return True
    if len(s) <= 60 and (re.match(r'^——.*解读\s*$', s) or re.match(r'^《.+》解读\s*$', s)): return True
    if len(s) <= 60 and re.search(r'(答记者问|发布《[^》]+》|政策解读|负责人就《)', s): return True
    return False

FINAL_ART = re.compile(r'本(?:条例|办法|规定|法)\s*自.{0,30}施行')


def clean_blocks(blocks):
    """统一正文去噪（官方源 / 元典兜底 / 自定义源共用）。

    删网页署名（编 辑 / 责 编 / 责任编辑 / 来源）、栏目导航（相关文章 / 相关链接）、
    HTML 注释残余（-->），并在末条施行条款之后只保留合法条文，彻底剔除网页外壳。
    """
    if not blocks or len(blocks) < 3:
        return blocks
    texts = [b.get('x', '') if isinstance(b, dict) else str(b) for b in blocks]
    art_i = next((i for i, t in enumerate(texts) if ART_RE.match(t.strip())), -1)
    if art_i < 0:
        return blocks
    final_i = [i for i in range(art_i, len(texts)) if FINAL_ART.search(texts[i])]
    limit = (final_i[-1] + 1) if final_i else len(texts)
    out = []
    for i, t in enumerate(texts):
        s = t.strip()
        if i >= limit and not (ART_RE.match(s) or CHAP_RE.match(s) or ITEM_RE.match(s)):
            continue
        if COMMENT_ART.match(s) or is_drop_line(s):
            continue
        if len(s) <= 40 and (META_LINE.match(s) or SECTION_NOISE.match(s)):
            continue
        if re.match(r'^(相关链接|责任编辑|扫一扫|分享到|版权所有|网站地图|打印本页|关闭窗口|上一篇|下一篇)', s):
            continue
        out.append(dict(blocks[i], x=t) if isinstance(blocks[i], dict) else {'t': 'p', 'x': t})
    return out


def trim_body_blocks(blocks, tail_cut=None, final_article_cut=False):
    """轻量文字筛选：删导航/署名/URL/目录行，并按站点规则截断尾部解读，不裁剪正文段落。"""
    if not blocks or len(blocks) < 3:
        return blocks
    orig = [b.get('x', '') if isinstance(b, dict) else str(b) for b in blocks]
    drop = {i for i, t in enumerate(orig) if is_drop_line(t)}
    first_art_i = next((i for i, t in enumerate(orig) if ART_RE.match(t.strip())), -1)
    if first_art_i < 0:
        return blocks
    # 删除正文前部误抓的「整篇拼接摘要」段（目录+条文拼成一大段）
    if sum(1 for i, t in enumerate(orig) if i >= first_art_i and ART_RE.match(t.strip())) >= 3:
        for i in range(first_art_i):
            if len(orig[i]) > 300 and len(DUP_SUMMARY.findall(orig[i])) >= 3:
                drop.add(i)
    # 删除第一条之前的「目 录 + 第X章 …」目录行，保留法规标题、通过日期、公布令
    toc_start = next((i for i in range(first_art_i)
                      if re.match(r'^目\s*录\s*$', orig[i].strip())), -1)
    if toc_start >= 0:
        for i in range(toc_start, first_art_i):
            s = orig[i].strip()
            if re.match(r'^目\s*录\s*$', s) or (len(s) <= 24 and CHAP_RE.match(s)):
                drop.add(i)
    cut = len(orig)
    # 站点规则：截到末条施行条款（海南人大等把解读整篇附在正文后）
    if final_article_cut:
        last = [i for i in range(first_art_i, len(orig)) if FINAL_ART.search(orig[i])]
        if last:
            cut = min(cut, last[-1] + 1)
    # 站点规则：命中尾部「附：/相关解读/答记者问」标记则截断
    if tail_cut:
        for i in range(first_art_i + 1, len(orig)):
            if tail_cut.match(orig[i].strip()):
                cut = min(cut, i)
                break
    out = [(i, orig[i]) for i in range(len(orig)) if i not in drop and i < cut]
    if sum(1 for _, t in out if ART_RE.match(t.strip())) < 3 or sum(len(t) for _, t in out) < 200:
        return clean_blocks(blocks)
    return clean_blocks([dict(blocks[i], x=t) if isinstance(blocks[i], dict) else {'t': 'p', 'x': t} for i, t in out])



def extract_body(html, url, link_title=''):
    """只按该站已登记的正文容器提取，绝不套用通用模板。

    未登记 site-rules.json 规则的站点直接拒绝提取并记入 UNREGISTERED_HOSTS，
    强制「先探测站点结构 → 写匹配规则 → 再提取」流程。
    """
    soup = BeautifulSoup(html, 'html.parser')
    rule = site_body_rule(url)
    if not rule or not rule[0]:
        host = (urlparse(url).hostname or '').lower()
        if host:
            UNREGISTERED_HOSTS.add(host)
        return None   # 未登记规则或该站走专用 JSON/PDF 接口
    sels, excludes, tail_cut, final_cut = rule
    body = None
    for sel in sels:
        try:
            el = soup.select_one(sel)
            if el and len(re.sub(r'\s+', '', el.get_text())) > 220:
                body = el
                break
        except Exception:
            pass
    if not body:
        return None
    # 剔除容器内嵌的分享条、侧栏、相关新闻等噪声元素
    for sel in list(excludes) + ['.share', '.share-box', '.bdsharebuttonbox', '.related', '.rel-news',
                                 '.news-list', '.itemList_side', 'script', 'style']:
        try:
            for bad in body.select(sel):
                bad.decompose()
        except Exception:
            pass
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
    blocks = trim_body_blocks(blocks, tail_cut, final_cut)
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
                if len(t) >= 2 and not re.match(r'^[—–\-]\s*\d+\s*[—–\-]$', t):
                    is_h = bool(re.match(r'^第[一二三四五六七八九十百零]+条', t) or re.match(r'^第[一二三四五六七八九十百]+[章节]', t))
                    blocks.append({'t': 'h' if is_h else 'p', 'x': t})
        doc.close()
        chars = sum(len(b['x']) for b in blocks)
        if chars < 90:
            return None
        return {'title': link_title, 'date': date_from_url(url), 'blocks': blocks}
    except Exception:
        return None


NFRA_LIST = '/cn/static/data/DocInfo/SelectDocByItemIdAndChild/'
NFRA_DOC = '/cn/static/data/DocInfo/SelectByDocId/'


def extract_nfra(url, link_title=''):
    """国家金融监督管理总局全文静态 JSON：docClob 正文 + caption 公布/施行依据。"""
    try:
        j = json.loads(get(url))
        d = j.get('data') or {}
        title = clean_law_title(d.get('docTitle') or link_title)
        cap = re.sub(r'\s+', ' ', d.get('caption') or '').strip()
        clob = d.get('docClob') or ''
        soup = BeautifulSoup(clob, 'html.parser')
        blocks = []
        if cap:
            blocks.append({'t': 'p', 'x': cap})
        for el in soup.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li']):
            t = re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip()
            if len(t) < 2 or PDF_CHROME.search(t):
                continue
            is_h = (el.name in ('h1', 'h2', 'h3', 'h4')
                    or bool(re.match(r'^第[一二三四五六七八九十百零\d]+条', t))
                    or bool(re.match(r'^第[一二三四五六七八九十百]+[章节]', t)))
            blocks.append({'t': 'h' if is_h else 'p', 'x': t})
        if sum(len(b['x']) for b in blocks) < 90:
            return None
        doc_id = re.search(r'data_docId=(\d+)', url)
        page_url = ('https://www.nfra.gov.cn/nfra/#/cn/rulesDetail/' + doc_id.group(1)) if doc_id else ''
        return {'title': title, 'date': norm_date((d.get('publishDate') or '')[:10]),
                'blocks': blocks, 'pageUrl': page_url}
    except Exception:
        return None


def discover(html, base):
    # 国家金融监督管理总局规章库：静态 JSON 列表（data.rows），逐条指向全文 JSON
    if NFRA_LIST in base:
        try:
            j = json.loads(html)
            out = []
            for r in (j.get('data') or {}).get('rows') or []:
                doc_id = r.get('docId')
                raw_t = re.sub(r'\s+', ' ', (r.get('docTitle') or r.get('docSubtitle') or '')).strip()
                t = clean_law_title(raw_t)
                if not doc_id or not t:
                    continue
                out.append({'title': t, 'raw_title': raw_t,
                            'url': 'https://www.nfra.gov.cn/cn/static/data/DocInfo/SelectByDocId/data_docId=%s.json' % doc_id})
            return out
        except Exception:
            return []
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
    # 列表页链接正则（若该站已登记）：只保留符合该站栏目结构的详情页
    lp = site_extract_policy(urls[0]) if urls else None
    list_re = re.compile(lp['listLinkRe'], re.I) if lp and lp.get('listLinkRe') else None
    if list_re:
        links = [l for l in links if list_re.search(l['url'])]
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
            pol = site_extract_policy(l['url'])
            if NFRA_DOC in l['url'] or (pol and pol['type'] == 'json' and '.json' in l['url'].lower()):
                if not pol or pol['type'] != 'json':
                    UNREGISTERED_HOSTS.add((urlparse(l['url']).hostname or '').lower())
                    errs.append(f'未登记 JSON 站点规则: {l["url"][:60]}')
                    continue
                d = extract_nfra(l['url'], l['title'])
            elif pdfu:
                pdf_pol = site_extract_policy(pdfu)
                if not pdf_pol or pdf_pol['type'] != 'pdf':
                    UNREGISTERED_HOSTS.add((urlparse(pdfu).hostname or '').lower())
                    errs.append(f'未登记 PDF 站点规则: {pdfu[:60]}')
                    continue
                d = extract_pdf(pdfu, l['title'])
            else:
                d = extract_body(get(l['url']), l['url'], l['title'])
            if not d:
                continue
            _rule = site_body_rule(l['url'])
            d['blocks'] = trim_body_blocks(d.get('blocks') or [],
                                           _rule[2] if _rule else None,
                                           _rule[3] if _rule else False)
            title = clean_law_title(d['title']) or clean_law_title(l['title'])
            if not title:
                continue
            kind, why, mentioned = classify_doc(title, l.get('raw_title') or l['title'], d['blocks'], l['url'])
            if kind == 'non_regulation':
                continue   # 决定/决议/意见/通知/规划等：明确不是法规，不占元典配额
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
            early_pub = pub_from_notice(d['blocks']) or d['date'] or ''
            qok, qwhy = quality_gate(title, d['blocks'], kind, l['url'], date=early_pub,
                                     level=level, source=name)
            if not qok:
                continue   # 体裁/日期/文号不符：直接剔除，不再当“新闻提及”消耗配额
            ok, issuer_note = verify_issuer(title, d['blocks'], level, name, kind)
            if not ok:
                mentions.append({'name': mentioned or title, 'title': title, 'source': name,
                                 'url': l['url'], 'date': d['date'] or '', 'reason': issuer_note})
                continue
            d['title'] = title
            detected_issuer, real_level, _ = detect_issuer(title, d['blocks'])
            pub = pub_from_notice(d['blocks']) or d['date'] or ''
            eff = extract_effective(d['blocks'], pub)
            # 修正后重新公布的全文常沿用原条例施行日，会出现「施行早于公布」；按公布日标注
            if eff and pub and eff < pub:
                eff = pub
            items.append({
                'title': title, 'date': pub, 'from': eff, 'status': law_status(eff, pub, ''),
                'source': name, 'url': d.get('pageUrl') or l['url'],
                'level': real_level or level, 'key': 'CUSTOM/' + re.sub(r'\W+', '', name) + '/' + h,
                'blocks': d['blocks'], 'issuer': detected_issuer, 'issuerNote': issuer_note
            })
        except Exception as e:
            errs.append(f'{l["title"][:20]}: {str(e)[:40]}')
    return name, items, len(dedup), errs, mentions


def write_quality_report(all_dropped, kept, generated=None, extra=None):
    """写出数据核验报告：逐条记录剔除原因与保留统计，便于追溯。"""
    import collections
    generated = generated or datetime.datetime.now().strftime('%Y-%m-%d')
    # 与上一版报告合并，保留历史已清空条目，便于追溯（同一标题+原因只记一次）
    qpath = os.path.join(ROOT, 'web', 'quality-report.json')
    prev_items = []
    if os.path.exists(qpath):
        try:
            prev_items = json.loads(io.open(qpath, encoding='utf-8').read()).get('items', [])
        except Exception:
            prev_items = []
    merged, mseen = [], set()
    for d in list(prev_items) + list(all_dropped):
        k = (d.get('title') or '') + '|' + (d.get('code') or '')
        if k in mseen:
            continue
        mseen.add(k)
        merged.append(d)
    cnt = collections.Counter(d.get('code', 'other') for d in merged)
    labels = {'non_regulation': '决定/决议/意见/通知/规划等非法规体裁', 'stale': '公布日期早于新增窗口（旧法/旧文件）',
              'no_date': '缺少公布日期', 'short_text': '条文不足（非法规正文）', 'promulgation': '发布形式/文号与层级不符',
              'issuer': '发布机关校验不符', 'junk': '人事任免/会议程序/预算规划', 'news': '新闻通稿',
              'news_title': '新闻标题', 'other': '其他'}
    needs = [{'name': x.get('title', ''), 'date': x.get('date', ''), 'source': x.get('source', ''),
              'url': x.get('url', ''), 'reason': '未能从正文确认发布文号（人大公告/政府令），待元典核验',
              'kind': 'verify'}
             for x in (kept or []) if (x.get('promulgation') or '').startswith('未见发布文号')]
    rep = {'generated': generated, 'kept': len(kept), 'dropped': len(all_dropped),
           'totalDropped': len(merged),
           'byCode': [{'code': k, 'label': labels.get(k, k), 'count': v} for k, v in cnt.most_common()],
           'windowStart': fresh_floor(generated), 'needsYuandian': needs,
           'items': merged[:800]}
    if extra:
        rep.update(extra)
    p = os.path.join(ROOT, 'web', 'quality-report.json')
    io.open(p, 'w', encoding='utf-8').write(json.dumps(rep, ensure_ascii=False, indent=2))
    print('核验报告:', '保留 %d 条，剔除 %d 条 → %s' % (len(kept), len(all_dropped),
          ', '.join('%s:%d' % (labels.get(k, k), v) for k, v in cnt.most_common())))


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
    write_quality_report(removed, kept)
    # 同步清理 news-mentions 中的决策/意见/通知类误收候选
    if os.path.exists(MENTIONS_PATH):
        try:
            md = json.loads(io.open(MENTIONS_PATH, encoding='utf-8').read())
            mitems = md.get('items', [])
            mkept = [m for m in mitems if title_form(m.get('name') or '') == 'regulation']
            if len(mkept) != len(mitems):
                md['items'], md['count'] = mkept, len(mkept)
                io.open(MENTIONS_PATH, 'w', encoding='utf-8').write(json.dumps(md, ensure_ascii=False))
                print(f'清理待核验候选：{len(mitems)} -> {len(mkept)} 条')
        except Exception:
            pass
    print(f'已清空 {len(removed)} 条错误识别条目，保留 {len(kept)} 条')
    for r in removed[:20]:
        print('  -', r['title'][:60], '|', r['reason'][:50])


def check_rules(sources):
    """离线核查：列出 custom-sources.json 中尚未登记站点结构规则的源。"""
    missing, ok = [], []
    for s in sources:
        urls = s.get('urls') or ([s['url']] if s.get('url') else [])
        host = (urlparse(urls[0]).hostname or '').lower() if urls else ''
        pol = next((p for p in SITE_POLICIES if host == p['host'] or host.endswith('.' + p['host'])), None)
        if pol:
            ok.append((s['name'], pol['host'], pol['type']))
        else:
            missing.append((s['name'], host))
    print('规则登记核查：已登记 %d 源，未登记 %d 源' % (len(ok), len(missing)))
    for name, host in missing:
        print('  未登记：%s (%s) -> 请先运行 python3 tools/probe_site.py --source "%s"' % (name, host, name))
    return missing


def main():
    if '--purge-only' in sys.argv:
        return purge_only()
    conf = json.loads(io.open(CONF, encoding='utf-8').read())
    sources = conf.get('sources', [])
    if '--check-rules' in sys.argv:
        return check_rules(sources)
    all_items, status, all_mentions = [], [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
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
    kept_prev, dropped_prev = purge_invalid_docs(prev, all_mentions, today=datetime.date.today().isoformat())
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
    uniq, dropped_final = purge_invalid_docs(uniq, all_mentions, today=datetime.date.today().isoformat())
    if dropped_final:
        print(f'写盘前复核：再清空 {len(dropped_final)} 条非法规条目')
    # 效力核验：公布日期（公告口径）、施行日期、未生效状态，以及条文明确废止旧法的关系
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    for x in uniq:
        pub = pub_from_notice(x.get('blocks') or []) or x.get('date') or ''
        x['date'] = pub
        eff = extract_effective(x.get('blocks') or [], pub) or x.get('from') or ''
        if eff and pub and eff < pub:
            eff = pub
        x['from'] = eff
        x['status'] = law_status(x.get('from') or '', pub, today)
        prom, ev = detect_promulgation(x['title'], x.get('blocks') or [])
        x['promulgation'] = prom
        x['inMain'] = in_main_db(x['title'])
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
    # 全文修复补丁：人工修订中带 blocks 的条目并入 custom-delta.json。
    # v1.0.5~v1.0.10 的 applyRevision 不处理 blocks，仅此通道会把全文写入 FT[key]，
    # 保证旧版启动/点更新后即可离线阅读全文，不再因 URL 拼接 404 而无全文。
    extra_path = os.path.join(ROOT, 'web', 'revision-extra.json')
    if os.path.exists(extra_path):
        try:
            extra = json.loads(io.open(extra_path, encoding='utf-8').read())
            exists = {x.get('key') for x in uniq}
            for u in extra.get('upserts', []) or []:
                if not isinstance(u, dict) or not u.get('blocks') or not u.get('key'):
                    continue
                if u['key'] in exists:
                    continue
                uniq.append({'title': u.get('title', ''), 'date': u.get('date', ''),
                             'from': u.get('from', ''), 'status': u.get('status', 'current'),
                             'level': u.get('level', ''), 'key': u['key'],
                             'source': u.get('source', '全文修复补丁'),
                             'url': u.get('url', ''), 'blocks': u['blocks']})
                exists.add(u['key'])
        except Exception as e:
            print('合并全文修复补丁失败：', e)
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
        nm = (m.get('name') or '').strip()
        k = title_key(nm) + '|' + (m.get('url') or '')
        if k in mseen or not nm or title_form(nm) != 'regulation':
            continue   # 只保留新闻中提及的真正法规名，决定/意见/通知等不再入队
        mseen.add(k)
        mentions.append(m)
    io.open(MENTIONS, 'w', encoding='utf-8').write(
        json.dumps({'generated': today, 'count': len(mentions), 'items': mentions}, ensure_ascii=False))
    ok_sites = sum(1 for s in status if s['ok'] > 0)
    for x in uniq:
        if (x.get('promulgation') or '').startswith('未见发布文号'):
            all_mentions.append({'name': x['title'], 'title': x['title'], 'source': x.get('source', ''),
                                 'url': x.get('url', ''), 'date': x.get('date', ''),
                                 'reason': '未能确认发布文号，待元典核验', 'kind': 'verify'})
    write_quality_report(dropped_prev + dropped_final, uniq,
                         extra={'sources': len(sources), 'sourcesOk': ok_sites})
    if UNREGISTERED_HOSTS:
        print('以下站点未登记站点结构规则，已拒绝提取（请先探测并登记 site-rules.json）：')
        for h in sorted(UNREGISTERED_HOSTS):
            print('  - %s -> python3 tools/probe_site.py --url <该站详情页URL>' % h)
    print(f'完成：{ok_sites}/{len(sources)} 站成功，共 {len(uniq)} 部法规，{os.path.getsize(OUT)} bytes')


if __name__ == '__main__':
    main()
