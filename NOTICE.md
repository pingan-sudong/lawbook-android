# 致谢与归属（NOTICE）

本项目是 [RanKKI/LawRefBook（中国法律快查手册）](https://github.com/RanKKI/LawRefBook) 的 Android 原生移植版本，
产品思路、分类体系与离线数据整理方式参考自上游开源项目；离线法规文本数据来自
[LawRefBook/Laws](https://github.com/LawRefBook/Laws)，该仓库的抓取脚本同步自：

- 国家法律法规数据库：https://flk.npc.gov.cn/
- 国家规章库：https://www.gov.cn/

## 数据来源说明

- App 内置 `laws.db` 为 2026-12-13 快照，共 10,774 部法规、约 6,286 万字，
  可用 `tools/build_db.py` 从 LawRefBook/Laws 仓库重新生成。
- 所有法律文本的正式效力文本，以国家法律法规数据库、国家规章库及发布机关公布的版本为准。

## 许可证

上游仓库未附带明确许可证；本 Android 工程代码按开源方式发布，
如上游或数据方提出权利主张，应优先尊重其要求。
