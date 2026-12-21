#!/usr/bin/env bash
# 法规库同步流水线：镜像拉取 → 重建全量库 → 机关/文号/法释号回填 → 内置库保留子集回填 → 打包 APK + 全量 zip → 哈希报告
#
# 用法：
#   bash tools/sync_pipeline.sh                 # 全流程
#   bash tools/sync_pipeline.sh --no-mirror     # 跳过镜像拉取，直接用本地 ../Laws
#   bash tools/sync_pipeline.sh --no-spc        # 跳过最高法官网法释号抓取
#   bash tools/sync_pipeline.sh --dry-run       # 只跑回填与统计，不打包
#
# 前置环境：
#   ANDROID_SDK_ROOT=$HOME/android-sdk（build-tools 34.0.0 / platforms android-34）
#   JDK 11 在 PATH；python3 可用。
#
# 已知限制（务必阅读 README / INSTALL）：
#   1. 上游为开源镜像 LawRefBook/Laws（转述官方文本）；国家法律法规数据库 flk.npc.gov.cn
#      检索为带签名的 POST、正文为 OFD/PDF，无公开批量接口，本流水线不做运行时直连抓取。
#   2. 内置精简库的选品子集规则早期已不可恢复；流水线【不重新从全量筛选】，只在现有
#      assets/laws.db 子集上补机关/文号/法释号。全量库每次从镜像重建。
#   3. 回填只补空缺、不覆盖已有值；效力状态不自动回填。
set -euo pipefail
cd "$(dirname "$0")/.."

# ---------- 参数 ----------
NO_MIRROR=0; NO_SPC=0; DRY_RUN=0
for a in "$@"; do
  case "$a" in
    --no-mirror) NO_MIRROR=1 ;;
    --no-spc)    NO_SPC=1 ;;
    --dry-run)   DRY_RUN=1 ;;
  esac
done

MIRROR_DIR="${MIRROR_DIR:-../Laws}"
FULL_DB="$(pwd)/../dist/laws-full.db"
ASSETS_DB="$(pwd)/app/src/main/assets/laws.db"
TODAY="$(date +%F)"
SPC_MAP="$(pwd)/tools/spc_numbers.json"

echo "==> [1/6] 同步上游镜像：$MIRROR_DIR"
if [ "$NO_MIRROR" -eq 0 ]; then
  if [ -d "$MIRROR_DIR/.git" ]; then
    git -C "$MIRROR_DIR" pull --ff-only
  else
    git clone --depth 1 https://github.com/LawRefBook/Laws.git "$MIRROR_DIR"
  fi
fi
[ -f "$MIRROR_DIR/db.sqlite3" ] || { echo "未找到 $MIRROR_DIR/db.sqlite3"; exit 1; }

echo "==> [2/6] 重建全量库：$FULL_DB"
python3 tools/build_db.py --laws "$MIRROR_DIR" --out "$FULL_DB" --data-version "$TODAY"

echo "==> [3/6] 回填全量库：机关规则 / 文号 / 法释号"
python3 tools/fill_office_rules.py --db "$FULL_DB"
python3 tools/backfill_number_office.py --db "$FULL_DB"
if [ "$NO_SPC" -eq 0 ]; then
  python3 tools/fetch_spc_numbers.py --out "$SPC_MAP" --cache tools/spc_cache.json
  python3 tools/backfill_spc_number.py --db "$FULL_DB" --map "$SPC_MAP"
fi

echo "==> [4/6] 内置库保留子集，仅回填元数据（不重新筛选）"
python3 tools/fill_office_rules.py --db "$ASSETS_DB"
python3 tools/backfill_number_office.py --db "$ASSETS_DB"
if [ "$NO_SPC" -eq 0 ]; then
  python3 tools/backfill_spc_number.py --db "$ASSETS_DB" --map "$SPC_MAP"
fi

echo "==> [4.5/6] 已核定文号/机关校正 + 内置库机关对账"
python3 tools/fix_injected_numbers.py
python3 tools/backfill_verified_numbers.py
python3 tools/fix_office_mismatches.py
python3 tools/sync_assets_office.py

if [ "$DRY_RUN" -eq 1 ]; then
  echo "==> dry-run：跳过打包"
  python3 - <<'PY'
import sqlite3, os
for tag, p in [("全量", "../dist/laws-full.db"), ("内置", "app/src/main/assets/laws.db")]:
    if not os.path.exists(p): continue
    d = sqlite3.connect(p)
    tot = d.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    nn = d.execute("SELECT COUNT(*) FROM laws WHERE doc_number<>''").fetchone()[0]
    print(f"{tag}: {tot} 部，有文号 {nn}（{nn*100//tot}%）")
PY
  exit 0
fi

echo "==> [5/6] 构建 APK"
export ANDROID_SDK_ROOT="${ANDROID_SDK_ROOT:-$HOME/android-sdk}"
bash build.sh

echo "==> [6/6] 打包全量数据包并生成哈希报告"
VER="$(grep -oE 'version-name [0-9.]+' build.sh | awk '{print $2}')"
STAGE="$(mktemp -d)"
cp "$FULL_DB" "$STAGE/laws.db"
ZIP="$(pwd)/../dist/lawbook-data-full-v${VER}.zip"
( cd "$STAGE" && zip -q -X "$ZIP" laws.db )
rm -rf "$STAGE"

APK="$(pwd)/lawbook-android-v${VER}.apk"
REPORT="$(pwd)/../dist/release-report-v${VER}.md"
{
  echo "# v${VER} 产物校验报告（$TODAY）"
  echo
  echo "- APK：\`$(basename "$APK")\`"
  echo "  - 字节数：$(stat -c%s "$APK")"
  echo "  - SHA-256：\`$(sha256sum "$APK" | awk '{print $1}')\`"
  echo "- 全量数据包：\`$(basename "$ZIP")\`"
  echo "  - 字节数：$(stat -c%s "$ZIP")"
  echo "  - 包内 laws.db SHA-256：\`$(sha256sum "$FULL_DB" | awk '{print $1}')\`"
  echo "  - 包 ZIP SHA-256：\`$(sha256sum "$ZIP" | awk '{print $1}')\`"
  echo "  - 法规条数：$(python3 -c "import sqlite3;print(sqlite3.connect('$FULL_DB').execute('SELECT COUNT(*) FROM laws').fetchone()[0])")"
} > "$REPORT"

echo "完成：$APK"
echo "完成：$ZIP"
echo "报告：$REPORT"
