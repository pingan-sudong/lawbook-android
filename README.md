# 中国法律手册 · WebView 版

> **命名隔离说明**：本项目位于分支 `lawmanual-webview`，包名 `com.sudong.lawmanual`，安装包 `lawmanual-webview-v*.apk`。
> 同一仓库 `main` 分支是另一套独立的「中国法律手册 · 原生 Java 版」（`com.lawbook.android`，`lawbook-android-v*.apk`），两者互不覆盖、互不共用更新清单、页面与产物命名。

基于 [RanKKI/LawRefBook（中国法律快查手册）](https://github.com/RanKKI/LawRefBook) 的数据与产品思路，仿法答网交互结构、采用独立深酒红 `#8B1A1A` 配色的**单文件网页版 + Android WebView 版**。

- 上游许可：[LICENSE-UPSTREAM](./LICENSE-UPSTREAM)（Anti 996 License 原文，原样保留）
- 致谢与归属：[NOTICE.md](./NOTICE.md)
- 项目思路与设计说明：[PROJECT-DESIGN.md](./PROJECT-DESIGN.md)

## 功能概览

| 模块 | 说明 |
| --- | --- |
| 全库浏览 | 约 3.6 万部法规逐条列表 + 分页，按法律 / 行政法规 / 司法解释 / 部门规章 / 地方性法规 / 司法案例分类 |
| 全文获取 | 全文内置；缺失时优先从 lawrefbook 在线版拉取并缓存，仍缺失则提示并跳转发布机关官方页面 |
| 每日静默更新 | 打开即后台增量同步，顶部显示「正在更新…」，不阻塞阅读；新法即时可搜可读 |
| APP 版本更新 | 与法规数据更新分离：`version.json` 为线上真相源（raw 优先、Pages 兜底），**系统自动推送提示**（同版本只提示一次）+ **「检查版本更新」手动检查**；点击后下载 APK 到 `Download/中国法律手册` 并弹系统安装确认，不静默安装 |
| 新法通知 | 铃铛入口 + 未读角标 + 上方居中下拉气泡；看过一次不再自动弹出；**实际阅读后**条目自动从通知/更新列表消失 |
| 官方数据源 | 国家法律法规数据库、中国人大网、最高人民法院、最高人民检察院、中国政府网、全国 31 个省级人大官网，以及用户自定义网址 |
| 自定义数据源 | 81 个官方源；每个源先探测真实网站结构、按站点独立登记正文选择器/正则，再提取法规全文，禁止通用模板套用 |
| 导出 | Markdown 与**文字型 PDF**：从数据库文字按 GB/T 9704-2012《党政机关公文格式》重排生成，可选中复制，非页面截图 |
| 下载与缓存 | 下载三通道环境检测（原生桥 / 系统浏览器 / 微信 QQ 应用内如实提示，不谎报下载）；全文缓存 IndexedDB → localStorage → 在线重建三级兜底 |
| 多端适配 | 手机 / iPad / 桌面三端响应式（768px 断点覆盖 iPad 竖屏两列），字号四档可调；启动图标中间为「法律手册」四字，内容页不显示四字 logo |

## 更新策略：官方源优先，元典仅作最后兜底

```
31 省人大官网 + 用户自定义源
        ↓
国家法律法规数据库 / 最高法 / 最高检 / 国务院 / 全国人大
        ↓
仅当官方源出现正文缺口或全部不可用时
  → 元典开放平台限量补缺（近 3 天、最多 3 部、积分 ≤ 25、串行 3 秒）
        ↓
统一内嵌数据包 → 单文件网页 / APK
```

- **无缺口时零调用元典**，不消耗免费配额，也不存在限流风险。
- **熔断保护**：触发 HTTP 429 自动冷却 3 天；连续 2 次失败（超时 / 5xx / 网络异常）冷却 7 天；冷却期内不发起任何请求。
- **阶段隔离**：任一路数据源异常都不会影响其它官方源的同步结果。
- **用户自填 Key**：App 内可填自己的元典 API Key，仅保存在本机，不上传；同样遵循「官方源有缺口才自动补缺」，设置页显示上次补缺时间、新增部数、消耗积分与失败原因，补入后同步到顶部提示与新法铃铛。

## 法规质量闸门与效力核验

- **标题清洗**：剥离来源站点/栏目后缀，从新闻书名号中抽取正式法规名，纯新闻、草案、截断标题一律丢弃。
- **新闻/法规判定**：按条文密度（「第×条」「第×章」）、决定/决议结构、新闻句式与栏目 URL 判定内容性质；正文无条文或为通稿的只记入 `news-mentions.json`，不入库。
- **发布机关与文号校验**：按《立法法》《规章制定程序条例》区分公布形式——法律为主席令，行政法规为国务院令，军事法规为中央军委令，部门规章为部委令，地方性法规为省/设区市人大常委会公告（第×号），地方政府规章为省/设区市人民政府令（第×号）；来源与机关冲突时拒绝入库。
- **体裁区分（法规 vs 文件）**：只收「条例/规定/办法/细则/规则/准则/章程/解释/法」等法规全文；**决定、决议、意见、通知、公告、批复、规划、计划、方案、报告、说明、工作规则**等一律剔除，不再作为法规入库（`title_form()` / `judge_doc()`）。
- **新增窗口**：公布日期早于当年 1 月 1 日（可用 `LAW_MIN_DATE=YYYY-MM-DD` 调整）的条目视为历史/旧法，不属新增法规；开源主库（内置 `__DATA_B64`）是否已有同名法规记入 `inMain`。
- **核验报告与元典兜底**：每次清洗生成 `web/quality-report.json`，逐条记录剔除原因（决定/决议、旧日期、文号不符、条文不足等）；正文未见发布文号的人大官网条例列入 `needsYuandian`，由 `resolve_mentions.py` 用元典 `rh_fg_search/detail` 限量核验（每日最多 3 个名称、积分上限与熔断不变），元典查无则判为非法规。
- **效力核验**：从公告/附则提取施行日期，未到施行日标「尚未生效」；新法条文明确「《旧法》同时废止」时，在内置主库中把旧法同步标为「已废止」（`custom-delta.json` 的 `repeals` 字段）。
- **自动清空错误识别**：`custom_sources.py` 的 `purge_invalid_docs()` 在每次更新时复核上一版与新版条目，删除新闻通稿、栏目页、人事程序件、PDF 界面文本；App 端 `lawDocLooksLikeLaw()` 在启动/更新时对内置包与本地缓存执行同样清理，旧版误收条目自动消失。也可单独运行 `python3 tools/custom_sources.py --purge-only`。
- **国防部官方源**：`custom-sources.json` 已加入国防部「权威发布/法律法规」栏目，仅收录带条文且发布机关校验通过的中央军委令/国务院令全文，新华社通稿自动拦截。

## 新增自定义数据源：先探测站点结构，再按站点写规则

各官网 HTML 结构差异极大（湖北人大正文在 `#endtext`、上海人大在 `.article-nr`、住建部在 `.gz-page-content`、福建人大发 PDF 附件、金融监管总局走静态 JSON），**绝不能用同一套选择器/正则统一提取**——否则新闻通稿、导航、署名、解读会混入法条前后。

因此新增或调整任何自定义源，必须按以下四步执行，**缺一不可**：

1. **获取网站结构**：
   ```bash
   python3 tools/probe_site.py --source "<源名称>"          # 或 --list <列表页URL> / --url <详情页URL>
   ```
   工具会抓取真实页面，输出列表页链接路径模式、正文容器候选（CSS 选择器、条文数、字数、首尾噪声、首末段预览）、尾部截断正则与试提取结果，报告保存到 `tools/site-probes/<host>.json`。
2. **按该站结构写匹配规则**：对照探测报告在 `site-rules.json` 的 `rules` 中按 `host + pathRe` 登记该站专属规则：
   - `type`：`html` / `pdf` / `json`；
   - `selectors`：该站正文容器选择器（按优先级，只认精确节点，不回退通用打分）；
   - `excludes`：容器内需剔除的侧栏/分享/相关新闻选择器；
   - `tailCut` / `finalArticleCut`：尾部「相关解读 / 答记者问 / 附」截断正则或截到末条施行条款；
   - `listLinkRe`：该站栏目详情页链接正则（可选）。
3. **试提取校验**：
   ```bash
   python3 tools/probe_site.py --verify <详情页URL>
   python3 tools/custom_sources.py --check-rules
   ```
   确认首段无「当前位置/来源/新闻」、末段是末条施行条款、条文数与质量闸门通过。
4. **入库抓取**：校验通过后，才把源加入 `custom-sources.json` 参与 `tools/custom_sources.py` 每日抓取。

**强制门禁**：`custom_sources.py` 只按 `site-rules.json` 提取；未登记站点结构规则的 URL（HTML/PDF/JSON 均适用）一律拒绝提取并在运行日志中列出待探测主机，不再回退通用 `BODY_CANDS` 模板。目前 81 个源中已有 18 个完成探测登记，其余 63 个需按上述流程逐个探测后再启用。

## 目录结构

```
├── web/index.html                          # 完整单文件网页版（数据、字体、库内联）
├── tools/
│   ├── daily_update.py                     # 每日更新总入口（官方源优先 → 元典兜底 → 内嵌）
│   ├── probe_site.py                       # 站点结构探测与规则校验（新增自定义源第一步）
│   ├── site-rules.json                     # 按站点登记的正文容器/正则规则表（提取门禁依据）
│   ├── site-probes/                        # 各站点结构探测报告样例
│   ├── custom_sources.py                   # 官方源抓取、按站点规则提取与日期校准
│   ├── custom-sources.json                 # 81 个官方源配置
│   ├── embed_custom.py                     # 将法规包 gzip+base64 内嵌进单文件网页
│   ├── yuandian.py                         # 元典开放平台限量补缺与熔断
│   ├── crawl_official.py / crawl_npc.py    # 官方站点列表解析
│   ├── fetch_official_fulltext.py          # 官方 HTML 正文提取
│   └── pdf_attachment.py                   # 官方 PDF 附件解析
├── .github/workflows/lawmanual-webview-daily.yml  # 每日 08:00（北京时间）定时同步
├── android/                                # Android WebView 壳工程（包名 com.sudong.lawmanual）
├── LICENSE-UPSTREAM                        # 上游 Anti 996 License 原文
└── NOTICE.md                               # 致谢、数据来源与合规声明
```

## 每日更新与构建

GitHub Actions 每天北京时间 08:00 检出 `lawmanual-webview` 分支，安装 `pymupdf` 后运行 `python3 tools/daily_update.py`；有新增法规时自动提交并推送到本分支，GitHub Pages 随之更新。本地运行方式相同：

```bash
pip install pymupdf
python3 tools/daily_update.py                 # 完整流程
python3 tools/daily_update.py --no-yuandian   # 强制跳过元典，仅官方源
python3 tools/yuandian.py reset               # 手动解除元典熔断冷却
```

Android APK 由 `android/` 工程构建，将 `web/index.html` 复制至 `app/src/main/assets/index.html` 后执行 `./gradlew assembleRelease --offline`。

**多产物统一派生**：`web/index.html` 是唯一主源码，所有功能改动只改它，再运行 `python3 tools/build_all.py`，自动派生 Pages 根目录、APK `assets/`、工作区等全部副本并校验 MD5 一致与三处版本号一致；`--check` 可只校验不写文件。

**发版同步清单（版本真相源单一，三处必须一致）**：改功能后同步更新 `android/app/build.gradle` 的 `versionCode/versionName`、`web/index.html` 内联的 `APP_VERSION/APP_VERSION_CODE`、以及 `web/version.json`（`build_all.py` 会校验并派生到根目录）；重打包 APK 后以固定文件名 `lawmanual-webview.apk` 放到 Pages 根目录再推送。验证顺序为 `raw.githubusercontent.com` 真相源 → GitHub Pages（CDN 稍后刷新）。

**日常分工**：每日 08:00 GitHub Actions 抓官方源并推送 Pages；本地定时任务只拉取 Actions 已发布的最新数据库与网页同步到工作区/资料库，**不重复抓取、不每天重打包 APK**。

## 合规与声明

- 上游 [RanKKI/LawRefBook](https://github.com/RanKKI/LawRefBook) 采用 **Anti 996 License Version 1.0 (Draft)**，本分支原样附带完整许可证文本，并在网页设置页内嵌显示。
- 依据《中华人民共和国著作权法》第五条，法律法规及国家机关规范性文件不适用著作权法；本项目仅做检索、整理与排版，**所有条文的正式效力文本以发布机关公布版本为准**，本项目不构成法律意见。
- 详细致谢与来源见 [NOTICE.md](./NOTICE.md)。
