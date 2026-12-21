#!/usr/bin/env bash
# 历史清理：把 3 个早期探针文件从全部提交记录中抹除，并把 v1.0.0 标签重写到新 HEAD。
# 前置条件：本机已登录可写的 git 凭据（gh auth login 或 git credential 已存 token）。
# 注意：本脚本会 force push，改写后的提交 SHA 全部变化；Release 的 APK 附件下载链接不受影响。
set -e
REPO="git@github.com:pingan-sudong/lawbook-android.git"
PROBE=(tools/_probe.bin tools/_probe.txt tools/_probe3.txt)

WORK="$(mktemp -d)"
cd "$WORK"
git clone "$REPO" lawbook-android
cd lawbook-android

# 1) 从所有提交中剔除探针文件
git filter-branch --force --index-filter \
  "git rm --cached --ignore-unmatch ${PROBE[*]}" \
  --prune-empty --tag-name-filter cat -- --all

# 2) 确认当前树不含探针
for f in "${PROBE[@]}"; do
  [ ! -e "$f" ] || { echo "残留: $f"; exit 1; }
done

# 3) 重打 v1.0.0 标签到新 HEAD（先删旧的本地标签）
git tag -d v1.0.0 || true
git tag -a v1.0.0 -m "中国法律手册 v1.0.0"

# 4) 强推 main 与标签
git push origin main --force
git push origin v1.0.0 --force

echo "清理完成。校验："
echo "  git ls-files | grep -i probe  （应无输出）"
