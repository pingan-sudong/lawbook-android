# 中国法律手册 · WebView 版

> **命名隔离说明**：本项目位于分支 `lawmanual-webview`，包名 `com.sudong.lawmanual`，安装包 `lawmanual-webview-v*.apk`。
> 同一仓库 `main` 分支是另一套独立的「中国法律手册 · 原生 Java 版」（`com.lawbook.android`，`lawbook-android-v*.apk`），两者互不覆盖、互不共用更新清单与页面。

基于 [RanKKI/LawRefBook](https://github.com/RanKKI/LawRefBook) 的数据与产品思路，仿法答网交互、深酒红 `#8B1A1A` 配色的单文件网页版与 Android WebView 版。

- 网页版：<https://pingan-sudong.github.io/lawbook-android/>
- 上游许可：[LICENSE-UPSTREAM](./LICENSE-UPSTREAM) · 致谢与来源：[NOTICE.md](./NOTICE.md)

## 功能

- 全库逐条列表 + 分页，按法律 / 行政法规 / 司法解释 / 部门规章 / 地方性法规 / 司法案例分类
- 全文离线内置；无内置全文时优先从 lawrefbook 在线版拉取并缓存，仍无则提示并跳转官方
- 静默更新：每次打开显示「正在更新…」，不阻塞阅读；新法即时可搜可读
- 新法通知：铃铛入口 + 未读角标 + 上方居中下拉气泡；看过一次后不再自动弹出，历史可查
- 自定义数据源：填写网址后由系统爬取解析并生成新数据
- MD / PDF 导出：PDF 从数据库文字按 GB/T 9704-2012 重新排版生成文字型公文 PDF，可选中复制
- 手机 / iPad / 桌面三端自适应，字号四档可调

## 目录

- `web/index.html`：完整单文件网页版（数据、字体、库均已内联）
- `tools/daily_update.py`：每日官方源增量抓取与网页重建脚本
- `.github/workflows/lawmanual-webview-daily.yml`：每日定时更新工作流（位于 `main` 分支）
- `LICENSE-UPSTREAM`：上游 Anti-996 License 原文（原样保留）
- `NOTICE.md`：致谢、数据来源与合规声明

## 每日更新

GitHub Actions 每天北京时间 08:00 检出 `lawmanual-webview` 分支，运行 `tools/daily_update.py`，从国家法律法规数据库、中国人大网、最高人民法院、最高人民检察院、中国政府网抓取最新文件，与主库去重后合并进 `web/index.html`，有新增则自动提交推送到本分支，GitHub Pages 随即生效。

法规正式效力文本以发布机关公布版本为准；本项目不构成法律意见。
