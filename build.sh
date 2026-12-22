#!/usr/bin/env bash
# 无 Gradle 依赖的构建脚本：aapt2 + javac + d8 + zipalign + apksigner
set -e
cd "$(dirname "$0")"

SDK="${ANDROID_SDK_ROOT:-$HOME/android-sdk}"
BT="$SDK/build-tools/34.0.0"
AJ="$SDK/platforms/android-34/android.jar"
OUT="build_tmp"
NAME="lawbook-android-v1.0.15.apk"

rm -rf "$OUT"
mkdir -p "$OUT/classes" "$OUT/dex" keystore

echo "[1/6] 编译资源"
"$BT/aapt2" compile --dir app/src/main/res -o "$OUT/res.zip"
"$BT/aapt2" link -o "$OUT/base.apk" -I "$AJ" \
  --manifest app/src/main/AndroidManifest.xml \
  --min-sdk-version 21 --target-sdk-version 34 \
  --version-code 16 --version-name 1.0.15 \
  --auto-add-overlay --java "$OUT/gen" \
  -A app/src/main/assets \
  "$OUT/res.zip"

echo "[2/6] 编译 Java"
javac -encoding UTF-8 -source 8 -target 8 -classpath "$AJ" -d "$OUT/classes" \
  $(find app/src/main/java "$OUT/gen" -name "*.java")

echo "[3/6] 生成 dex"
"$BT/d8" --lib "$AJ" --min-api 23 --output "$OUT/dex" \
  $(find "$OUT/classes" -name "*.class")

echo "[4/6] 打包"
cp "$OUT/base.apk" "$OUT/unsigned.apk"
(cd "$OUT" && zip -q -j unsigned.apk dex/classes.dex)
"$BT/zipalign" -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"

echo "[5/6] 签名"
if [ ! -f keystore/lawbook.jks ]; then
  keytool -genkeypair -v -keystore keystore/lawbook.jks -alias lawbook \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass lawbook2026 -keypass lawbook2026 \
    -dname "CN=LawBook Android, OU=Personal, O=LawBook, L=Beijing, ST=Beijing, C=CN"
fi
"$BT/apksigner" sign --ks keystore/lawbook.jks --ks-pass pass:lawbook2026 \
  --key-pass pass:lawbook2026 --out "$NAME" "$OUT/aligned.apk"

echo "[6/6] 校验"
"$BT/apksigner" verify --print-certs "$NAME" | head -5
ls -lh "$NAME"
