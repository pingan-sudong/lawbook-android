# 中国法律手册 · Android 版

基于开源项目 [LawRefBook（中国法律手册）](https://github.com/RanKKI/LawRefBook) 的数据与产品思路，用 Android 原生 Java 重写的安卓版本。

- 仓库：https://github.com/pingan-sudong/lawbook-android
- 当前版本：**v1.0.18**（versionCode 19）
- 安装包：`lawbook-android-v1.0.18.apk`（约 56.6MB，见 Releases 附件，不随源码入库）
- 全量数据包：`lawbook-data-full-v1.0.14.zip`（36,392 部、约 1.95 亿字，见 Releases 附件）；内置精简库 **10,776 部**、约 **6,286 万字**
- 最低系统：Android 5.0（API 21），目标 Android 14（API 34）

> 受 GitHub 单文件限制，仓库不含 `laws.db` 与 APK；克隆后用 `tools/build_db.py` 重建法规库，已签名安装包与数据包在 Releases 页面下载，安装步骤见 [`docs/安装使用说明.md`](docs/安装使用说明.md)。

> **v1.0.9 修正说明**：从正文头部回填空缺文号（〔YYYY〕号与各类令号）；纠正早期被误标为人大常委会的地方政府规章，按头部令号改为对应人民政府；机关/文号仅补空缺、不覆盖已有值。延续上一版：图标文字居中安全区、导出可选 Markdown/PDF、数据包一键在线更新与本地导入、导出文件统一保存在「下载/中国法律手册」。App 内不宣称“全部效力已核验”。

---

## 一、功能

### 1. 离线全文 + 关键词搜索
- 内置完整法规库，无网也能查、能看。
- 搜索框支持**标题 + 全文**检索，标题命中的排前面。
- 分类标签：全部 / 宪法 / 法律 / 行政法规 / 司法解释 / 部门规章 / 地方性法规 / 案例。
- 搜索结果与法规列表都支持**上一页 / 下一页**，每页 20 条，显示总条数与页码。

### 2. 阅读器
- 顶部 **A- / A+** 调节字号（13–30sp），设置全局记忆。
- 正文按约 900 字自动分页，底部**上一页 / 下一页**，显示“第 x / y 页”。
- 自动记住每部法规上次读到的页码。
- 长按可选择、复制条文。

### 3. 导出全文（MD / PDF）
- 阅读页右上角「导出」，可选：
  - **Markdown（.md）**：带标题、类别、公布/施行日期、时效性与正文。
  - **PDF（.pdf）**：A4 排版，自动分页、页脚页码，中文正常显示。
- 列表勾选多条后可批量导出；保存位置：`下载/中国法律手册/`，完成后可直接打开，也可在底部「下载」页签再次打开。

### 4. 数据更新
- 内置法规为离线快照，无网可查；运行时不直连官方库做检索或校准。
- 「设置 → 法规数据」提供两种方式：
  - **一键在线更新**：已内置默认数据包直链，无需手填地址，点按钮即下载、校验、整库替换。
  - **本地文件导入**：选择手机里的 `laws.db` 或内含 `laws.db` 的 `.zip` 导入。
- 法规跟随上游开源镜像的更新节奏，下次发版前用 `tools/build_db.py` 重新生成离线库。

### 5. 版本号与更新推送
- 「设置 → 版本与更新」显示当前版本号，可手动检查更新。
- 启动时自动检查（可关闭），发现新版本弹窗展示更新说明，确认后下载 APK 并拉起安装。
- 更新清单是一个静态 `version.json`，不需要服务器，详见 `update-channel/README.md`。

---

## 二、安装

1. 下载安装包 `lawbook-android-v1.0.17.apk`（约 56.6MB，需允许“安装未知应用”）。
   - GitHub Release（文件类型为 APK，浏览器直接识别）：https://github.com/pingan-sudong/lawbook-android/releases/download/v1.0.17/lawbook-android-v1.0.17.apk
   - Gitee Release（国内快，但平台把 APK 标记为 `application/zip`，部分手机会存成 `.zip`：在文件管理器里把后缀 `.zip` 改回 `.apk` 即可安装，包体完好）。
2. 首次启动会把内置法规库解压到应用私有目录：
   - 约 183MB，需要至少 **400MB** 可用空间；
   - 视手机性能耗时数秒，界面会显示“正在准备法规数据”。
3. 之后启动即开即用，不再复制。

> 提示：若安装时提示“安装包已损坏”，先确认下载文件大小为 56,597,678 字节；不完整请重下。覆盖安装失败多为旧版本签名不一致，先卸载旧版再装。

---

## 三、数据来源与边界（请先看）

- **主数据源（全文）**：开源仓库 [LawRefBook/Laws](https://github.com/LawRefBook/Laws)，Markdown 全文 + SQLite，其抓取脚本从国家法律法规数据库、国家规章库同步后整理。
- **补充元数据镜像**：[lawtext/law-flk-vol1](https://github.com/lawtext/law-flk-vol1) 的 `records.json`（机关、公布/施行日期、状态码），仅在生成离线库时离线比对回填；该仓库 docx 多数 404 缺全文，不取正文。
- **原生交互参照**：[qfwc258/law-kotlin-app](https://github.com/qfwc258/law-kotlin-app)（Kotlin + Compose），借鉴卡片信息行、收藏/历史、空/错/加载态、按“第 X 条”切分条文等做法。
- 国家法律法规数据库官网前端是 Vite + Vue 编译后的压缩包，**无开源源码可直接复制**；后端接口带签名，正文放在 OFD/PDF 在线阅读器，未开放公开全文批量接口。因此本 App 采用开源镜像做离线全文，不做运行时直连抓取。
- 若后续拿到官方数据授权/接口，只需按同样表结构生成 `laws.db`，在设置里填数据包地址即可替换，App 无需改代码。
- 数据日期：**2026-12-21**。法规以官方公布文本为准，本 App 不构成法律意见。

---

## 四、构建

### 方式 A：命令行（推荐，不依赖 Gradle）

环境：JDK 11 或 17、Android SDK Platform 34、Build-Tools 34.0.0。

```bash
export ANDROID_SDK_ROOT=$HOME/android-sdk
./build.sh
```

脚本依次执行：`aapt2 compile/link` → `javac` → `d8` → `zipalign` → `apksigner`，产物为根目录下对应版本号的 `lawbook-android-vX.Y.Z.apk`。

签名密钥：`keystore/lawbook.jks`（**不入库**，已在 `.gitignore` 中排除）
- alias：`lawbook`
- store/key 口令：`lawbook2026`
- 可选：复制 `keystore.properties.example` 为 `keystore.properties` 存放口令（同样不入库）

> 发布新版本必须继续使用这个 keystore，否则老用户无法覆盖安装。请把该文件与口令备份在本地安全位置。

### 方式 B：Android Studio
用 Android Studio 打开本目录（AGP 7.4.2，`compileSdk 34`），直接 Run / Build APK。

### 重新生成法规库

```bash
git clone --depth 1 https://github.com/LawRefBook/Laws.git
python3 tools/build_db.py --laws ./Laws --out app/src/main/assets/laws.db
# 可选：用 lawtext 开源 records.json 离线回填空缺机关/日期（不改动效力状态）
python3 tools/backfill_metadata.py --db app/src/main/assets/laws.db --records records.json
./build.sh
```

脚本会把 `DLC/` 下各省地方性法规一起合并，ID 用路径哈希保证唯一。图标由 `tools/gen_icon.py` 重新生成。

---

## 五、发布新版本（更新推送流程）

1. 改版本号（四处保持一致）：
   - `app/src/main/AndroidManifest.xml` 的 `android:versionCode` / `android:versionName`
   - `app/build.gradle` 的 `versionCode` / `versionName`
   - `build.sh` 里的 `--version-code` / `--version-name` 和 `NAME`
   - `update-channel/version.json` 的 `versionCode` / `versionName`
2. `./build.sh` 生成新 APK。
3. 上传 APK 到 GitHub Releases / Gitee / OSS 等，拿到 https 直链。
4. 修改 `update-channel/version.json`：`versionCode` 递增、`versionName`、`changelog`、`apkUrl`。
5. 把 `version.json` 放到可访问地址；在 App「设置 → 更新通道」填入，或改 `App.java` 的 `DEFAULT_UPDATE_URL` 后重新打包。
6. 老版本启动时会自动检查并提示更新。

### 数据包更新流程

1. 用 `tools/build_db.py` 生成新的 `laws.db`（或打成 zip）。
2. 上传到直链。
3. 在 App 设置里填入数据包地址 → 「下载并安装最新离线数据包」。
4. 校验通过后自动替换，数据日期与法规数量会更新。

`laws.db` 必须有 `laws` 表与 `meta` 表中的 `count`、`chars`、`data_version` 字段，App 会做基本校验。

---

## 六、目录结构

```
中国法律手册-Android/
├── app/src/main/
│   ├── AndroidManifest.xml
│   ├── assets/laws.db              # 内置离线法规库（约 183MB，不入库，build_db.py 重建）
│   ├── java/com/lawbook/android/
│   │   ├── MainActivity.java       # 列表、搜索、分页、自动更新检查
│   │   ├── ReaderActivity.java     # 阅读器、字号、分页、导出
│   │   ├── SettingsActivity.java   # 版本、数据、更新通道
│   │   ├── LawDb.java              # 数据库复制与查询
│   │   ├── MarkdownUtil.java       # 轻量 Markdown 解析/排版
│   │   ├── Exporter.java           # MD / PDF 导出
│   │   ├── UpdateManager.java      # 版本清单、官网检查、数据包
│   │   ├── NetUtil.java            # HTTP 工具
│   │   ├── LawFileProvider.java    # 文件分享 Provider
│   │   └── DownloadReceiver.java   # APK 下载完成拉起安装
│   └── res/                        # 布局、主题、XML 矢量图标
├── update-channel/                 # version.json 模板与说明
├── tools/build_db.py               # 从 LawRefBook/Laws 生成 laws.db
├── keystore/lawbook.jks            # 签名密钥（不入库，务必备份）
├── keystore.properties.example     # 口令配置模板
├── NOTICE.md                       # 上游致谢与归属
├── build.sh                        # 无 Gradle 构建脚本
└── README.md
```

---

## 七、已知限制

- 官网正文为 OFD 阅读器，未提供公开全文接口，因此“在线检索”只做元数据与跳转，离线全文依赖开源镜像更新。
- 内置库为 2026-12-13 快照，之后新法需通过数据包更新。
- PDF 导出使用系统字体，不同厂商字体略有差异，但中文均可正常显示。
- 未做全文分词高亮，搜索为子串匹配（对中文法规足够准确）。

---

## 八、免责声明

本应用仅用于法律法规文本的离线查阅与学习，不提供法律意见。所有文本请以国家法律法规数据库、国家规章库及发布机关公布的正式文本为准。
